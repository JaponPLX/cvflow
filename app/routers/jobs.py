from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import audit, current_user, require_roles
from ..models import Candidate, Job, User
from ..schemas import JobIn, JobOut, RankedCandidate
from ..services.ai import explain_job_match
from ..services.ranking import score_candidate

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("", response_model=JobOut, status_code=201)
def create_job(data: JobIn, db: Session = Depends(get_db),
               user: User = Depends(require_roles("admin", "recruiter"))):
    job = Job(tenant_id=user.tenant_id, **data.model_dump())
    db.add(job)
    db.commit()
    db.refresh(job)
    audit(db, user, "create", "job", job.id)
    return job


@router.get("", response_model=list[JobOut])
def list_jobs(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return db.scalars(select(Job).where(Job.tenant_id == user.tenant_id)).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")
    return job


class JobUpdateIn(BaseModel):
    title: str | None = None
    description: str | None = None
    required_skills: list[str] | None = None
    min_years: float | None = None
    target_candidates: int | None = None


@router.patch("/{job_id}", response_model=JobOut)
def update_job(
    job_id: int,
    data: JobUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "recruiter"))
):
    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(job, k, v)
    db.commit()
    db.refresh(job)
    return job


@router.get("/{job_id}/ranking", response_model=list[RankedCandidate])
def rank(job_id: int, top: int = 20, db: Session = Depends(get_db),
         user: User = Depends(current_user)):
    """Ranking explicable: la IA recomienda, la persona decide."""
    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")
    cands = db.scalars(select(Candidate).where(Candidate.tenant_id == user.tenant_id)).all()
    corpus = [c.raw_text for c in cands] + [job.description]
    out = []
    j_dict = {
        "title": job.title,
        "required_skills": job.required_skills,
        "min_years": job.min_years,
        "description": job.description
    }
    for c in cands:
        r = score_candidate(c, job, corpus)
        ai_match = explain_job_match({
            "full_name": c.full_name,
            "years_experience": c.years_experience,
            "skills": c.skills,
            "summary": c.summary
        }, j_dict)
        ai_info = c.ai_analysis or {}
        out.append(RankedCandidate(
            candidate_id=c.id,
            full_name=c.full_name,
            score=r["score"],
            matched_skills=r["matched"],
            missing_skills=r["missing"],
            explanation=r["explanation"],
            ai_fit_score=ai_info.get("match_percentage") or ai_match.get("ai_fit_score"),
            ai_reasoning=ai_info.get("reasoning") or ai_match.get("reasoning"),
            status=c.status or "nuevo",
            email=c.email or "",
            is_suitable=ai_info.get("is_suitable"),
            suitability_level=ai_info.get("suitability_level"),
        ))
    return sorted(out, key=lambda x: x.score, reverse=True)[:top]


class JobBatchNotifyIn(BaseModel):
    selected_candidate_ids: list[int] = []
    rejected_candidate_ids: list[int] = []
    stage_name: str = "Siguiente Fase / Entrevista Técnica"
    selected_message: str = ""
    rejected_message: str = ""


@router.post("/{job_id}/notify-candidates")
def notify_job_candidates_batch(
    job_id: int,
    data: JobBatchNotifyIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "recruiter")),
):
    """Notifica en lote a los candidatos de una vacante:
    - A los elegidos: aviso de avance a la siguiente fase.
    - A los no elegidos: mensaje cordial de agradecimiento por postularse y no selección.
    """
    from ..services.email import notify_candidate_not_selected, notify_candidate_stage_advance

    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")

    sent_selected = 0
    sent_rejected = 0
    company_name = user.tenant.name

    for cid in data.selected_candidate_ids:
        c = db.get(Candidate, cid)
        if c and c.tenant_id == user.tenant_id and c.email:
            notify_candidate_stage_advance(
                candidate_email=c.email,
                candidate_name=c.full_name or "Candidato",
                job_title=job.title,
                company_name=company_name,
                stage_name=data.stage_name,
                custom_message=data.selected_message or None,
            )
            c.status = "entrevista"
            sent_selected += 1

    for cid in data.rejected_candidate_ids:
        c = db.get(Candidate, cid)
        if c and c.tenant_id == user.tenant_id and c.email:
            notify_candidate_not_selected(
                candidate_email=c.email,
                candidate_name=c.full_name or "Candidato",
                job_title=job.title,
                company_name=company_name,
                custom_message=data.rejected_message or None,
            )
            c.status = "descartado"
            sent_rejected += 1

    db.commit()
    audit(db, user, "batch_notify_candidates", "job", job.id)

    return {
        "ok": True,
        "job_id": job.id,
        "job_title": job.title,
        "selected_notified_count": sent_selected,
        "rejected_notified_count": sent_rejected,
        "message": f"Se notificó a {sent_selected} candidatos seleccionados y a {sent_rejected} no seleccionados exitosamente.",
    }

