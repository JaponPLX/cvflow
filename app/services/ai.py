"""Servicio Unificado de Inteligencia Artificial para CVFlow.

Soporta:
1. Google Gemini (GEMINI_API_KEY)
2. OpenAI (OPENAI_API_KEY)
3. Anthropic Claude (ANTHROPIC_API_KEY)
4. Motor Inteligente Heurístico (Built-in Fallback sin internet / sin costo)
"""
import json
import logging
import re
from typing import Any

import httpx

from ..config import settings

logger = logging.getLogger(__name__)


def clean_json_text(text: str) -> str:
    """Remueve bloques markdown ```json ... ```."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def get_active_provider() -> tuple[str, str, str]:
    """Retorna (provider_name, api_key, model_name)."""
    pref = (settings.ai_provider or "auto").lower()
    if pref == "gemini" or (pref == "auto" and settings.gemini_api_key):
        if settings.gemini_api_key:
            return "gemini", settings.gemini_api_key, settings.gemini_model or "gemini-1.5-flash"
    if pref == "openai" or (pref == "auto" and settings.openai_api_key):
        if settings.openai_api_key:
            return "openai", settings.openai_api_key, settings.openai_model or "gpt-4o-mini"
    if pref == "anthropic" or (pref == "auto" and settings.anthropic_api_key):
        if settings.anthropic_api_key:
            return "anthropic", settings.anthropic_api_key, settings.llm_model or "claude-3-5-haiku-20241022"
    return "local", "", "motor-inteligente-local"


def get_ai_status() -> dict[str, Any]:
    prov, _, model = get_active_provider()
    return {
        "active_provider": prov,
        "model": model,
        "is_live": prov != "local",
        "providers_configured": {
            "gemini": bool(settings.gemini_api_key),
            "openai": bool(settings.openai_api_key),
            "anthropic": bool(settings.anthropic_api_key),
        },
        "description": (
            f"Conectado en vivo con {prov.capitalize()} ({model})"
            if prov != "local"
            else "Modo inteligente local activo (sin costo). Ingresa tu API Key de Gemini, OpenAI o Claude para activar el LLM en vivo."
        )
    }


def call_llm_text(prompt: str, system_prompt: str = "") -> str:
    """Ejecuta una petición a la IA activa y devuelve el texto de respuesta."""
    prov, api_key, model = get_active_provider()
    if prov == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        full_content = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        payload = {
            "contents": [{"parts": [{"text": full_content}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2048}
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
            logger.warning(f"Gemini API error {resp.status_code}: {resp.text}")

    elif prov == "openai":
        url = "https://api.openai.com/v1/chat/completions"
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {"model": model, "messages": messages, "temperature": 0.2}
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            logger.warning(f"OpenAI API error {resp.status_code}: {resp.text}")

    elif prov == "anthropic":
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        msg = client.messages.create(
            model=model,
            max_tokens=2048,
            system=system_prompt or "Eres un asistente experto en recursos humanos y reclutamiento técnico.",
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")

    raise RuntimeError(f"Proveedor {prov} no disponible o falló llamada remota")


def call_llm_json(prompt: str, system_prompt: str = "") -> dict[str, Any] | None:
    """Intenta llamar al LLM solicitando JSON y lo parsea."""
    prov, _, _ = get_active_provider()
    if prov == "local":
        return None
    sys_inst = (system_prompt + "\n" if system_prompt else "") + "Responde ÚNICAMENTE con un JSON válido, sin bloques de código ni comentarios."
    try:
        raw = call_llm_text(prompt, system_prompt=sys_inst)
        cleaned = clean_json_text(raw)
        return json.loads(cleaned)
    except Exception as e:
        logger.info(f"Fallo en llamada LLM JSON ({e}), recurriendo al motor heurístico.")
        return None


# -------------------------------------------------------------
# 1. GENERADOR DE VACANTES CON IA
# -------------------------------------------------------------
def generate_job_description(title: str, notes: str = "") -> dict[str, Any]:
    """Genera descripción, requerimientos y habilidades clave a partir de un cargo."""
    prompt = f"""Genera una vacante laboral estructurada en español para el cargo: '{title}'.
