import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import current_candidate_user
from ..models import Candidate, CandidateUser, Job, Tenant, User
from ..schemas import TokenOut
from ..security import create_token, hash_password, verify_password
from ..services.ai import analyze_candidate_profile, explain_job_match
from ..services.email import (
    RECENT_NOTIFICATIONS,
    is_smtp_configured,
    notify_candidate_application,
    notify_company_new_candidate,
    send_email,
)
from ..services.extractor import extract_text
from ..services.parser import parse_cv

router = APIRouter(prefix="/candidate-auth", tags=["candidate-auth"])


class CandidateRegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2)
    phone: str = ""
    location: str = ""


class CandidateLoginIn(BaseModel):
    email: EmailStr
    password: str


class CandidateProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    summary: Optional[str] = None
    skills: Optional[list[str]] = None


class SmtpTestIn(BaseModel):
    test_email: EmailStr


@router.post("/register", response_model=TokenOut)
def register_candidate(data: CandidateRegisterIn, db: Session = Depends(get_db)):
    """Crea una nueva cuenta de candidato."""
    if db.scalar(select(CandidateUser).where(CandidateUser.email == data.email)):
        raise HTTPException(409, "Ya existe una cuenta de candidato con este correo")

    user = CandidateUser(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        phone=data.phone,
        location=data.location,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Enviar correo de bienvenida al candidato
    send_email(
        user.email,
        "¡Bienvenido(a) a CVFlow! Tu cuenta de candidato está lista",
        f"""
        <h2>¡Hola {user.full_name}!</h2>
        <p>Tu cuenta en CVFlow ha sido creada exitosamente. Ya puedes postularte a las ofertas de las mejores empresas y optimizar tu CV con nuestro AI Coach.</p>
        <p>Visita el portal en cualquier momento para seguir el avance de tus postulaciones.</p>
        """
    )

    token = create_token(user.id, 0, "candidate")
    return TokenOut(access_token=token)


@router.post("/login", response_model=TokenOut)
def login_candidate(data: CandidateLoginIn, db: Session = Depends(get_db)):
    """Inicia sesión para un candidato registrado."""
    user = db.scalar(select(CandidateUser).where(CandidateUser.email == data.email))
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Correo o contraseña incorrectos")

    token = create_token(user.id, 0, "candidate")
    return TokenOut(access_token=token)


@router.get("/me")
def get_candidate_profile(user: CandidateUser = Depends(current_candidate_user)):
    """Obtiene el perfil y datos del candidato actual."""
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "location": user.location,
        "summary": user.summary,
        "skills": user.skills or [],
        "languages": user.languages or [],
        "years_experience": user.years_experience,
        "has_cv": bool(user.cv_file),
        "cv_file": os.path.basename(user.cv_file) if user.cv_file else "",
        "created_at": user.created_at,
    }


@router.patch("/me")
def update_candidate_profile(
    data: CandidateProfileUpdate,
    db: Session = Depends(get_db),
    user: CandidateUser = Depends(current_candidate_user),
):
    """Actualiza datos personales o profesionales del candidato."""
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    db.commit()
    db.refresh(user)
    return {"ok": True, "profile": user}


