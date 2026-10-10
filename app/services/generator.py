"""Genera el CV estandarizado en PDF con la marca del tenant y en el idioma pedido."""
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer
from xml.sax.saxutils import escape

LABELS = {
    "es": {"summary": "Perfil", "skills": "Habilidades", "experience": "Experiencia",
           "education": "Educación", "languages": "Idiomas", "years": "años de experiencia"},
    "en": {"summary": "Profile", "skills": "Skills", "experience": "Experience",
           "education": "Education", "languages": "Languages", "years": "years of experience"},
}


def _line(item) -> str:
    if isinstance(item, dict):
        if "detail" in item:
            return item["detail"]
        parts = [item.get(k, "") for k in ("title", "degree", "company", "institution", "start", "end", "year")]
        main = " · ".join(str(p) for p in parts if p)
        desc = item.get("description", "")
        return f"{main}. {desc}".strip(". ") if desc else main
    return str(item)


def build_pdf(candidate, brand_color: str = "#1F4E79", company: str = "", lang: str = "es",
              anonymize: bool = False) -> bytes:
    t = LABELS.get(lang, LABELS["es"])
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=1.8 * cm)
    base = getSampleStyleSheet()
    accent = colors.HexColor(brand_color)
    h1 = ParagraphStyle("h1", parent=base["Title"], textColor=accent, alignment=0, fontSize=22)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], textColor=accent, fontSize=13, spaceBefore=12)
    body = ParagraphStyle("b", parent=base["BodyText"], fontSize=10, leading=14)

    name = "Candidato confidencial" if anonymize and lang == "es" else (
        "Confidential candidate" if anonymize else (candidate.full_name or "—"))
    contact = "" if anonymize else " | ".join(x for x in (candidate.email, candidate.phone, candidate.location) if x)

    s = [Paragraph(escape(name), h1)]
    if contact:
        s.append(Paragraph(escape(contact), body))
    s.append(Paragraph(f"{candidate.years_experience:g} {t['years']}", body))
    s.append(HRFlowable(width="100%", color=accent, thickness=1.2, spaceBefore=6))

    def section(title, items):
        if not items:
            return
        s.append(Paragraph(title, h2))
        for it in items:
            s.append(Paragraph("• " + escape(_line(it)), body))

    if candidate.summary:
        s.append(Paragraph(t["summary"], h2))
        s.append(Paragraph(escape(candidate.summary), body))
    if candidate.skills:
        s.append(Paragraph(t["skills"], h2))
        s.append(Paragraph(escape(", ".join(candidate.skills)), body))
    section(t["experience"], candidate.experience)
    section(t["education"], candidate.education)
    if candidate.languages:
        s.append(Paragraph(t["languages"], h2))
        s.append(Paragraph(escape(", ".join(candidate.languages)), body))
    if company:
        s.append(Spacer(1, 18))
        s.append(Paragraph(f"<font size=8 color='grey'>{escape(company)}</font>", body))
    doc.build(s)
    return buf.getvalue()
