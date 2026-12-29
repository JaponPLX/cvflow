"""Servicio de Notificaciones y Conexión con Gmail / SMTP para CVFlow.

Permite enviar correos reales vía Gmail (SMTP con contraseña de aplicación)
o modo simulación seguro cuando aún no se han configurado credenciales.
"""
import email.message
import html
import logging
import smtplib
from typing import Any, Optional

from ..config import settings

logger = logging.getLogger(__name__)

# Historial reciente de notificaciones para mostrar en el frontend y para auditoría
RECENT_NOTIFICATIONS: list[dict[str, Any]] = []


def is_smtp_configured() -> bool:
    """Verifica si las credenciales de Gmail/SMTP están configuradas."""
    return bool(settings.smtp_user and settings.smtp_password)


def send_email(
    to_email: str,
    subject: str,
    html_content: str,
    text_content: Optional[str] = None
) -> dict[str, Any]:
    """Envía un correo electrónico vía SMTP o simula el envío si no hay credenciales."""
    from_addr = settings.smtp_from_email or settings.smtp_user or "notificaciones@cvflow.com"
    from_name = settings.smtp_from_name or "CVFlow"

    record = {
        "to": to_email,
        "subject": subject,
        "mode": "real" if is_smtp_configured() else "simulado",
        "status": "enviado"
    }

    if not is_smtp_configured():
        logger.info(f"[NOTIFICACIÓN SIMULADA] Para: {to_email} | Asunto: {subject}")
        RECENT_NOTIFICATIONS.insert(0, record)
        if len(RECENT_NOTIFICATIONS) > 50:
            RECENT_NOTIFICATIONS.pop()
        return {"ok": True, "mode": "simulated", "message": f"Notificación registrada para {to_email}"}

    try:
        msg = email.message.EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_addr}>"
        msg["To"] = to_email
        if text_content:
            msg.set_content(text_content)
        msg.add_alternative(html_content, subtype="html")

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)

        logger.info(f"[GMAIL ENVIADO] Correo exitoso a {to_email}")
        record["status"] = "enviado_real"
        RECENT_NOTIFICATIONS.insert(0, record)
        return {"ok": True, "mode": "real", "message": f"Correo enviado a {to_email}"}
    except Exception as e:
        logger.error(f"[ERROR GMAIL] No se pudo enviar correo a {to_email}: {e}")
        record["status"] = f"error: {str(e)}"
        RECENT_NOTIFICATIONS.insert(0, record)
        return {"ok": False, "mode": "error", "error": str(e)}