Notas adicionales: '{notes}'.
Devuelve exactamente un JSON con estas claves:
- "title": (string) cargo formal profesional
- "description": (string) descripción atractiva del puesto con contexto, responsabilidades y perfil ideal
- "required_skills": (lista de strings) 4 a 8 habilidades técnicas o competencias clave en minúsculas
- "min_years": (float o int) años mínimos de experiencia sugeridos
"""
    result = call_llm_json(prompt, "Eres un director de Recursos Humanos y Talent Acquisition.")
    if result and "title" in result and "description" in result:
        return {
            "title": str(result.get("title", title)),
            "description": str(result.get("description", "")),
            "required_skills": [str(s).lower().strip() for s in result.get("required_skills", [])],
            "min_years": float(result.get("min_years", 2.0))
        }

    # Fallback inteligente local
    lower = title.lower()
    skills = []
    years = 2.0
    if any(k in lower for k in ["senior", "sr", "lead", "arquitecto", "gerente", "director"]):
        years = 5.0
    elif any(k in lower for k in ["junior", "jr", "trainee", "practicante"]):
        years = 0.5
    else:
        years = 2.0

    tech_map = {
        "python": ["python", "fastapi", "sql", "docker", "git"],
        "data": ["python", "sql", "power bi", "tableau", "machine learning"],
        "react": ["react", "javascript", "typescript", "html", "css"],
        "frontend": ["javascript", "typescript", "react", "html", "css", "git"],
        "backend": ["python", "sql", "docker", "fastapi", "linux", "git"],
        "devops": ["docker", "kubernetes", "aws", "linux", "git", "ci/cd"],
        "ventas": ["ventas", "negociación", "servicio al cliente", "comunicación", "crm"],
        "contab": ["contabilidad", "excel", "sap", "finanzas", "análisis"],
        "rrhh": ["liderazgo", "gestión de equipos", "comunicación", "entrevistas", "scrum"],
    }
    for key, sk in tech_map.items():
        if key in lower:
            skills.extend(sk)
    if not skills:
        skills = ["comunicación", "liderazgo", "resolución de problemas", "trabajo en equipo"]

    desc = f"""Estamos en búsqueda de un(a) profesional apasionado(a) y proactivo(a) para incorporarse a nuestro equipo en el rol de {title.strip()}.

Responsabilidades clave:
• Liderar y ejecutar iniciativas estratégicas asociadas a las metas del área.
• Diseñar soluciones efectivas, optimizando flujos de trabajo y asegurando altos estándares de calidad.
• Colaborar interdisciplinariamente con diferentes áreas para maximizar el impacto de los proyectos.
• Proponer mejoras continuas fundamentadas en métricas y buenas prácticas de la industria.

Requisitos:
• Experiencia demostrable en funciones afines (mínimo {years:g} años).
• Dominio de competencias clave como {', '.join(skills[:4])}.
• Capacidad de comunicación asertiva, resolución de problemas y orientación a resultados."""

    return {
        "title": title.strip().title(),
        "description": desc,
        "required_skills": sorted(list(set(skills)))[:7],
        "min_years": years
    }


# -------------------------------------------------------------
# 2. ANÁLISIS DE CANDIDATO Y PREGUNTAS DE ENTREVISTA CON IA
# -------------------------------------------------------------
def analyze_candidate_profile(cand: dict[str, Any]) -> dict[str, Any]:
    """Analiza a fondo el perfil del candidato, genera fortalezas, áreas de mejora y preguntas."""
    prompt = f"""Analiza exhaustivamente el siguiente perfil de candidato para selección de personal:
Nombre: {cand.get('full_name')}
Años experiencia: {cand.get('years_experience')}
Habilidades: {cand.get('skills')}
Resumen: {cand.get('summary')}
Experiencia: {cand.get('experience')}
Educación: {cand.get('education')}

