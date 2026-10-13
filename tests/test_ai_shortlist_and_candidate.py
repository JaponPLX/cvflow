import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import Candidate, Job, Tenant, User
from app.security import hash_password


def test_ai_top_n_selection_and_candidate_portal():
    with TestClient(app) as client:
        db = next(get_db())

        # 1. Create Unique Tenant and Employer User
        tenant = Tenant(name="Mercado Libre Shortlist Test", brand_color="#FFE600")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)

        emp_user = User(
            tenant_id=tenant.id,
            email=f"recruiter_{tenant.id}@mercadolibre.com",
            password_hash=hash_password("password123"),
            role="admin"
        )
        db.add(emp_user)
        db.commit()

        # Login as employer
        login_res = client.post("/auth/login", json={
            "email": emp_user.email,
            "password": "password123"
        })
        assert login_res.status_code == 200
        emp_token = login_res.json()["access_token"]
        emp_headers = {"Authorization": f"Bearer {emp_token}"}

        # 2. Create Job requiring Python and FastAPI, target_candidates = 2
        job_res = client.post("/jobs", json={
            "title": "Backend Python Lead",
            "description": "Buscamos líder técnico con alta experiencia en Python, FastAPI, Docker y arquitectura de microservicios.",
            "required_skills": ["python", "fastapi", "docker", "microservicios"],
            "min_years": 4,
            "target_candidates": 2
        }, headers=emp_headers)
        assert job_res.status_code == 201
        job_id = job_res.json()["id"]

        # 3. Add 6 diverse applicants to the database for this job
        applicants_data = [
            ("Sofía Alarcón", f"sofia_{tenant.id}@mail.com", 6.0, ["python", "fastapi", "docker", "microservicios", "aws"], "Experta senior backend y cloud"),
            ("Carlos Méndez", f"carlos_{tenant.id}@mail.com", 5.0, ["python", "fastapi", "docker"], "Desarrollador backend Python"),
            ("Andrés Ruiz", f"andres_{tenant.id}@mail.com", 1.0, ["html", "css"], "Desarrollador junior frontend"),
            ("Lucía Torres", f"lucia_{tenant.id}@mail.com", 4.5, ["python", "fastapi", "microservicios"], "Ingeniera de software backend"),
            ("Mateo Silva", f"mateo_{tenant.id}@mail.com", 0.5, ["javascript"], "Practicante"),
            ("Camila Ospina", f"camila_{tenant.id}@mail.com", 3.0, ["python", "django"], "Desarrolladora Python django"),
        ]

        for name, email, exp, skills, summary in applicants_data:
            c = Candidate(
                tenant_id=tenant.id,
                applied_job_id=job_id,
                full_name=name,
                email=email,
                phone="+573000000000",
                years_experience=exp,
                skills=skills,
                summary=summary,
                status="nuevo",
                consent=1
            )
            db.add(c)
        db.commit()

        # 4. Trigger AI Top N Shortlist: Select Top 2 candidates
        ai_select_res = client.post(f"/ai/select-top/{job_id}", json={
            "target_count": 2
        }, headers=emp_headers)
        assert ai_select_res.status_code == 200
        sel_data = ai_select_res.json()

        assert sel_data["target_candidates"] == 2
        assert sel_data["selected_count"] == 2
        assert len(sel_data["selected_candidates"]) == 2
        assert "executive_summary" in sel_data
        assert len(sel_data["executive_summary"]) > 20

        # Best candidate should be Sofía Alarcón (highest match)
        top1 = sel_data["selected_candidates"][0]
        assert top1["full_name"] == "Sofía Alarcón"
        assert top1["rank"] == 1
        assert "selection_reason" in top1

        # Verify the selection was persisted to the Job record
        get_job_res = client.get(f"/jobs/{job_id}", headers=emp_headers)
        assert get_job_res.status_code == 200
        persisted_job = get_job_res.json()
        assert persisted_job["target_candidates"] == 2
        assert persisted_job["ai_selection"] is not None
        assert persisted_job["ai_selection"]["selected_count"] == 2

        # 5. Test Candidate Auth flow (Register, Login, Profile)
        cand_email = f"daniel_{tenant.id}@testmail.com"
        cand_reg = client.post("/candidate-auth/register", json={
            "email": cand_email,
            "password": "mypassword123",
            "full_name": "Daniel Rincón",
            "phone": "+573111234567",
            "location": "Medellín, Colombia"
        })
        assert cand_reg.status_code == 200
        cand_token = cand_reg.json()["access_token"]
        cand_headers = {"Authorization": f"Bearer {cand_token}"}

        # Candidate profile
        me_res = client.get("/candidate-auth/me", headers=cand_headers)
        assert me_res.status_code == 200
        assert me_res.json()["full_name"] == "Daniel Rincón"
        assert me_res.json()["email"] == cand_email

        # Candidate lists public jobs and companies
        pub_jobs = client.get("/public/jobs")
        assert pub_jobs.status_code == 200
        assert len(pub_jobs.json()) >= 1

        pub_companies = client.get("/public/companies")
        assert pub_companies.status_code == 200
        assert any("Mercado Libre" in c["name"] for c in pub_companies.json())

        # Candidate 1-click apply with account profile
        apply_res = client.post(f"/candidate-auth/apply/{job_id}", headers=cand_headers)
        assert apply_res.status_code == 200
        assert "exitosamente" in apply_res.json()["message"]

        # Duplicate application should be prevented
        dup_res = client.post(f"/candidate-auth/apply/{job_id}", headers=cand_headers)
        assert dup_res.status_code == 400
        assert "Ya te has postulado previamente" in dup_res.json()["detail"]

        # Candidate checks their application list
        apps_res = client.get("/candidate-auth/applications", headers=cand_headers)
        assert apps_res.status_code == 200
        assert len(apps_res.json()) >= 1

        # Candidate updates profile with summary and skills
        patch_res = client.patch("/candidate-auth/me", json={
            "summary": "Full Stack developer apasionado por Python y Vue",
            "skills": ["python", "vue", "docker"]
        }, headers=cand_headers)
        assert patch_res.status_code == 200
