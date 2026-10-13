import os
import tempfile
import pytest
from fastapi.testclient import TestClient

from app.main import app

CV_SAMPLE = """Carlos Mendoza
carlos@test.com
+34 600 123 456
Madrid, España

Perfil
Desarrollador backend con 4 años de experiencia en arquitecturas de microservicios con Python, FastAPI y PostgreSQL.

Experiencia
2020 - 2024 Ingeniero de Software en TechSolutions. Desarrollo de APIs con FastAPI, Docker, Kubernetes y AWS.
2018 - 2020 Desarrollador Junior en AppDev. Python y Git.

Educación
Grado en Ingeniería Informática, Universidad Politécnica de Madrid, 2018

Habilidades
python, fastapi, sql, docker, kubernetes, aws, git
"""


def test_ai_and_public_endpoints():
    with TestClient(app) as client:
        # 1. Registro de empresa
        reg = client.post("/auth/register", json={
            "company": "TechCorpAI",
            "email": "hr_ai@techcorp.com",
            "password": "Password123!"
        })
        assert reg.status_code == 200
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Status de IA
        ai_st = client.get("/ai/status")
        assert ai_st.status_code == 200
        assert "active_provider" in ai_st.json()

        # 3. Generar vacante con IA
        gen_job = client.post("/ai/generate-job", headers=headers, json={
            "title": "Backend Python Developer",
            "notes": "Buscamos experiencia con APIs REST y Docker"
        })
        assert gen_job.status_code == 200
        job_data = gen_job.json()
        assert "title" in job_data
        assert "description" in job_data
        assert len(job_data["required_skills"]) > 0

        # 4. Crear la vacante formalmente
        job_created = client.post("/jobs", headers=headers, json={
            "title": job_data["title"],
            "description": job_data["description"],
            "required_skills": job_data["required_skills"],
            "min_years": job_data["min_years"]
        })
        assert job_created.status_code == 201
        job_id = job_created.json()["id"]

        # 5. Explorar vacantes públicas
        pub_jobs = client.get("/public/jobs")
        assert pub_jobs.status_code == 200
        assert any(j["id"] == job_id for j in pub_jobs.json())

        # 6. Postulación pública de candidato
        apply_resp = client.post(
            "/public/apply",
            data={
                "job_id": job_id,
                "full_name": "Carlos Mendoza",
                "email": "carlos@test.com",
                "phone": "+34 600 123 456",
                "consent": "true"
            },
            files={"file": ("cv_carlos.txt", CV_SAMPLE.encode("utf-8"), "text/plain")}
        )
        assert apply_resp.status_code == 200
        applied_cand = apply_resp.json()
        assert applied_cand["email"] == "carlos@test.com"
        assert "coach_feedback" in applied_cand
        cand_id = applied_cand["id"]

        # 7. La empresa ve al candidato postulado y su status 'nuevo'
        cand_detail = client.get(f"/candidates/{cand_id}", headers=headers)
        assert cand_detail.status_code == 200
        assert cand_detail.json()["status"] == "nuevo"
        assert cand_detail.json()["applied_job_id"] == job_id

        # 8. Análisis de IA del candidato
        analysis = client.post(f"/ai/analyze-candidate/{cand_id}", headers=headers)
        assert analysis.status_code == 200
        a_data = analysis.json()
        assert "strengths" in a_data
        assert "interview_questions" in a_data
        assert len(a_data["interview_questions"]) > 0

        # 9. Evaluación del match entre candidato y vacante
        match_exp = client.post(f"/ai/match-explanation/{job_id}/{cand_id}", headers=headers)
        assert match_exp.status_code == 200
        assert "ai_fit_score" in match_exp.json()

        # 10. AI CV Coach público
        coach_resp = client.post(
            "/public/coach",
            data={"cv_text": CV_SAMPLE, "job_id": job_id}
        )
        assert coach_resp.status_code == 200
        coach_data = coach_resp.json()
        assert "overall_score" in coach_data
        assert "improvement_tips" in coach_data
