"""Convierte texto de CV en un perfil estructurado.

Estrategia: si hay una API Key configurada (Gemini, OpenAI o Anthropic) se usa un LLM;
si no, o si falla, se usa un parser heurístico que funciona sin internet.
"""
import json
import re

from ..config import settings

SKILLS_DB = [
    "python", "java", "javascript", "typescript", "sql", "postgresql", "mysql", "mongodb",
    "react", "node", "fastapi", "django", "flask", "docker", "kubernetes", "aws", "azure",
    "gcp", "git", "linux", "excel", "power bi", "tableau", "sap", "salesforce", "scrum",
    "agile", "liderazgo", "gestión de equipos", "servicio al cliente", "ventas", "marketing",
    "contabilidad", "logística", "inventarios", "comunicación", "negociación", "html", "css",
    "c#", "c++", "php", "machine learning", "data analysis", "análisis de datos",
]
LANGS = {"español": "es", "spanish": "es", "inglés": "en", "ingles": "en", "english": "en",
         "portugués": "pt", "portuguese": "pt", "francés": "fr", "french": "fr",
         "alemán": "de", "german": "de"}

SECTION_HEADERS = {
    "experience": r"(experiencia( laboral| profesional)?|work experience|experience|employment)",
    "education": r"(educaci[oó]n|formaci[oó]n( acad[eé]mica)?|education|estudios)",
    "skills": r"(habilidades|competencias|skills|tecnolog[ií]as)",
    "summary": r"(perfil( profesional)?|resumen|summary|about me|objetivo)",
    "languages": r"(idiomas|languages)",
}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")
RANGE_RE = re.compile(r"((?:19|20)\d{2})\s*[-–—a]\s*((?:19|20)\d{2}|presente|actualidad|present|actual)",
                      re.I)


def _split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        clean = line.strip().strip(":").strip()
        if not clean:
            continue
        matched = None
        if len(clean) < 40:
            for key, pat in SECTION_HEADERS.items():
                if re.fullmatch(pat, clean, re.I):
                    matched = key
                    break
        if matched:
            current = matched
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(clean)
    return sections


def _years_from_ranges(text: str) -> float:
    from datetime import date
    total = 0.0
    for start, end in RANGE_RE.findall(text):
        e = date.today().year if not end.isdigit() else int(end)
        if e >= int(start):
            total += max(e - int(start), 0.5)
    return round(total, 1)


def heuristic_parse(text: str) -> dict:
    sections = _split_sections(text)
    header = sections.get("header", [])
    email = (EMAIL_RE.search(text) or [""])[0] if EMAIL_RE.search(text) else ""
    phone_m = PHONE_RE.search(text)
    name = next((l for l in header if "@" not in l and not re.search(r"\d{5,}", l)), "")
    lower = text.lower()
    skills = sorted({s for s in SKILLS_DB if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", lower)})
    langs = sorted({code for word, code in LANGS.items() if word in lower})
    exp_lines = sections.get("experience", [])
    experience = [{"detail": l} for l in exp_lines[:15]]
    education = [{"detail": l} for l in sections.get("education", [])[:10]]
    summary = " ".join(sections.get("summary", []))[:600]
    return {
        "full_name": name[:200], "email": email, "phone": phone_m.group(1).strip() if phone_m else "",
        "location": "", "summary": summary, "skills": skills, "languages": langs,
        "experience": experience, "education": education,
        "years_experience": _years_from_ranges("\n".join(exp_lines) or text),
    }


LLM_PROMPT = """Extrae del siguiente CV un JSON con exactamente estas claves:
full_name, email, phone, location, summary, skills (lista de strings),
languages (códigos ISO), experience (lista de {company, title, start, end, description}),
education (lista de {institution, degree, year}), years_experience (número).
Responde SOLO con JSON válido, sin texto adicional.

CV:
"""


def parse_cv(text: str) -> dict:
    from .ai import call_llm_json, get_active_provider
    prov, _, _ = get_active_provider()
    if prov != "local":
        try:
            data = call_llm_json(LLM_PROMPT + text[:15000], "Eres un extractor de datos de CV de alta precisión.")
            if isinstance(data, dict):
                base = heuristic_parse(text)
                for k, v in base.items():
                    data.setdefault(k, v)
                return data
        except Exception:
            pass
    return heuristic_parse(text)