Devuelve exactamente un JSON con:
- "summary": (string) síntesis profesional ejecutiva del perfil (máximo 3 líneas)
- "seniority": (string) 'Junior' | 'Semi-Senior' | 'Senior' | 'Lead / Directivo'
- "strengths": (lista de strings) 3-4 fortalezas más destacadas
- "areas_for_growth": (lista de strings) 2-3 aspectos a profundizar o validar en entrevista
- "interview_questions": (lista de objetos {{"category": string, "question": string}}) 4 preguntas sugeridas (técnicas, conductuales y de resolución de retos)
- "hiring_recommendation": (string) "Avanzar a entrevista prioritaria" | "Recomendado para proceso técnico" | "Revisión complementaria"
"""
    result = call_llm_json(prompt, "Eres un psicólogo organizacional y reclutador técnico senior.")
    if result and "strengths" in result and "interview_questions" in result:
        return result

    # Fallback inteligente local
    years = float(cand.get("years_experience", 0))
    skills = [str(s).lower() for s in cand.get("skills", [])]
    if years >= 6:
        seniority = "Senior / Especialista"
        recom = "Avanzar a entrevista técnica prioritaria"
    elif years >= 3:
        seniority = "Semi-Senior"
        recom = "Recomendado para proceso técnico"
    elif years >= 1:
        seniority = "Junior Avanzado"
        recom = "Perfil con potencial, verificar fundamentos"
    else:
        seniority = "Trainee / Junior Inicial"
        recom = "Revisión para posiciones de inicio o formación"

    skills_text = ", ".join(skills[:5]) if skills else "habilidades generales"
    summary = f"Profesional con aproximadamente {years:g} años de trayectoria, con experiencia evidenciada en {skills_text} y orientación a metas."

    strengths = [
        f"Trayectoria con {years:g} años de evolución profesional continua.",
        f"Dominio de herramientas centrales del perfil: {skills_text}.",
        "Experiencia estructurada en entrega de proyectos y colaboración."
    ]
    areas = [
        "Validar el nivel de autonomía y toma de decisiones en proyectos críticos.",
        "Profundizar en la capacidad de adaptación ante cambios tecnológicos o metodológicos."
    ]
    questions = [
        {
            "category": "Técnica / Competencias",
            "question": f"¿Cómo has aplicado {skills[0] if skills else 'tus competencias principales'} para resolver un desafío complejo o un cuello de botella reciente?"
        },
        {
            "category": "Resolución de Problemas",
            "question": "Descríbeme una situación en la que una entrega o proyecto no salió según lo planeado. ¿Qué acciones tomaste?"
        },
        {
            "category": "Liderazgo & Trabajo en Equipo",
            "question": "¿Cómo gestionas desacuerdos o diferencias de criterio técnico con compañeros o líderes de proyecto?"
        },
        {
            "category": "Visión & Motivación",
            "question": "¿Qué tipo de proyectos o retos te generan mayor motivación en este momento de tu carrera?"
        }
    ]
    return {
        "summary": summary,
        "seniority": seniority,
        "strengths": strengths,
        "areas_for_growth": areas,
        "interview_questions": questions,
        "hiring_recommendation": recom
    }


# -------------------------------------------------------------
# 3. AI CV COACH PARA CANDIDATOS (EVALUACIÓN Y CONSEJOS)
# -------------------------------------------------------------
def coach_cv(cv_text: str, target_job: dict[str, Any] | None = None) -> dict[str, Any]:
    """Genera diagnóstico, puntaje y consejos de optimización para el candidato."""
    job_info = ""
    if target_job:
        job_info = f"\nVacante objetivo: {target_job.get('title')}\nRequisitos: {target_job.get('required_skills')}\nDescripción: {target_job.get('description', '')[:400]}"

    prompt = f"""Eres un Career Coach y experto en selección con IA. Evalúa el siguiente CV y da retroalimentación para ayudar al candidato a conseguir más entrevistas.{job_info}

Texto del CV:
\"\"\"{cv_text[:6000]}\"\"\"

