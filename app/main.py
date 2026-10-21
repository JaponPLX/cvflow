import socket
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text

from .database import Base, engine
from .routers import ai, auth, candidate_auth, candidates, jobs, public, universities



def migrate_schema():
    with engine.connect() as conn:
        inspector = inspect(engine)
        if "candidates" in inspector.get_table_names():
            cols = [c["name"] for c in inspector.get_columns("candidates")]
            if "applied_job_id" not in cols:
                conn.execute(text("ALTER TABLE candidates ADD COLUMN applied_job_id INTEGER DEFAULT NULL"))
            if "candidate_user_id" not in cols:
                conn.execute(text("ALTER TABLE candidates ADD COLUMN candidate_user_id INTEGER DEFAULT NULL"))
            if "status" not in cols:
                conn.execute(text("ALTER TABLE candidates ADD COLUMN status VARCHAR(50) DEFAULT 'nuevo'"))
            if "ai_analysis" not in cols:
                conn.execute(text("ALTER TABLE candidates ADD COLUMN ai_analysis JSON DEFAULT NULL"))
            if "notes" not in cols:
                conn.execute(text("ALTER TABLE candidates ADD COLUMN notes TEXT DEFAULT ''"))
        if "jobs" in inspector.get_table_names():
            jcols = [c["name"] for c in inspector.get_columns("jobs")]
            if "target_candidates" not in jcols:
                conn.execute(text("ALTER TABLE jobs ADD COLUMN target_candidates INTEGER DEFAULT 5"))
            if "ai_selection" not in jcols:
                conn.execute(text("ALTER TABLE jobs ADD COLUMN ai_selection JSON DEFAULT NULL"))
        conn.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    try:
        migrate_schema()
    except Exception as e:
        print(f"Migration note: {e}")
    yield


app = FastAPI(
    title="CVFlow",
    version="0.2.0",
    description="SaaS de automatización y selección de CVs con Inteligencia Artificial",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(candidates.router)
app.include_router(jobs.router)
app.include_router(ai.router)
app.include_router(public.router)
app.include_router(candidate_auth.router)
app.include_router(universities.router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/network-info")
def get_network_info():
    """Retorna la IP de red local para conectar celulares y otros equipos en la misma Wi-Fi."""
    import subprocess
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            ips.append(ip)
    except Exception:
        pass

    try:
        out = subprocess.check_output(["hostname", "-I"], text=True)
        for part in out.split():
            if "." in part and part.count(".") == 3 and not part.startswith("127."):
                if part not in ips:
                    ips.append(part)
    except Exception:
        pass

    try:
        out = subprocess.check_output(["ip", "route", "get", "1.1.1.1"], text=True)
        tokens = out.split()
        if "src" in tokens:
            src_ip = tokens[tokens.index("src") + 1]
            if src_ip and not src_ip.startswith("127.") and src_ip not in ips:
                ips.append(src_ip)
    except Exception:
        pass

    primary_ip = ips[0] if ips else "127.0.0.1"
    return {
        "local_ip": primary_ip,
        "available_ips": ips,
        "port": 8000,
        "lan_url": f"http://{primary_ip}:8000",
        "instructions": f"Para conectar celulares y otros equipos en la misma red Wi-Fi, abre en el navegador: http://{primary_ip}:8000",
    }



# Interfaz web (SPA) servida por la misma app. Debe ir al final: captura "/".
app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="ui")

