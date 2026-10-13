from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import AuditLog, CandidateUser, University, User
from .security import decode_token

bearer = HTTPBearer()


def current_user(
    cred: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    try:
        data = decode_token(cred.credentials)
    except Exception:
        raise HTTPException(401, "Token inválido o expirado")
    user = db.get(User, int(data["sub"]))
    if not user:
        raise HTTPException(401, "Usuario no encontrado")
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "No tienes permisos para esta acción")
        return user
    return checker


def audit(db: Session, user: User, action: str, entity: str, entity_id: int = 0):
    db.add(AuditLog(tenant_id=user.tenant_id, user_id=user.id, action=action,
                    entity=entity, entity_id=entity_id))
    db.commit()


def current_candidate_user(
    cred: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)
) -> CandidateUser:
    try:
        data = decode_token(cred.credentials)
    except Exception:
        raise HTTPException(401, "Token de candidato inválido o expirado")
    cand_user = db.get(CandidateUser, int(data["sub"]))
    if not cand_user or data.get("role") != "candidate":
        raise HTTPException(401, "Cuenta de candidato no válida o sesión expirada")
    return cand_user


def current_university(
    cred: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)
) -> University:
    try:
        data = decode_token(cred.credentials)
    except Exception:
        raise HTTPException(401, "Token de universidad inválido o expirado")
    uni = db.get(University, int(data["sub"]))
    if not uni or data.get("role") != "university":
        raise HTTPException(401, "Cuenta de universidad no válida o sesión expirada")
    return uni