Devuelve exactamente un JSON con:
- "overall_score": (número entero de 0 a 100) puntaje de calidad del CV
- "score_breakdown": {{"clarity": int 0-100, "metrics_impact": int 0-100, "skills": int 0-100, "structure": int 0-100}}
- "strengths": (lista de strings) 3 aspectos positivos destacados del CV
- "improvement_tips": (lista de strings) 3-4 consejos claros y accionables (ej: añadir logros con números %, estructurar verbos de acción, etc.)
- "keywords_to_add": (lista de strings) 4-6 palabras clave relevantes sugeridas
- "optimized_summary_suggestion": (string) una propuesta de resumen profesional potente y persuasivo lista para copiar
"""
    result = call_llm_json(prompt, "Eres un asesor de carrera profesional de élite.")
    if result and "overall_score" in result and "improvement_tips" in result:
        return result

    # Fallback heurístico inteligente
    length = len(cv_text.split())
    has_metrics = bool(re.search(r"\d+([%kKmM]|\s*(años|usuarios|proyectos|ventas|dólares|usd|\$))", cv_text, re.I))
    has_email = "@" in cv_text
    has_links = "http" in cv_text or "github" in cv_text or "linkedin" in cv_text

    base_score = 65
    if length > 120:
        base_score += 10
    if has_metrics:
        base_score += 15
    if has_links:
        base_score += 5
    overall = min(max(base_score, 50), 96)

    strengths = [
        "Claridad general en la exposición de roles y trayectorias.",
        "Inclusión adecuada de información de contacto y competencias clave."
    ]
    if has_metrics:
        strengths.append("Uso de datos cuantificables para ilustrar contribuciones previas.")
    else:
        strengths.append("Estructura secuencial ordenada de la experiencia laboral.")

    tips = [
        "Cuantifica tus logros: agrega porcentajes (%), cifras o métricas de impacto (ej: 'reduje tiempos un 20%' o 'gestioné equipo de 5 personas').",
        "Inicia cada viñeta de experiencia con verbos de acción enérgicos ('Diseñé', 'Implementé', 'Lideré', 'Optimicé').",
        "Asegúrate de incluir enlaces directos a tu LinkedIn o portafolio profesional actualizado."
    ]
    if target_job:
        missing = [s for s in target_job.get("required_skills", []) if s.lower() not in cv_text.lower()]
        if missing:
            tips.append(f"Para la vacante '{target_job.get('title')}', resalta tu experiencia con: {', '.join(missing[:3])}.")

    suggested_summary = (
        "Profesional orientado a resultados con sólida trayectoria impulsando iniciativas estratégicas, "
        "optimización de procesos y trabajo colaborativo de alto impacto. Comprometido con la innovación y el aprendizaje continuo."
    )

    return {
        "overall_score": overall,
        "score_breakdown": {
            "clarity": 85,
            "metrics_impact": 70 if has_metrics else 55,
            "skills": 80,
            "structure": 82
        },
        "strengths": strengths,
        "improvement_tips": tips,
        "keywords_to_add": ["liderazgo", "optimización", "metodologías ágiles", "análisis de datos", "resolución de problemas"],
        "optimized_summary_suggestion": suggested_summary
    }


# -------------------------------------------------------------
# 4. MATCH CUALITATIVO ENTRE VACANTE Y CANDIDATO
# -------------------------------------------------------------
def explain_job_match(cand: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    """Evalúa cualitativamente la compatibilidad entre candidato y vacante con IA."""
    prompt = f"""Evalúa la afinidad laboral entre el siguiente candidato y la vacante:
Candidato:
Nombre: {cand.get('full_name')}
Años exp: {cand.get('years_experience')}
Habilidades: {cand.get('skills')}
Resumen: {cand.get('summary')}

Vacante:
Título: {job.get('title')}
Requerimientos: {job.get('required_skills')}
Años requeridos: {job.get('min_years')}
Descripción: {job.get('description', '')[:400]}

