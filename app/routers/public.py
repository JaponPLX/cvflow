import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Candidate, Job, Tenant
from ..schemas import CandidateOut, PublicApplyOut, PublicJobOut
from ..services.ai import analyze_candidate_profile, coach_cv, explain_job_match
from ..services.extractor import extract_text
from ..services.parser import parse_cv

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/companies")
def list_companies(db: Session = Depends(get_db)):
    """Lista empresas disponibles en la plataforma con ofertas laborales."""
    tenants = db.scalars(select(Tenant)).all()
    out = []
    for t in tenants:
        jobs_count = db.query(Job).filter(Job.tenant_id == t.id).count()
        out.append({
            "id": t.id,
            "name": t.name,
            "brand_color": t.brand_color,
            "open_jobs": jobs_count
        })
    return out


@router.get("/jobs", response_model=list[PublicJobOut])
def list_public_jobs(company_id: Optional[int] = None, q: str = "", db: Session = Depends(get_db)):
    """Lista vacantes públicas abiertas para candidatos."""
    query = select(Job, Tenant).join(Tenant, Job.tenant_id == Tenant.id)
    if company_id:
        query = query.where(Job.tenant_id == company_id)
    if q:
        like = f"%{q}%"
        query = query.where(Job.title.ilike(like) | Job.description.ilike(like))

    results = db.execute(query.order_by(Job.id.desc())).all()
    out = []
    for job, tenant in results:
        out.append(PublicJobOut(
            id=job.id,
            tenant_id=tenant.id,
            title=job.title,
            description=job.description,
            required_skills=job.required_skills,
            min_years=job.min_years,
            target_candidates=job.target_candidates or 5,
            company=tenant.name,
            brand_color=tenant.brand_color,
            created_at=job.created_at,
        ))
    return out


@router.get("/jobs/{job_id}", response_model=PublicJobOut)
def get_public_job(job_id: int, db: Session = Depends(get_db)):
    """Detalle de una vacante pública."""
    row = db.execute(select(Job, Tenant).join(Tenant, Job.tenant_id == Tenant.id).where(Job.id == job_id)).first()
    if not row:
        raise HTTPException(404, "Vacante no encontrada")
    job, tenant = row
    return PublicJobOut(
        id=job.id,
        tenant_id=tenant.id,
        title=job.title,
        description=job.description,
        required_skills=job.required_skills,
        min_years=job.min_years,
        target_candidates=job.target_candidates or 5,
        company=tenant.name,
        brand_color=tenant.brand_color,
        created_at=job.created_at,
    )


@router.post("/apply", response_model=PublicApplyOut)
async def public_apply(
    job_id: int = Form(...),
    full_name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    consent: bool = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Postulación directa de un candidato a una vacante con subida de CV."""
    if not consent:
        raise HTTPException(400, "Debes aceptar el consentimiento de tratamiento de datos personales.")

    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "La vacante no existe.")

    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "Archivo demasiado grande (máximo 10 MB).")

    try:
        text = extract_text(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(415, str(e))

    if not text:
        raise HTTPException(422, "No se pudo extraer texto del archivo.")

    parsed = parse_cv(text)
    os.makedirs(settings.upload_dir, exist_ok=True)
    filename = f"{uuid.uuid4().hex}_{os.path.basename(file.filename or 'cv')}"
    path = os.path.join(settings.upload_dir, filename)
    with open(path, "wb") as f:
        f.write(data)

    cand_name = full_name.strip() or parsed.get("full_name") or "Candidato Postulado"
    cand_email = email.strip() or parsed.get("email") or ""
    cand_phone = phone.strip() or parsed.get("phone") or ""

    c_dict = {
        "full_name": cand_name,
        "years_experience": parsed.get("years_experience", 0),
        "skills": parsed.get("skills", []),
        "summary": parsed.get("summary", ""),
        "experience": parsed.get("experience", []),
        "education": parsed.get("education", []),
    }
    ai_profile = analyze_candidate_profile(c_dict)

    cand = Candidate(
        tenant_id=job.tenant_id,
        applied_job_id=job.id,
        status="nuevo",
        full_name=cand_name,
        email=cand_email,
        phone=cand_phone,
        location=parsed.get("location", ""),
        summary=parsed.get("summary", ""),
        skills=parsed.get("skills", []),
        languages=parsed.get("languages", []),
        experience=parsed.get("experience", []),
        education=parsed.get("education", []),
        years_experience=parsed.get("years_experience", 0.0),
        raw_text=text,
        source_file=path,
        consent=1,
        ai_analysis=ai_profile,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    feedback = coach_cv(text, {"title": job.title, "required_skills": job.required_skills, "description": job.description})

    # Notificaciones automáticas por correo electrónico
    from ..models import User
    from ..services.email import notify_candidate_application, notify_company_new_candidate
    tenant = db.get(Tenant, job.tenant_id)
    company_name = tenant.name if tenant else "Empresa"
    if cand_email:
        notify_candidate_application(
            candidate_email=cand_email,
            candidate_name=cand_name,
            job_title=job.title,
            company_name=company_name
        )

    company_user = db.scalar(select(User).where(User.tenant_id == job.tenant_id).order_by(User.id.asc()))
    company_email = company_user.email if company_user else f"rrhh@{company_name.lower().replace(' ', '')}.com"
    match_score = feedback.get("overall_score")
    notify_company_new_candidate(
        company_email=company_email,
        company_name=company_name,
        candidate_name=cand_name,
        candidate_email=cand_email,
        job_title=job.title,
        years_experience=parsed.get("years_experience", 0.0),
        skills=parsed.get("skills", []),
        match_score=match_score
    )

    return PublicApplyOut(
        id=cand.id,
        full_name=cand.full_name,
        email=cand.email,
        message=f"¡Postulación recibida con éxito para el cargo '{job.title}'! Te hemos enviado un correo de confirmación.",
        coach_feedback=feedback
    )


@router.post("/coach")
async def public_coach_cv(
    file: Optional[UploadFile] = File(None),
    cv_text: str = Form(""),
    job_id: Optional[int] = Form(None),
    db: Session = Depends(get_db)
):
    """Herramienta interactiva para que un candidato evalúe su CV con IA."""
    extracted = cv_text
    if file and file.filename:
        data = await file.read()
        try:
            extracted = extract_text(file.filename, data)
        except Exception as e:
            raise HTTPException(415, f"Error leyendo archivo: {e}")

    if not extracted or len(extracted.strip()) < 20:
        raise HTTPException(400, "Por favor sube un archivo con texto o escribe el contenido de tu CV.")

    target_job = None
    if job_id:
        j = db.get(Job, job_id)
        if j:
            target_job = {"title": j.title, "required_skills": j.required_skills, "description": j.description}

    return coach_cv(extracted, target_job)
