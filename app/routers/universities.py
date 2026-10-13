import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import current_university
from ..models import Student, University
from ..schemas import TokenOut
from ..security import create_token, hash_password, verify_password
from ..services.email import send_email
from ..services.extractor import extract_text
from ..services.parser import parse_cv

router = APIRouter(prefix="/universities", tags=["universities"])


class UniversityRegisterIn(BaseModel):
    name: str = Field(min_length=3)
    contact_email: EmailStr
    password: str = Field(min_length=6)
    code: str = ""
    country: str = "Colombia"
    brand_color: str = "#003366"
    description: str = ""


class UniversityLoginIn(BaseModel):
    contact_email: EmailStr
    password: str


class StudentCreateIn(BaseModel):
    full_name: str = Field(min_length=2)
    email: EmailStr
    phone: str = ""
    degree: str = Field(min_length=2)
    semester: int = 10
    gpa: float = 4.5
    gpa_scale: str = "5.0"
    ranking_top_percent: int = 10
    academic_honors: list[str] = []
    skills: list[str] = []
    projects: list[str] = []
    summary: str = ""


class StudentUpdateIn(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    degree: Optional[str] = None
    semester: Optional[int] = None
    gpa: Optional[float] = None
    gpa_scale: Optional[str] = None
    ranking_top_percent: Optional[int] = None
    academic_honors: Optional[list[str]] = None
    skills: Optional[list[str]] = None
    projects: Optional[list[str]] = None
    summary: Optional[str] = None
    status: Optional[str] = None


class StudentContactIn(BaseModel):
    company_name: str
    contact_email: EmailStr
    message: str
    job_title: str = "Oportunidad de Empleo / Pasantía"


# ========================================================
# 1. AUTENTICACIÓN Y PERFIL DE UNIVERSIDADES
# ========================================================
@router.post("/register", response_model=TokenOut)
def register_university(data: UniversityRegisterIn, db: Session = Depends(get_db)):
    """Registra una nueva institución universitaria."""
    if db.scalar(select(University).where(University.contact_email == data.contact_email)):
        raise HTTPException(409, "Ya existe una universidad registrada con este correo")
    if db.scalar(select(University).where(University.name == data.name)):
        raise HTTPException(409, "Ya existe una universidad registrada con este nombre")

    uni = University(
        name=data.name,
        code=data.code or data.name[:8].upper().replace(" ", ""),
        country=data.country,
        contact_email=data.contact_email,
        password_hash=hash_password(data.password),
        brand_color=data.brand_color,
        description=data.description,
        verified=True,
    )
    db.add(uni)
    db.commit()
    db.refresh(uni)

    token = create_token(uni.id, 0, "university")
    return TokenOut(access_token=token)


@router.post("/login", response_model=TokenOut)
def login_university(data: UniversityLoginIn, db: Session = Depends(get_db)):
    """Inicia sesión para una universidad registrada."""
    uni = db.scalar(select(University).where(University.contact_email == data.contact_email))
    if not uni or not verify_password(data.password, uni.password_hash):
        raise HTTPException(401, "Correo o contraseña incorrectos")

    token = create_token(uni.id, 0, "university")
    return TokenOut(access_token=token)


@router.get("/me")
def get_my_university(uni: University = Depends(current_university), db: Session = Depends(get_db)):
    """Devuelve los datos de la universidad autenticada y estadísticas."""
    students = db.scalars(select(Student).where(Student.university_id == uni.id)).all()
    avg_gpa = round(sum(s.gpa for s in students) / len(students), 2) if students else 0.0
    return {
        "id": uni.id,
        "name": uni.name,
        "code": uni.code,
        "country": uni.country,
        "contact_email": uni.contact_email,
        "brand_color": uni.brand_color,
        "verified": uni.verified,
        "description": uni.description,
        "total_students": len(students),
        "average_gpa": avg_gpa,
        "degrees": sorted(list(set(s.degree for s in students))),
    }


@router.get("")
def list_universities(db: Session = Depends(get_db)):
    """Lista las universidades aliadas registradas."""
    unis = db.scalars(select(University).order_by(University.name.asc())).all()
    out = []
    for u in unis:
        st_count = db.query(Student).filter(Student.university_id == u.id).count()
        out.append({
            "id": u.id,
            "name": u.name,
            "code": u.code,
            "country": u.country,
            "brand_color": u.brand_color,
            "students_count": st_count,
            "description": u.description,
        })
    return out


# ========================================================
# 2. GESTIÓN DE ESTUDIANTES POR LA UNIVERSIDAD
# ========================================================
@router.post("/students")
def create_student(
    data: StudentCreateIn,
    db: Session = Depends(get_db),
    uni: University = Depends(current_university),
):
    """La universidad inscribe a un estudiante con su historial de notas y desempeño."""
    if db.scalar(select(Student).where(Student.email == data.email)):
        raise HTTPException(409, "Ya existe un estudiante registrado con este correo")

    st = Student(
        university_id=uni.id,
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        degree=data.degree,
        semester=data.semester,
        gpa=data.gpa,
        gpa_scale=data.gpa_scale,
        ranking_top_percent=data.ranking_top_percent,
        academic_honors=data.academic_honors,
        skills=data.skills,
        projects=data.projects,
        summary=data.summary,
        verified_by_university=True,
        status="disponible",
    )
    db.add(st)
    db.commit()
    db.refresh(st)

    # Notificar al estudiante por correo
    send_email(
        st.email,
        f"¡{uni.name} te ha inscrito en el Semillero de Talento CVFlow!",
        f"""
        <h2>¡Hola {st.full_name}!</h2>
        <p>Tu universidad <b>{uni.name}</b> ha registrado tu perfil académico con promedio <b>{st.gpa} / {st.gpa_scale}</b> y distinciones académicas en la plataforma de reclutamiento CVFlow.</p>
        <p>Las empresas más importantes ahora podrán descubrir tu desempeño académico y contactarte para pasantías y empleos.</p>
        """
    )

    return {"ok": True, "student": st}


@router.post("/students/{student_id}/cv")
async def upload_student_cv(
    student_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    uni: University = Depends(current_university),
):
    """Sube el archivo de CV para un estudiante y extrae información con IA."""
    st = db.get(Student, student_id)
    if not st or st.university_id != uni.id:
        raise HTTPException(404, "Estudiante no encontrado en tu universidad")

    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "Archivo demasiado grande")

    try:
        text = extract_text(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(415, str(e))

    parsed = parse_cv(text) if text else {}

    os.makedirs(settings.upload_dir, exist_ok=True)
    filename = f"student_{uuid.uuid4().hex[:8]}_{os.path.basename(file.filename or 'cv')}"
    path = os.path.join(settings.upload_dir, filename)
    with open(path, "wb") as f:
        f.write(data)

    st.cv_file = path
    st.cv_text = text
    if not st.summary and parsed.get("summary"):
        st.summary = parsed["summary"]
    if parsed.get("skills"):
        existing_skills = set(st.skills or [])
        existing_skills.update(parsed["skills"])
        st.skills = list(existing_skills)

    db.commit()
    db.refresh(st)
    return {"ok": True, "message": "CV vinculado al estudiante exitosamente", "cv_file": filename}


@router.get("/my-students")
def list_my_students(
    uni: University = Depends(current_university),
    db: Session = Depends(get_db),
):
    """Lista todos los estudiantes avalados por la universidad actual."""
    students = db.scalars(
        select(Student).where(Student.university_id == uni.id).order_by(Student.gpa.desc())
    ).all()
    out = []
    for s in students:
        out.append({
            "id": s.id,
            "full_name": s.full_name,
            "email": s.email,
            "phone": s.phone,
            "degree": s.degree,
            "semester": s.semester,
            "gpa": s.gpa,
            "gpa_scale": s.gpa_scale,
            "ranking_top_percent": s.ranking_top_percent,
            "academic_honors": s.academic_honors or [],
            "skills": s.skills or [],
            "projects": s.projects or [],
            "summary": s.summary,
            "has_cv": bool(s.cv_file),
            "cv_filename": os.path.basename(s.cv_file) if s.cv_file else "",
            "verified": s.verified_by_university,
            "status": s.status,
            "created_at": s.created_at,
        })
    return out


@router.patch("/students/{student_id}")
def update_student(
    student_id: int,
    data: StudentUpdateIn,
    db: Session = Depends(get_db),
    uni: University = Depends(current_university),
):
    """Actualiza notas, carrera o estado de un estudiante."""
    st = db.get(Student, student_id)
    if not st or st.university_id != uni.id:
        raise HTTPException(404, "Estudiante no encontrado en tu universidad")

    for k, v in data.model_dump(exclude_none=True).items():
        setattr(st, k, v)

    db.commit()
    db.refresh(st)
    return {"ok": True, "student": st}


@router.delete("/students/{student_id}")
def delete_student(
    student_id: int,
    db: Session = Depends(get_db),
    uni: University = Depends(current_university),
):
    """Elimina a un estudiante del semillero universitario."""
    st = db.get(Student, student_id)
    if not st or st.university_id != uni.id:
        raise HTTPException(404, "Estudiante no encontrado")
    db.delete(st)
    db.commit()
    return {"ok": True, "message": "Estudiante eliminado"}


# ========================================================
# 3. SHOWCASE PARA EMPRESAS (TALENTO UNIVERSITARIO & CONTRATACIÓN)
# ========================================================
@router.get("/students/showcase")
def student_talent_showcase(
    university_id: Optional[int] = None,
    degree: Optional[str] = None,
    min_gpa: Optional[float] = None,
    skill: Optional[str] = None,
    q: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Catálogo de estudiantes con desempeño y notas verificadas para que las empresas contraten."""
    stmt = (
        select(Student, University)
        .join(University, Student.university_id == University.id)
        .order_by(Student.gpa.desc())
    )

    if university_id:
        stmt = stmt.where(Student.university_id == university_id)
    if degree:
        stmt = stmt.where(Student.degree.ilike(f"%{degree}%"))
    if min_gpa is not None:
        stmt = stmt.where(Student.gpa >= min_gpa)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            Student.full_name.ilike(like)
            | Student.degree.ilike(like)
            | Student.summary.ilike(like)
        )

    rows = db.execute(stmt).all()
    out = []
    for st, uni in rows:
        if skill and not any(skill.lower() in s.lower() for s in (st.skills or [])):
            continue

        out.append({
            "id": st.id,
            "full_name": st.full_name,
            "email": st.email,
            "phone": st.phone,
            "degree": st.degree,
            "semester": st.semester,
            "gpa": st.gpa,
            "gpa_scale": st.gpa_scale,
            "ranking_top_percent": st.ranking_top_percent,
            "academic_honors": st.academic_honors or [],
            "skills": st.skills or [],
            "projects": st.projects or [],
            "summary": st.summary,
            "has_cv": bool(st.cv_file),
            "cv_filename": os.path.basename(st.cv_file) if st.cv_file else "",
            "verified": st.verified_by_university,
            "status": st.status,
            "university_id": uni.id,
            "university_name": uni.name,
            "university_brand_color": uni.brand_color,
            "university_country": uni.country,
        })
    return out


@router.post("/students/{student_id}/contact")
def contact_student(
    student_id: int,
    data: StudentContactIn,
    db: Session = Depends(get_db),
):
    """Permite a una empresa contactar a un estudiante destacado para contratación."""
    row = db.execute(
        select(Student, University)
        .join(University, Student.university_id == University.id)
        .where(Student.id == student_id)
    ).first()

    if not row:
        raise HTTPException(404, "Estudiante no encontrado")
    student, uni = row

    # 1. Enviar notificación al estudiante
    send_email(
        student.email,
        f"¡{data.company_name} tiene interés en tu perfil académico!",
        f"""
        <h2>¡Felicidades {student.full_name}!</h2>
        <p>La empresa <b>{data.company_name}</b> ha revisado tu destacado rendimiento académico avalado por <b>{uni.name}</b> (Promedio {student.gpa} / {student.gpa_scale}) y desea contactarte para la posición: <b>{data.job_title}</b>.</p>
        <p><b>Mensaje de la empresa:</b></p>
        <blockquote style="background:#f4f6f9;padding:12px;border-left:4px solid #1F4E79">{data.message}</blockquote>
        <p>Puedes responder directamente al correo del reclutador: <a href="mailto:{data.contact_email}">{data.contact_email}</a>.</p>
        """
    )

    # 2. Enviar copia a la oficina de empleabilidad de la Universidad
    send_email(
        uni.contact_email,
        f"Interés empresarial en tu estudiante {student.full_name} ({student.degree})",
        f"""
        <h2>Notificación de Oportunidad Laboral</h2>
        <p>La empresa <b>{data.company_name}</b> ha expresado interés en contratar o entrevistar a tu estudiante <b>{student.full_name}</b> ({student.degree}, Promedio {student.gpa}).</p>
        <p><b>Contacto de la empresa:</b> {data.contact_email}</p>
        """
    )

    return {
        "ok": True,
        "message": f"¡Solicitud enviada! Se ha notificado a {student.full_name} y a la oficina de empleabilidad de {uni.name}.",
    }
