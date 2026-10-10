from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import audit, current_user, require_roles
from ..models import Candidate, Job, User
from ..schemas import JobIn, JobOut, RankedCandidate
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
    for c in cands:
        r = score_candidate(c, job, corpus)
        out.append(RankedCandidate(candidate_id=c.id, full_name=c.full_name, score=r["score"],
                                   matched_skills=r["matched"], missing_skills=r["missing"],
                                   explanation=r["explanation"]))
    return sorted(out, key=lambda x: x.score, reverse=True)[:top]
