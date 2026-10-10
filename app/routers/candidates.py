import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import audit, current_user, require_roles
from ..models import Candidate, User
from ..schemas import CandidateOut, CandidateUpdate
from ..services.extractor import extract_text
from ..services.generator import build_pdf
from ..services.parser import parse_cv

router = APIRouter(prefix="/candidates", tags=["candidates"])


def _get(db: Session, user: User, cid: int) -> Candidate:
    c = db.get(Candidate, cid)
    if not c or c.tenant_id != user.tenant_id:  # aislamiento entre empresas
        raise HTTPException(404, "Candidato no encontrado")
    return c


@router.post("/upload", response_model=CandidateOut, status_code=201)
async def upload_cv(file: UploadFile = File(...), consent: bool = Query(False),
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin", "recruiter"))):
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "Archivo demasiado grande")
    try:
        text = extract_text(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(415, str(e))
    if not text:
        raise HTTPException(422, "No se pudo extraer texto (¿PDF escaneado? Falta OCR)")

    parsed = parse_cv(text)
    os.makedirs(settings.upload_dir, exist_ok=True)
    path = os.path.join(settings.upload_dir, f"{uuid.uuid4().hex}_{os.path.basename(file.filename or 'cv')}")
    with open(path, "wb") as f:
        f.write(data)

    cand = Candidate(tenant_id=user.tenant_id, raw_text=text, source_file=path,
                     consent=int(consent), **{k: v for k, v in parsed.items()
                                              if k in CandidateOut.model_fields and k not in ("id", "created_at")})
    db.add(cand)
    db.commit()
    db.refresh(cand)
    audit(db, user, "upload", "candidate", cand.id)
    return cand


@router.get("", response_model=list[CandidateOut])
def list_candidates(q: str = "", skill: str = "", min_years: float = 0,
                    limit: int = Query(50, le=200), offset: int = 0,
                    db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(Candidate).where(Candidate.tenant_id == user.tenant_id,
                                   Candidate.years_experience >= min_years)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Candidate.full_name.ilike(like), Candidate.raw_text.ilike(like)))
    rows = db.scalars(stmt.order_by(Candidate.id.desc()).limit(limit).offset(offset)).all()
    if skill:
        rows = [c for c in rows if skill.lower() in [s.lower() for s in c.skills]]
    return rows


@router.get("/{cid}", response_model=CandidateOut)
def get_candidate(cid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return _get(db, user, cid)


@router.patch("/{cid}", response_model=CandidateOut)
def update_candidate(cid: int, data: CandidateUpdate, db: Session = Depends(get_db),
                     user: User = Depends(require_roles("admin", "recruiter"))):
    c = _get(db, user, cid)
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    db.commit()
    db.refresh(c)
    audit(db, user, "update", "candidate", c.id)
    return c


@router.delete("/{cid}", status_code=204)
def delete_candidate(cid: int, db: Session = Depends(get_db),
                     user: User = Depends(require_roles("admin"))):
    """Derecho al olvido (GDPR / Ley 1581)."""
    c = _get(db, user, cid)
    if c.source_file and os.path.exists(c.source_file):
        os.remove(c.source_file)
    db.delete(c)
    db.commit()
    audit(db, user, "delete", "candidate", cid)


@router.get("/{cid}/cv.pdf")
def candidate_pdf(cid: int, lang: str = "", anonymize: bool = False,
                  db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = _get(db, user, cid)
    pdf = build_pdf(c, brand_color=user.tenant.brand_color, company=user.tenant.name,
                    lang=lang or user.tenant.default_language, anonymize=anonymize)
    audit(db, user, "export_pdf", "candidate", cid)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="cv_{cid}.pdf"'})
