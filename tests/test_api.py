import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

CV = """Laura Gómez
laura@example.com
+57 300 123 4567

Perfil
Analista con experiencia en datos y liderazgo de equipos.

Experiencia
2019 - 2024 Analista senior en Empresa X. Python, SQL, Power BI, Docker.
2016 - 2019 Analista en Empresa Y. Excel, ventas.

Educación
Ingeniería de Sistemas, Universidad del Cauca, 2015

Idiomas
Español, Inglés
"""


def headers(c, company="Acme", email="a@acme.com"):
    r = c.post("/auth/register", json={"company": company, "email": email, "password": "supersecreta1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_full_flow():
    with TestClient(app) as c:
        h = headers(c)
        r = c.post("/candidates/upload?consent=true", headers=h,
                   files={"file": ("laura.txt", CV.encode(), "text/plain")})
        assert r.status_code == 201, r.text
        cand = r.json()
        assert cand["email"] == "laura@example.com"
        assert "python" in cand["skills"] and "sql" in cand["skills"]
        assert cand["years_experience"] >= 5

        job = c.post("/jobs", headers=h, json={"title": "Data Analyst", "description": "Análisis de datos con Python y SQL",
                                               "required_skills": ["python", "sql", "tableau"], "min_years": 3}).json()
        rank = c.get(f"/jobs/{job['id']}/ranking", headers=h).json()
        assert rank[0]["matched_skills"] == ["python", "sql"] and rank[0]["missing_skills"] == ["tableau"]

        pdf = c.get(f"/candidates/{cand['id']}/cv.pdf?lang=en&anonymize=true", headers=h)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_tenant_isolation():
    with TestClient(app) as c:
        h1 = headers(c, "Empresa1", "x@e1.com")
        h2 = headers(c, "Empresa2", "y@e2.com")
        cid = c.post("/candidates/upload", headers=h1,
                     files={"file": ("a.txt", CV.encode(), "text/plain")}).json()["id"]
        assert c.get(f"/candidates/{cid}", headers=h2).status_code == 404
        assert c.get("/candidates", headers=h2).json() == []


def test_roles():
    with TestClient(app) as c:
        h = headers(c, "Empresa3", "z@e3.com")
        c.post("/auth/users", headers=h, json={"email": "v@e3.com", "password": "viewerpass1", "role": "viewer"})
        t = c.post("/auth/login", json={"email": "v@e3.com", "password": "viewerpass1"}).json()["access_token"]
        r = c.post("/candidates/upload", headers={"Authorization": f"Bearer {t}"},
                   files={"file": ("a.txt", CV.encode(), "text/plain")})
        assert r.status_code == 403


def test_ui_and_brand():
    with TestClient(app) as c:
        assert "CVFlow" in c.get("/").text
        h = headers(c, "Empresa4", "w@e4.com")
        me = c.get("/auth/me", headers=h).json()
        assert me["brand_color"].startswith("#") and me["default_language"] == "es"
