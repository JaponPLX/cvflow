from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import audit, current_user, require_roles
from ..models import Candidate, Job, User
from ..schemas import AICoachIn, AIConfigIn, JobGenerateIn
from ..services.ai import (
    analyze_candidate_profile,
    coach_cv,
    explain_job_match,
    generate_job_description,
    get_ai_status,
)

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status")
def status():
    """Retorna el estado de los modelos de IA configurados."""
    return get_ai_status()


@router.post("/configure")
def configure_ai(data: AIConfigIn, user: User = Depends(require_roles("admin"))):
    """Permite al administrador configurar o actualizar las API keys de IA en caliente."""
    if data.gemini_api_key is not None:
        settings.gemini_api_key = data.gemini_api_key.strip()
    if data.openai_api_key is not None:
        settings.openai_api_key = data.openai_api_key.strip()
    if data.anthropic_api_key is not None:
        settings.anthropic_api_key = data.anthropic_api_key.strip()
    if data.ai_provider is not None:
        settings.ai_provider = data.ai_provider.strip()
    return {"ok": True, "status": get_ai_status()}


@router.post("/generate-job")
def generate_job(data: JobGenerateIn, user: User = Depends(require_roles("admin", "recruiter"))):
    """Genera una vacante completa con descripción, requisitos y habilidades usando IA."""
    if not data.title.strip():
        raise HTTPException(400, "El título de la vacante es obligatorio")
    return generate_job_description(data.title, data.notes)


@router.post("/analyze-candidate/{candidate_id}")
def analyze_candidate(candidate_id: int, db: Session = Depends(get_db),
                      user: User = Depends(current_user)):
    """Genera o actualiza el análisis profundo del candidato (resumen, fortalezas, preguntas de entrevista)."""
    cand = db.get(Candidate, candidate_id)
    if not cand or cand.tenant_id != user.tenant_id:
        raise HTTPException(404, "Candidato no encontrado")

    cand_dict = {
        "full_name": cand.full_name,
        "years_experience": cand.years_experience,
        "skills": cand.skills,
        "summary": cand.summary,
        "experience": cand.experience,
        "education": cand.education,
    }
    analysis = analyze_candidate_profile(cand_dict)
    cand.ai_analysis = analysis
    db.commit()
    db.refresh(cand)
    audit(db, user, "ai_analyze", "candidate", cand.id)
    return analysis


@router.post("/match-explanation/{job_id}/{candidate_id}")
def match_explanation(job_id: int, candidate_id: int, db: Session = Depends(get_db),
                      user: User = Depends(current_user)):
    """Genera un análisis cualitativo con IA sobre el encaje entre candidato y vacante."""
    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")
    cand = db.get(Candidate, candidate_id)
    if not cand or cand.tenant_id != user.tenant_id:
        raise HTTPException(404, "Candidato no encontrado")

    c_dict = {
        "full_name": cand.full_name,
        "years_experience": cand.years_experience,
        "skills": cand.skills,
        "summary": cand.summary,
    }
    j_dict = {
        "title": job.title,
        "required_skills": job.required_skills,
        "min_years": job.min_years,
        "description": job.description,
    }
    return explain_job_match(c_dict, j_dict)


@router.post("/coach-cv")
def get_cv_coaching(data: AICoachIn, db: Session = Depends(get_db),
                    user: User = Depends(current_user)):
    """Entrega feedback al reclutador o evaluador sobre el texto del CV."""
    target_job = None
    if data.job_id:
        j = db.get(Job, data.job_id)
        if j and j.tenant_id == user.tenant_id:
            target_job = {"title": j.title, "required_skills": j.required_skills, "description": j.description}
    return coach_cv(data.cv_text, target_job)


from pydantic import BaseModel

class SelectTopIn(BaseModel):
    target_count: int = 5


@router.post("/select-top/{job_id}")
def select_top_candidates(
    job_id: int,
    data: SelectTopIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user)
):
    """La IA evalúa todos los CVs postulados y selecciona a los mejores N según la vacante."""
    from ..services.ai import select_best_candidates
    from sqlalchemy import select

    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")

    # Obtener candidatos vinculados o todo el pool de candidatos de la empresa
    stmt = select(Candidate).where(Candidate.tenant_id == user.tenant_id)
    cands = db.scalars(stmt).all()

    # Si hay candidatos con applied_job_id, priorizarlos
    applied_for_this = [c for c in cands if c.applied_job_id == job_id]
    pool = applied_for_this if applied_for_this else cands

    candidates_dicts = []
    for c in pool:
        candidates_dicts.append({
            "id": c.id,
            "full_name": c.full_name,
            "email": c.email,
            "years_experience": c.years_experience,
            "skills": c.skills or [],
            "summary": c.summary or "",
        })

    job_dict = {
        "title": job.title,
        "required_skills": job.required_skills or [],
        "min_years": job.min_years,
        "description": job.description or ""
    }

    selection_result = select_best_candidates(candidates_dicts, job_dict, target_count=data.target_count)
    selection_result["target_candidates"] = data.target_count
    selection_result["selected_count"] = len(selection_result.get("selected_candidates", []))

    # Actualizar la vacante con la selección y cantidad solicitada
    job.target_candidates = data.target_count
    job.ai_selection = selection_result
    db.commit()
    db.refresh(job)

    # Opcional: Marcar a los seleccionados con status="seleccionado" o "entrevista"
    selected_ids = {s["candidate_id"] for s in selection_result.get("selected_candidates", [])}
    for c in pool:
        if c.id in selected_ids and c.status == "nuevo":
            c.status = "entrevista"
    db.commit()

    return selection_result