Devuelve exactamente un JSON con:
- "ai_fit_score": (número 0 a 100)
- "verdict": (string) "Excelente coincidencia" | "Buen candidato a evaluar" | "Alineación parcial"
- "reasoning": (string) explicación clara y argumentada de por qué encaja o qué le falta
- "recommendation": (string) sugerencia para el reclutador
"""
    result = call_llm_json(prompt, "Eres un evaluador senior de talento corporativo.")
    if result and "ai_fit_score" in result and "reasoning" in result:
        return result

    # Fallback
    req = set(s.lower() for s in job.get("required_skills", []))
    have = set(s.lower() for s in cand.get("skills", []))
    matched = req.intersection(have)
    ratio = len(matched) / len(req) if req else 0.8
    years_c = float(cand.get("years_experience", 0))
    years_j = float(job.get("min_years", 0))
    exp_ok = years_c >= years_j if years_j else True
    fit = round((ratio * 60) + (35 if exp_ok else 15) + 5)
    fit = min(max(fit, 35), 98)

    verdict = "Excelente coincidencia" if fit >= 80 else ("Buen candidato a evaluar" if fit >= 60 else "Alineación parcial")
    reasoning = (
        f"El candidato cuenta con {len(matched)} de las {len(req)} habilidades solicitadas ({', '.join(matched) or 'habilidades generales'}). "
        f"Aporta {years_c:g} años de experiencia frente al mínimo sugerido de {years_j:g} años."
    )
    return {
        "ai_fit_score": fit,
        "verdict": verdict,
        "reasoning": reasoning,
        "recommendation": "Coordinar entrevista inicial de sondeo" if fit >= 60 else "Conservar en base de datos para otros perfiles"
    }


# -------------------------------------------------------------
# 5. SELECCIÓN DE LOS MEJORES CANDIDATOS (TOP N SHORTLIST CON IA)
# -------------------------------------------------------------
def select_best_candidates(
    candidates_list: list[dict[str, Any]],
    job: dict[str, Any],
    target_count: int = 5
) -> dict[str, Any]:
    """Evalúa a todos los candidatos de un pool (ej. de 100 candidatos) y selecciona
    los mejores N candidatos según los requerimientos de la empresa con justificación ejecutiva.
    """
    if not candidates_list:
        return {
            "target_count": target_count,
            "total_evaluated": 0,
            "selected_candidates": [],
            "executive_summary": "No hay candidatos postulados para evaluar."
        }

    target = max(1, min(target_count, len(candidates_list)))

    # Preparar resumen condensado para el prompt
    condensed_pool = []
    for c in candidates_list:
        condensed_pool.append({
            "id": c.get("id"),
            "name": c.get("full_name") or "Sin nombre",
            "years_exp": c.get("years_experience", 0),
            "skills": c.get("skills", []),
            "summary": (c.get("summary") or "")[:150]
        })

    prompt = f"""Actúa como el Director Principal de Selección y Headhunter de la empresa.
Tenemos una vacante de '{job.get('title')}' y necesitamos seleccionar exactamente a los MEJORES {target} candidatos entre este grupo de {len(candidates_list)} postulantes.

Requisitos de la vacante:
- Habilidades solicitadas: {job.get('required_skills')}
- Experiencia mínima: {job.get('min_years')} años
- Descripción: {(job.get('description') or '')[:300]}

Candidatos a evaluar:
{json.dumps(condensed_pool[:30], ensure_ascii=False)}

Devuelve exactamente un JSON con:
- "executive_summary": (string) resumen general del grupo evaluado y criterio de selección aplicado
- "selected": lista de los {target} mejores candidatos, cada uno con:
    - "candidate_id": (int) id del candidato
    - "rank": (int 1 a {target})
    - "match_score": (int 0 a 100)
    - "selection_reason": (string) por qué fue seleccionado sobre los demás
    - "key_highlights": (lista de strings) fortalezas decisivas
