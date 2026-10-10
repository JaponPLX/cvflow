from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .database import Base, engine
from .routers import auth, candidates, jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)  # en producción: usar Alembic
    yield


app = FastAPI(title="CVFlow", version="0.1.0",
              description="SaaS de automatización de CVs para empresas", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(candidates.router)
app.include_router(jobs.router)


@app.get("/health")
def health():
    return {"status": "ok"}


# Interfaz web (SPA) servida por la misma app. Debe ir al final: captura "/".
app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="ui")
