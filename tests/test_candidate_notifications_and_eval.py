import uuid
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_cv_by_cv_evaluation_and_notifications():
    uid = uuid.uuid4().hex[:6]
    # 1. Register & login employer
    emp_res = client.post("/auth/register", json={
        "company": f"FinTech Innova {uid}",
        "email": f"talento_{uid}@fintechinnova.co",
        "password": "Password123!",
    })
    assert emp_res.status_code == 200, emp_res.text
    token = emp_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Create job
    job_res = client.post("/jobs", headers=headers, json={
        "title": "Ingeniero Cloud & Backend Senior",
        "description": "Buscamos arquitecto backend con experiencia en Python, FastAPI, Docker y AWS.",
        "required_skills": ["Python", "FastAPI", "Docker", "AWS"],
        "min_years": 3.0,
        "target_candidates": 2,
    })
    assert job_res.status_code == 201
    job_id = job_res.json()["id"]

    # 3. Create candidate 1 (Very strong match)
    c1_res = client.post("/candidates/upload", headers=headers, files={
        "file": ("carlos_dev.txt", b"Carlos Gomez. 5 years experience with Python, FastAPI, Docker, AWS and PostgreSQL.", "text/plain")
    })
    assert c1_res.status_code == 201
    c1_id = c1_res.json()["id"]
    client.patch(f"/candidates/{c1_id}", headers=headers, json={"email": f"carlos_{uid}@test.com", "applied_job_id": job_id})

    # 4. Create candidate 2 (Weak / non-matching profile)
    c2_res = client.post("/candidates/upload", headers=headers, files={
        "file": ("laura_design.txt", b"Laura Torres. Graphic designer with 1 year experience in Photoshop and Figma.", "text/plain")
    })
    assert c2_res.status_code == 201
    c2_id = c2_res.json()["id"]
    client.patch(f"/candidates/{c2_id}", headers=headers, json={"email": f"laura_{uid}@test.com", "applied_job_id": job_id})

    # 5. Evaluate CVs one by one via AI
    eval_res = client.post(f"/ai/evaluate-cvs/{job_id}", headers=headers, json={"target_count": 1})
    assert eval_res.status_code == 200, eval_res.text
    data = eval_res.json()
    assert data["total_evaluated"] >= 2
    assert "evaluations" in data

    # Check that Carlos has high percentage and is suitable
    carlos_eval = next(e for e in data["evaluations"] if e["candidate_id"] == c1_id)
    assert carlos_eval["match_percentage"] >= 65
    assert carlos_eval["is_suitable"] is True
    assert "python" in " ".join(carlos_eval["strengths"]).lower()

    # Check Laura's evaluation
    laura_eval = next(e for e in data["evaluations"] if e["candidate_id"] == c2_id)
    assert laura_eval["match_percentage"] < carlos_eval["match_percentage"]

    # 6. Evaluate single CV endpoint
    single_res = client.post(f"/ai/evaluate-candidate-cv/{job_id}/{c1_id}", headers=headers)
    assert single_res.status_code == 200
    assert single_res.json()["is_suitable"] is True

    # 7. Notify individual candidate: Carlos advances to next stage
    adv_res = client.post(f"/candidates/{c1_id}/notify", headers=headers, json={
        "action": "advance",
        "stage_name": "Entrevista Técnica de Arquitectura",
        "custom_message": "Tu experiencia con AWS y FastAPI nos llamó mucho la atención.",
        "job_id": job_id,
    })
    assert adv_res.status_code == 200
    assert adv_res.json()["status"] == "entrevista"

    # 8. Notify individual candidate: Laura not selected (courteous email)
    rej_res = client.post(f"/candidates/{c2_id}/notify", headers=headers, json={
        "action": "reject",
        "custom_message": "Buscamos un perfil más enfocado en Cloud en este momento.",
        "job_id": job_id,
    })
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "descartado"

    # 9. Batch notify endpoint for job
    batch_res = client.post(f"/jobs/{job_id}/notify-candidates", headers=headers, json={
        "selected_candidate_ids": [c1_id],
        "rejected_candidate_ids": [c2_id],
        "stage_name": "Entrevista con el VP de Tecnología",
        "selected_message": "¡Felicitaciones por pasar la fase de filtrado de CVs!",
        "rejected_message": f"Gracias por tu interés en FinTech Innova {uid}.",
    })
    assert batch_res.status_code == 200
    assert batch_res.json()["selected_notified_count"] == 1
    assert batch_res.json()["rejected_notified_count"] == 1