"""
    result = call_llm_json(prompt, "Eres un Headhunter Senior y Director de Talento Humano.")
    if result and "selected" in result and isinstance(result["selected"], list) and len(result["selected"]) > 0:
        sel_ids = {s.get("candidate_id") for s in result["selected"]}
        # Enriquecer con datos del candidato
        detailed_selected = []
        c_map = {c["id"]: c for c in candidates_list}
        for item in result["selected"]:
            cid = item.get("candidate_id")
            orig = c_map.get(cid, {})
            detailed_selected.append({
                "candidate_id": cid,
                "rank": item.get("rank", len(detailed_selected) + 1),
                "full_name": orig.get("full_name") or item.get("name", "Candidato"),
                "email": orig.get("email", ""),
                "years_experience": orig.get("years_experience", 0),
                "skills": orig.get("skills", []),
                "match_score": item.get("match_score", 90),
                "selection_reason": item.get("selection_reason", "Excelente adecuación al perfil técnico y experiencia."),
                "key_highlights": item.get("key_highlights", ["Experiencia comprobada", "Alineación de habilidades"])
            })

        return {
            "target_count": target,
            "total_evaluated": len(candidates_list),
            "executive_summary": result.get("executive_summary", f"Se seleccionaron los {target} perfiles más competitivos para la vacante."),
            "selected_candidates": detailed_selected[:target]
        }

    # Fallback inteligente local: Scoring algorítmico multicriterio
    req_skills = set(s.lower() for s in job.get("required_skills", []))
    min_exp = float(job.get("min_years", 0))

    scored = []
    for c in candidates_list:
        have_skills = set(s.lower() for s in c.get("skills", []))
        matched = req_skills.intersection(have_skills)
        missing = req_skills.difference(have_skills)
        skill_ratio = len(matched) / len(req_skills) if req_skills else 0.7
        years = float(c.get("years_experience", 0))
        exp_score = min(years / max(min_exp, 1.0), 1.5) / 1.5 if min_exp > 0 else 1.0

        # Puntuación 0-100
        score = round((skill_ratio * 60) + (exp_score * 30) + (10 if len(c.get("summary", "")) > 40 else 0))
        score = min(max(score, 40), 99)

        reasons = []
        if matched:
            reasons.append(f"Cumple con {len(matched)} competencias clave ({', '.join(list(matched)[:3])})")
        if years >= min_exp:
            reasons.append(f"Aporta {years:g} años de trayectoria superando el mínimo requerido")
        else:
            reasons.append(f"Aporta {years:g} años con buen potencial de adaptación")

        highlights = [
            f"Especialización en {list(have_skills)[:2] if have_skills else 'el área técnica'}",
            f"{years:g} años de experiencia laboral acumulada"
        ]

        scored.append({
            "candidate_id": c.get("id"),
            "full_name": c.get("full_name") or "Sin nombre",
            "email": c.get("email", ""),
            "years_experience": years,
            "skills": c.get("skills", []),
            "match_score": score,
            "selection_reason": ". ".join(reasons) + ".",
            "key_highlights": highlights
        })

    # Ordenar por match_score descendente
    scored.sort(key=lambda x: x["match_score"], reverse=True)
    top_selected = scored[:target]
    for idx, item in enumerate(top_selected):
        item["rank"] = idx + 1

    summary = (
        f"Se evaluaron {len(candidates_list)} candidatos contra la vacante '{job.get('title')}'. "
        f"La IA identificó a los {len(top_selected)} postulantes más calificados basándose en el dominio de "
        f"{', '.join(list(req_skills)[:4]) or 'habilidades esenciales'} y años de experiencia en el sector."
    )

    return {
        "target_count": target,
        "total_evaluated": len(candidates_list),
        "executive_summary": summary,
        "selected_candidates": top_selected
    }


# -------------------------------------------------------------
# 6. EVALUACIÓN DE CV POR CV CON PORCENTAJE Y ADECUACIÓN PARA SELECCIÓN
# -------------------------------------------------------------
def evaluate_candidate_cv(
    candidate: dict[str, Any],
    job: dict[str, Any]
) -> dict[str, Any]:
    """Evalúa un CV individual frente a una vacante con IA:
    Calcula porcentaje de afinidad (0-100%), idoneidad (es adecuado o no),
    fortalezas, debilidades y acción recomendada.
    """
    cand_name = candidate.get("full_name") or "Candidato"
    cand_skills = candidate.get("skills") or []
    cand_years = float(candidate.get("years_experience", 0))
    cand_summary = candidate.get("summary") or ""
    cand_text = candidate.get("raw_text") or cand_summary

    job_title = job.get("title") or "Vacante"
    req_skills = [s.strip() for s in (job.get("required_skills") or []) if s.strip()]
    min_years = float(job.get("min_years", 0))
    job_desc = job.get("description") or ""

    # Intento con LLM si hay API Key
    prompt = f"""Actúa como evaluador experto de recursos humanos.
Evalúa a fondo el siguiente currículum (CV) para la vacante '{job_title}'.

