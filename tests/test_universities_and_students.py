import io
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_university_registration_and_student_flow():
    # 1. Register university
    u_email = "alianza@unal.edu.co"
    res = client.post("/universities/register", json={
        "name": "Universidad Nacional Sede Test",
        "contact_email": u_email,
        "password": "Password123!",
        "code": "UNAL-TEST",
        "country": "Colombia",
        "brand_color": "#1A5F7A",
        "description": "Universidad pública de excelencia",
    })
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Get me
    me_res = client.get("/universities/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["code"] == "UNAL-TEST"

    # 3. Enroll student
    s_res = client.post("/universities/students", headers=headers, json={
        "full_name": "Valentina Morales",
        "email": "valentina.morales.test@unal.edu.co",
        "phone": "+57 312 998 1234",
        "degree": "Ingeniería de Sistemas",
        "semester": 9,
        "gpa": 4.88,
        "gpa_scale": "5.0",
        "ranking_top_percent": 1,
        "academic_honors": ["Matrícula de Honor 2024", "Mejor Promedio"],
        "skills": ["Python", "FastAPI", "Machine Learning", "PostgreSQL"],
        "projects": ["Sistema de recomendación de cursos con IA"],
        "summary": "Estudiante de honor con foco en IA y arquitectura de datos."
    })
    assert s_res.status_code == 200, s_res.text
    student_id = s_res.json()["student"]["id"]

    # 4. Upload CV for student
    cv_content = b"Valentina Morales. Python, Machine Learning expert. Valedictorian."
    cv_file = io.BytesIO(cv_content)
    cv_res = client.post(
        f"/universities/students/{student_id}/cv",
        headers=headers,
        files={"file": ("valentina_cv.txt", cv_file, "text/plain")}
    )
    assert cv_res.status_code == 200, cv_res.text

    # 5. List my students
    my_st_res = client.get("/universities/my-students", headers=headers)
    assert my_st_res.status_code == 200
    assert len(my_st_res.json()) >= 1
    assert any(s["id"] == student_id for s in my_st_res.json())

    # 6. Showcase (Company view)
    showcase_res = client.get("/universities/students/showcase?min_gpa=4.5&skill=Python")
    assert showcase_res.status_code == 200
    items = showcase_res.json()
    assert any(s["id"] == student_id for s in items)

    # 7. Contact student
    contact_res = client.post(f"/universities/students/{student_id}/contact", json={
        "company_name": "Bancolombia Tech",
        "contact_email": "talento@bancolombia.com.co",
        "job_title": "AI Engineer Junior",
        "message": "Nos impresionó tu promedio de 4.88 y tus distinciones académicas."
    })
    assert contact_res.status_code == 200
    assert contact_res.json()["ok"] is True