@router.post("/upload-cv")
async def upload_candidate_cv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: CandidateUser = Depends(current_candidate_user),
):
    """Sube el CV base del candidato, extrae el perfil con IA y lo guarda en su cuenta."""
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "Archivo demasiado grande")

    try:
        text = extract_text(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(415, str(e))

    if not text:
        raise HTTPException(422, "No se pudo extraer texto del CV")

    parsed = parse_cv(text)
    os.makedirs(settings.upload_dir, exist_ok=True)
    filename = f"{uuid.uuid4().hex}_{os.path.basename(file.filename or 'cv')}"
    path = os.path.join(settings.upload_dir, filename)
    with open(path, "wb") as f:
        f.write(data)

    user.cv_file = path
    user.cv_text = text
    if not user.full_name and parsed.get("full_name"):
        user.full_name = parsed["full_name"]
    if not user.phone and parsed.get("phone"):
        user.phone = parsed["phone"]
    if not user.location and parsed.get("location"):
        user.location = parsed["location"]
    user.summary = parsed.get("summary") or user.summary
    user.skills = parsed.get("skills") or user.skills
    user.languages = parsed.get("languages") or user.languages
    user.experience = parsed.get("experience") or user.experience
    user.education = parsed.get("education") or user.education
    user.years_experience = parsed.get("years_experience", 0.0)

    db.commit()
    db.refresh(user)
    return {
        "ok": True,
        "message": "CV procesado y vinculado a tu cuenta exitosamente",
        "parsed": parsed,
    }


@router.get("/applications")
def list_my_applications(
    db: Session = Depends(get_db),
    user: CandidateUser = Depends(current_candidate_user),
):
    """Lista las postulaciones que ha realizado el candidato logueado."""
    stmt = (
        select(Candidate, Job, Tenant)
        .join(Job, Candidate.applied_job_id == Job.id)
        .join(Tenant, Candidate.tenant_id == Tenant.id)
        .where(
            (Candidate.candidate_user_id == user.id) | (Candidate.email == user.email)
        )
        .order_by(Candidate.id.desc())
    )
    rows = db.execute(stmt).all()
    out = []
    for cand, job, tenant in rows:
        out.append({
            "application_id": cand.id,
            "job_id": job.id,
            "job_title": job.title,
            "company_id": tenant.id,
            "company_name": tenant.name,
            "brand_color": tenant.brand_color,
            "status": cand.status,
            "applied_at": cand.created_at,
            "notes": cand.notes,
        })
    return out


@router.post("/apply/{job_id}")
def apply_with_account(
    job_id: int,
    db: Session = Depends(get_db),
    user: CandidateUser = Depends(current_candidate_user),
):
    """Postulación en 1 clic utilizando el perfil y CV ya guardados del candidato."""
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Vacante no encontrada")
    tenant = db.get(Tenant, job.tenant_id)

    # Verificar si ya postuló
    existing = db.scalar(
        select(Candidate).where(
            Candidate.applied_job_id == job.id,
            (Candidate.candidate_user_id == user.id) | (Candidate.email == user.email)
        )
    )
    if existing:
        raise HTTPException(400, "Ya te has postulado previamente a esta vacante.")

    cv_text = user.cv_text or f"{user.full_name}. {user.summary}. Habilidades: {', '.join(user.skills or [])}"
    ai_profile = analyze_candidate_profile({
        "full_name": user.full_name,
        "years_experience": user.years_experience,
        "skills": user.skills or [],
        "summary": user.summary,
        "experience": user.experience or [],
        "education": user.education or [],
    })

    cand = Candidate(
        tenant_id=job.tenant_id,
        applied_job_id=job.id,
        candidate_user_id=user.id,
        status="nuevo",
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        location=user.location,
        summary=user.summary,
        skills=user.skills or [],
        languages=user.languages or [],
        experience=user.experience or [],
        education=user.education or [],
        years_experience=user.years_experience,
        raw_text=cv_text,
        source_file=user.cv_file or "",
        consent=1,
        ai_analysis=ai_profile,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    # Enviar notificaciones de correo a ambas partes:
    # 1. Al candidato:
    notify_candidate_application(
        candidate_email=user.email,
        candidate_name=user.full_name or "Candidato",
        job_title=job.title,
        company_name=tenant.name if tenant else "Empresa",
    )

    # 2. A la empresa (buscar correo del admin o reclutador):
    company_admin = db.scalar(
        select(User).where(User.tenant_id == job.tenant_id).order_by(User.id.asc())
    )
    company_target_email = company_admin.email if company_admin else f"contacto@{tenant.name.lower().replace(' ', '')}.com"
    
    # Calcular afinidad estimada con IA
    j_dict = {
        "title": job.title,
        "required_skills": job.required_skills,
        "min_years": job.min_years,
        "description": job.description,
    }
    match_data = explain_job_match({
        "full_name": user.full_name,
        "years_experience": user.years_experience,
        "skills": user.skills or [],
        "summary": user.summary
    }, j_dict)

    notify_company_new_candidate(
        company_email=company_target_email,
        company_name=tenant.name if tenant else "Empresa",
        candidate_name=user.full_name or "Candidato",
        candidate_email=user.email,
        job_title=job.title,
        years_experience=user.years_experience,
        skills=user.skills or [],
        match_score=match_data.get("ai_fit_score"),
    )

    return {
        "ok": True,
        "message": f"¡Postulación enviada exitosamente a {tenant.name if tenant else 'la empresa'}!",
        "application_id": cand.id,
        "email_notified": True,
    }


@router.get("/notifications")
def get_recent_notifications():
    """Consulta el historial de notificaciones recientes por email."""
    return {
        "smtp_configured": is_smtp_configured(),
        "smtp_host": settings.smtp_host,
        "smtp_user": settings.smtp_user or "No configurado (Modo Simulación)",
        "notifications": RECENT_NOTIFICATIONS[:20],
    }


@router.post("/test-smtp")
def test_smtp_email(data: SmtpTestIn):
    """Envía un correo de prueba para verificar la conexión con Gmail / SMTP."""
    result = send_email(
        to_email=data.test_email,
        subject="Prueba de Conexión de Correo — CVFlow",
        html_content="""
        <div style="font-family:sans-serif;padding:20px;border:1px solid #e2e8f0;border-radius:8px;">
          <h2 style="color:#1e40af;">Conexión Exitosa con CVFlow 🎉</h2>
          <p>Este es un correo de prueba enviado por la plataforma de selección de CVFlow.</p>
          <p>Tu configuración de notificaciones y Gmail está funcionando correctamente.</p>
        </div>
        """
    )
    return result
