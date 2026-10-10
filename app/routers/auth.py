from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import audit, current_user, require_roles
from ..models import Tenant, User
from ..schemas import BrandingIn, LoginIn, RegisterIn, TokenOut, UserCreate
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    """Crea una empresa (tenant) y su primer usuario administrador."""
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(409, "Ese correo ya está registrado")
    if db.scalar(select(Tenant).where(Tenant.name == data.company)):
        raise HTTPException(409, "Esa empresa ya existe")
    tenant = Tenant(name=data.company)
    db.add(tenant)
    db.flush()
    user = User(tenant_id=tenant.id, email=data.email,
                password_hash=hash_password(data.password), role="admin")
    db.add(user)
    db.commit()
    return TokenOut(access_token=create_token(user.id, tenant.id, user.role))


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email))
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Credenciales incorrectas")
    return TokenOut(access_token=create_token(user.id, user.tenant_id, user.role))


@router.post("/users", status_code=201)
def create_user(data: UserCreate, db: Session = Depends(get_db),
                admin: User = Depends(require_roles("admin"))):
    if data.role not in ("admin", "recruiter", "viewer"):
        raise HTTPException(422, "Rol inválido")
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(409, "Ese correo ya está registrado")
    u = User(tenant_id=admin.tenant_id, email=data.email,
             password_hash=hash_password(data.password), role=data.role)
    db.add(u)
    db.commit()
    audit(db, admin, "create", "user", u.id)
    return {"id": u.id, "email": u.email, "role": u.role}


@router.put("/branding")
def branding(data: BrandingIn, db: Session = Depends(get_db),
             admin: User = Depends(require_roles("admin"))):
    admin.tenant.brand_color = data.brand_color
    admin.tenant.default_language = data.default_language
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "role": user.role, "company": user.tenant.name,
            "brand_color": user.tenant.brand_color, "default_language": user.tenant.default_language}
