"""Ranking explicable: habilidades requeridas + similitud de texto (TF-IDF) + años."""
import math
import re
from collections import Counter

TOKEN = re.compile(r"[a-záéíóúñü+#]{3,}", re.I)


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in TOKEN.findall(text)]


def _tfidf_cosine(a: str, b: str, corpus: list[str]) -> float:
    docs = [set(_tokens(d)) for d in corpus] or [set()]
    n = len(docs)

    def vec(text):
        tf = Counter(_tokens(text))
        return {t: c * (math.log((1 + n) / (1 + sum(t in d for d in docs))) + 1) for t, c in tf.items()}

    va, vb = vec(a), vec(b)
    dot = sum(va[t] * vb.get(t, 0) for t in va)
    na = math.sqrt(sum(x * x for x in va.values()))
    nb = math.sqrt(sum(x * x for x in vb.values()))
    return dot / (na * nb) if na and nb else 0.0


def score_candidate(candidate, job, corpus: list[str]) -> dict:
    required = [s.lower() for s in job.required_skills]
    have = {s.lower() for s in (candidate.skills or [])}
    matched = [s for s in required if s in have]
    missing = [s for s in required if s not in have]
    skill_score = len(matched) / len(required) if required else 0.5
    text_score = _tfidf_cosine(candidate.raw_text or "", job.description, corpus)
    exp_score = 1.0 if not job.min_years else min(candidate.years_experience / job.min_years, 1.0)
    total = round(100 * (0.5 * skill_score + 0.3 * min(text_score * 2, 1) + 0.2 * exp_score), 1)
    explanation = (
        f"Habilidades: {len(matched)}/{len(required) or 0} requeridas. "
        f"Experiencia: {candidate.years_experience:g} años (mínimo {job.min_years:g}). "
        f"Similitud con la descripción: {round(text_score * 100)}%."
    )
    return {"score": total, "matched": matched, "missing": missing, "explanation": explanation}