class EvaluateCVsIn(BaseModel):
    target_count: int = 5


@router.post("/evaluate-cvs/{job_id}")
def evaluate_job_cvs(
    job_id: int,
    data: EvaluateCVsIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """La IA revisa CV por CV meticulosamente y devuelve el porcentaje de afinidad,
    cuáles son los candidatos adecuados para ser seleccionados, fortalezas y brechas.
    """
    from ..services.ai import evaluate_all_candidates_cv_by_cv
    from sqlalchemy import select

    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")

    stmt = select(Candidate).where(Candidate.tenant_id == user.tenant_id)
    cands = db.scalars(stmt).all()

    applied_for_this = [c for c in cands if c.applied_job_id == job_id]
    pool = applied_for_this if applied_for_this else cands

    candidates_dicts = []
    c_map = {}
    for c in pool:
        c_map[c.id] = c
        candidates_dicts.append({
            "id": c.id,
            "full_name": c.full_name,
            "email": c.email,
            "years_experience": c.years_experience,
            "skills": c.skills or [],
            "summary": c.summary or "",
            "raw_text": c.raw_text or "",
        })

    job_dict = {
        "title": job.title,
        "required_skills": job.required_skills or [],
        "min_years": job.min_years,
        "description": job.description or "",
    }

    report = evaluate_all_candidates_cv_by_cv(candidates_dicts, job_dict, target_count=data.target_count)

    # Persistir el análisis individual en cada candidato
    for ev in report.get("evaluations", []):
        cid = ev.get("candidate_id")
        cand_obj = c_map.get(cid)
        if cand_obj:
            cand_obj.ai_analysis = {
                "match_percentage": ev.get("match_percentage"),
                "is_suitable": ev.get("is_suitable"),
                "suitability_level": ev.get("suitability_level"),
                "strengths": ev.get("strengths", []),
                "gaps": ev.get("gaps", []),
                "reasoning": ev.get("reasoning", ""),
                "recommended_action": ev.get("recommended_action", ""),
            }

    # Guardar en la vacante
    job.target_candidates = data.target_count
    job.ai_selection = {
        "target_count": data.target_count,
        "total_evaluated": report.get("total_evaluated", 0),
        "suitable_count": len(report.get("suitable_candidates", [])),
        "selected_candidates": [
            {
                "candidate_id": r["candidate_id"],
                "rank": idx + 1,
                "full_name": r["full_name"],
                "email": r["email"],
                "match_score": r["match_percentage"],
                "suitability_level": r["suitability_level"],
                "selection_reason": r["reasoning"],
                "key_highlights": r["strengths"],
            }
            for idx, r in enumerate(report.get("recommended_shortlist", []))
        ],
        "executive_summary": report.get("executive_summary", ""),
    }

    db.commit()
    audit(db, user, "ai_evaluate_cvs", "job", job.id)

    return report


@router.post("/evaluate-candidate-cv/{job_id}/{candidate_id}")
def evaluate_single_cv(
    job_id: int,
    candidate_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Evalúa un CV individual para una vacante específica con porcentaje e idoneidad."""
    from ..services.ai import evaluate_candidate_cv

    job = db.get(Job, job_id)
    if not job or job.tenant_id != user.tenant_id:
        raise HTTPException(404, "Vacante no encontrada")

    cand = db.get(Candidate, candidate_id)
    if not cand or cand.tenant_id != user.tenant_id:
        raise HTTPException(404, "Candidato no encontrado")

    cand_dict = {
        "id": cand.id,
        "full_name": cand.full_name,
        "email": cand.email,
        "years_experience": cand.years_experience,
        "skills": cand.skills or [],
        "summary": cand.summary or "",
        "raw_text": cand.raw_text or "",
    }
    job_dict = {
        "title": job.title,
        "required_skills": job.required_skills or [],
        "min_years": job.min_years,
        "description": job.description or "",
    }

    result = evaluate_candidate_cv(cand_dict, job_dict)
    cand.ai_analysis = {
        "match_percentage": result.get("match_percentage"),
        "is_suitable": result.get("is_suitable"),
        "suitability_level": result.get("suitability_level"),
        "strengths": result.get("strengths", []),
        "gaps": result.get("gaps", []),
        "reasoning": result.get("reasoning", ""),
        "recommended_action": result.get("recommended_action", ""),
    }
    db.commit()
    audit(db, user, "ai_evaluate_single_cv", "candidate", cand.id)

    return result