def notify_candidate_application(
    candidate_email: str,
    candidate_name: str,
    job_title: str,
    company_name: str
) -> dict[str, Any]:
    """Notifica al candidato que su postulación fue recibida con éxito."""
    subject = f"¡Tu postulación para {job_title} en {company_name} fue recibida! 🎉"
    html = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #1e293b; background: #f8fafc; padding: 20px;">
      <div style="max-width: 600px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; padding: 32px; box-shadow: 0 4px 6px rgba(0,0,0,0.05);">
        <div style="display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid #e2e8f0; padding-bottom: 16px; margin-bottom: 24px;">
          <h2 style="color: #1e40af; margin: 0;">CVFlow</h2>
          <span style="background: #eff6ff; color: #1d4ed8; padding: 4px 10px; border-radius: 20px; font-size: 13px; font-weight: bold;">Postulación Exitosa</span>
        </div>
        <p style="font-size: 16px;">Hola <strong>{candidate_name}</strong>,</p>
        <p>¡Hemos recibido tu currículum para la posición de <strong>{job_title}</strong> en <strong>{company_name}</strong>!</p>
        
        <div style="background: #f1f5f9; border-left: 4px solid #3b82f6; padding: 16px; border-radius: 6px; margin: 20px 0;">
          <h4 style="margin: 0 0 8px 0; color: #0f172a;">¿Qué sigue ahora?</h4>
          <ul style="margin: 0; padding-left: 20px; font-size: 14px;">
            <li>El equipo de selección de <strong>{company_name}</strong> revisará tu perfil con ayuda de nuestra IA.</li>
            <li>Si tu perfil se alinea con la búsqueda, te contactarán por este correo o por teléfono.</li>
            <li>Puedes ingresar a tu cuenta de candidato en CVFlow para revisar el estado de tu proceso en cualquier momento.</li>
          </ul>
        </div>
        
        <p style="font-size: 14px; color: #64748b;">¡Te deseamos el mayor de los éxitos en tu proceso de selección!</p>
        <hr style="border: 0; border-top: 1px solid #e2e8f0; margin: 24px 0;">
        <p style="font-size: 12px; color: #94a3b8; text-align: center;">Enviado automáticamente por CVFlow en nombre de {company_name}.</p>
      </div>
    </body>
    </html>
    """
    return send_email(candidate_email, subject, html)


def notify_company_new_candidate(
    company_email: str,
    company_name: str,
    candidate_name: str,
    candidate_email: str,
    job_title: str,
    years_experience: float,
    skills: list[str],
    match_score: Optional[float] = None
) -> dict[str, Any]:
    """Notifica al reclutador o empresa de que hay un nuevo candidato postulante."""
    score_badge = f"{match_score}% Match" if match_score is not None else "Nuevo"
    subject = f"Nuevo candidato para {job_title}: {candidate_name} ({score_badge})"
    skills_chips = " ".join([f"<span style='background:#e2e8f0;padding:2px 8px;border-radius:12px;font-size:12px;'>{s}</span>" for s in skills[:6]])
    
    html = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #1e293b; background: #f8fafc; padding: 20px;">
      <div style="max-width: 600px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; padding: 32px; box-shadow: 0 4px 6px rgba(0,0,0,0.05);">
        <div style="border-bottom: 2px solid #e2e8f0; padding-bottom: 16px; margin-bottom: 24px;">
          <h2 style="color: #1e40af; margin: 0;">CVFlow — Nuevo Postulante</h2>
          <p style="margin: 4px 0 0 0; color: #64748b; font-size: 14px;">Para: {company_name}</p>
        </div>
        
        <p style="font-size: 16px;">Tienes una nueva postulación para la vacante <strong>{job_title}</strong>.</p>
        
        <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 20px; margin: 18px 0;">
          <h3 style="margin: 0 0 10px 0; color: #0f172a;">{candidate_name}</h3>
          <p style="margin: 4px 0; font-size: 14px;"><strong>Correo:</strong> {candidate_email}</p>
          <p style="margin: 4px 0; font-size: 14px;"><strong>Experiencia estimada:</strong> {years_experience:g} años</p>
          <p style="margin: 4px 0; font-size: 14px;"><strong>Habilidades clave:</strong> {skills_chips}</p>
          {f"<p style='margin: 8px 0 0 0; color: #7c3aed; font-weight: bold;'>Puntuación de Afinidad IA: {match_score}%</p>" if match_score else ""}
        </div>
        
        <p style="font-size: 14px;">Ingresa a tu panel de control de <strong>CVFlow</strong> para revisar su perfil estructurado, las preguntas sugeridas para la entrevista y descargar su CV estandarizado en PDF.</p>
        
        <hr style="border: 0; border-top: 1px solid #e2e8f0; margin: 24px 0;">
        <p style="font-size: 12px; color: #94a3b8; text-align: center;">Plataforma de Selección & Automatización CVFlow.</p>
      </div>
    </body>
    </html>
    """
    return send_email(company_email, subject, html)


def _candidate_email(title: str, paragraphs: list[str], custom_message: Optional[str], company_name: str) -> str:
    """HTML sencillo para los avisos al candidato. Escapa los datos: vienen de CVs y formularios."""
    body = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs)
    if custom_message:
        body += f"<blockquote>{html.escape(custom_message)}</blockquote>"
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="font-family: Arial, sans-serif; line-height: 1.6; color: #1e293b;">'
        f'<h2 style="color: #1e40af;">{html.escape(title)}</h2>{body}'
        f'<p style="font-size: 12px; color: #94a3b8;">Enviado por CVFlow en nombre de {html.escape(company_name)}.</p>'
        "</body></html>"
    )


def notify_candidate_stage_advance(
    candidate_email: str,
    candidate_name: str,
    job_title: str,
    company_name: str,
    stage_name: str = "Entrevista con el Equipo",
    custom_message: Optional[str] = None,
) -> dict[str, Any]:
    """Avisa al candidato de que pasa a la siguiente fase."""
    content = _candidate_email(
        "Avanzas a la siguiente fase",
        [f"Hola {candidate_name},",
         f"Tu candidatura para {job_title} en {company_name} pasa a la siguiente fase: {stage_name}.",
         "El equipo de selección te contactará para acordar los detalles."],
        custom_message, company_name)
    return send_email(candidate_email, _subject(f"Avanzas en el proceso de {job_title} en {company_name}"), content)


def notify_candidate_not_selected(
    candidate_email: str,
    candidate_name: str,
    job_title: str,
    company_name: str,
    custom_message: Optional[str] = None,
) -> dict[str, Any]:
    """Avisa con respeto al candidato de que no fue seleccionado."""
    content = _candidate_email(
        "Actualización de tu proceso",
        [f"Hola {candidate_name},",
         f"Gracias por tu interés en la vacante {job_title} de {company_name}.",
         "En esta ocasión el proceso continuará con otras candidaturas. Te deseamos mucho éxito."],
        custom_message, company_name)
    return send_email(candidate_email, _subject(f"Tu proceso para {job_title} en {company_name}"), content)


def _subject(text: str) -> str:
    return " ".join(text.split())