VACANTE:
- Requisitos y habilidades indispensables: {req_skills}
- Experiencia mínima requerida: {min_years} años
- Descripción del puesto: {job_desc[:400]}

CANDIDATO:
- Nombre: {cand_name}
- Años de experiencia: {cand_years:g}
- Habilidades reportadas: {cand_skills}
- Resumen / Perfil: {cand_summary[:300]}
- Extracto del CV: {cand_text[:600]}

Devuelve exactamente un JSON con:
- "match_percentage": (int 0 a 100) porcentaje de afinidad con la vacante
- "is_suitable": (bool) True si es un candidato adecuado para ser seleccionado, False si no cumple el perfil
- "suitability_level": (string) "Altamente Recomendado", "Adecuado", "Potencial con reservas" o "No adecuado"
- "strengths": (lista de strings) principales fortalezas encontradas en el CV para esta posición
- "gaps": (lista de strings) requisitos o habilidades clave que no se evidencian o faltan
- "reasoning": (string) explicación detallada de por qué es o no es adecuado
- "recommended_action": (string) "Avanzar a siguiente fase / Entrevista" o "No seleccionado en este proceso"
"""
    llm_res = call_llm_json(prompt, "Eres un evaluador técnico y reclutador senior de talento.")
    if (
        llm_res
        and "match_percentage" in llm_res
        and "is_suitable" in llm_res
    ):
        score = int(llm_res.get("match_percentage", 50))
        score = max(0, min(100, score))
        return {
            "candidate_id": candidate.get("id"),
            "full_name": cand_name,
            "email": candidate.get("email", ""),
            "match_percentage": score,
            "is_suitable": bool(llm_res.get("is_suitable", score >= 65)),
            "suitability_level": llm_res.get("suitability_level", "Adecuado" if score >= 65 else "No adecuado"),
            "strengths": llm_res.get("strengths", ["Perfil técnico general alineado"]),
            "gaps": llm_res.get("gaps", []),
            "reasoning": llm_res.get("reasoning", "Evaluación completada con IA generativa."),
            "recommended_action": llm_res.get("recommended_action", "Avanzar a siguiente fase" if score >= 65 else "No seleccionado")
        }

    # Fallback inteligente determinístico: Motor heurístico profundo
    req_set = set(s.lower() for s in req_skills)
    cand_set = set(s.lower() for s in cand_skills)
    text_lower = (cand_text + " " + cand_summary).lower()

    # Si años de experiencia no fue extraído en el modelo, buscar en el texto
    if cand_years == 0 and text_lower:
        m_exp = re.search(r"(\d+(?:\.\d+)?)\s*(?:años|anos|years|\+?\s*yrs)", text_lower)
        if m_exp:
            try:
                cand_years = float(m_exp.group(1))
            except Exception:
                pass

    # Habilidades explícitas y en texto
    matched_skills = []
    missing_skills = []
    for r in req_set:
        if r in cand_set or r in text_lower or (len(r) > 2 and re.search(rf"\b{re.escape(r)}\b", text_lower)):
            matched_skills.append(r)
        else:
            missing_skills.append(r)

    skill_ratio = len(matched_skills) / len(req_set) if req_set else 0.75
    skill_pts = skill_ratio * 60

    # Experiencia
    if min_years > 0:
        exp_ratio = min(cand_years / min_years, 1.5) / 1.5 if cand_years > 0 else 0.2
        exp_pts = exp_ratio * 25
    else:
        exp_pts = 25

    # Relevancia textual y título
    relevance_pts = 0
    words = [w for w in job_title.lower().split() if len(w) > 3]
    for w in words:
        if w in text_lower:
            relevance_pts += 5
    relevance_pts = min(relevance_pts, 15)

    total_score = round(skill_pts + exp_pts + relevance_pts)
    total_score = max(15, min(98, total_score))

    is_suitable = total_score >= 65 and len(matched_skills) >= max(1, len(req_skills) // 2)

    if total_score >= 82:
        level = "Altamente Recomendado"
        action = "Avanzar a siguiente fase / Entrevista técnica"
    elif total_score >= 65:
        level = "Adecuado"
        action = "Avanzar a siguiente fase / Entrevista de sondeo"
    elif total_score >= 50:
        level = "Potencial con reservas"
        action = "Mantener en reserva para otras vacantes"
    else:
        level = "No adecuado"
        action = "No seleccionado en este proceso"

    strengths = []
    if matched_skills:
        strengths.append(f"Acredita competencias indispensables: {', '.join(matched_skills[:4])}")
    if cand_years >= min_years and min_years > 0:
        strengths.append(f"Cumple con {cand_years:g} años de experiencia (mínimo solicitado: {min_years:g} años)")
    elif cand_years > 0:
        strengths.append(f"Cuenta con {cand_years:g} años de trayectoria demostrable")
    if len(cand_summary) > 50:
        strengths.append("Presenta síntesis profesional estructurada")

    gaps = []
    if missing_skills:
        gaps.append(f"No se evidencian competencias: {', '.join(missing_skills[:3])}")
    if min_years > 0 and cand_years < min_years:
        gaps.append(f"Experiencia ({cand_years:g} años) inferior al requisito de {min_years:g} años")

    reasoning = (
        f"El candidato alcanza una afinidad del {total_score}% con la vacante '{job_title}'. "
        + (f"Demuestra dominio de {len(matched_skills)} de {len(req_skills)} habilidades prioritarias. " if req_skills else "")
        + (f"Se considera {level.lower()} para avanzar a la fase de entrevistas." if is_suitable else f"Se considera {level.lower()} debido a brechas en experiencia o habilidades críticas.")
    )

    return {
        "candidate_id": candidate.get("id"),
        "full_name": cand_name,
        "email": candidate.get("email", ""),
        "match_percentage": total_score,
        "is_suitable": is_suitable,
        "suitability_level": level,
        "strengths": strengths or ["Experiencia general en el rubro"],
        "gaps": gaps,
        "reasoning": reasoning,
        "recommended_action": action
    }


def evaluate_all_candidates_cv_by_cv(
    candidates_list: list[dict[str, Any]],
    job: dict[str, Any],
    target_count: int = 5
) -> dict[str, Any]:
    """Evalúa minuciosamente CV por CV a todos los postulantes de una vacante,
    clasificando cuáles son adecuados para selección con sus porcentajes.
    """
    if not candidates_list:
        return {
            "total_evaluated": 0,
            "target_count": target_count,
            "evaluations": [],
            "suitable_candidates": [],
            "recommended_shortlist": [],
            "non_selected_candidates": [],
            "executive_summary": "No hay candidatos postulados para esta vacante."
        }

    evaluations = []
    for cand in candidates_list:
        ev = evaluate_candidate_cv(cand, job)
        evaluations.append(ev)

    # Ordenar por porcentaje de afinidad de mayor a menor
    evaluations.sort(key=lambda x: x["match_percentage"], reverse=True)

    suitable_candidates = [e for e in evaluations if e["is_suitable"]]
    
    # Si ningún candidato superó el umbral estricto, tomar los de mayor porcentaje
    pool_for_shortlist = suitable_candidates if suitable_candidates else evaluations
    recommended_shortlist = pool_for_shortlist[:target_count]
    recommended_ids = {r["candidate_id"] for r in recommended_shortlist}

    non_selected_candidates = [e for e in evaluations if e["candidate_id"] not in recommended_ids]

    summary = (
        f"Revisión integral CV por CV completada para '{job.get('title')}'. "
        f"Se evaluaron {len(evaluations)} postulantes: {len(suitable_candidates)} fueron clasificados como adecuados "
        f"para la posición. Se destacan los mejores {len(recommended_shortlist)} perfiles recomendados "
        f"con porcentajes de afinidad de hasta {recommended_shortlist[0]['match_percentage']}%."
        if recommended_shortlist else "Evaluación completada."
    )

    return {
        "total_evaluated": len(evaluations),
        "target_count": target_count,
        "evaluations": evaluations,
        "suitable_candidates": suitable_candidates,
        "recommended_shortlist": recommended_shortlist,
        "non_selected_candidates": non_selected_candidates,
        "executive_summary": summary
    }


