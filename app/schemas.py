from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class RegisterIn(BaseModel):
    company: str = Field(min_length=2)
    email: EmailStr
    password: str = Field(min_length=8)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    role: str = "recruiter"


class BrandingIn(BaseModel):
    brand_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    default_language: str = "es"


class CandidateOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    full_name: str
    email: str
    phone: str
    location: str
    summary: str
    skills: list
    languages: list
    experience: list
    education: list
    years_experience: float
    created_at: datetime


class CandidateUpdate(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    summary: str | None = None
    skills: list[str] | None = None


class JobIn(BaseModel):
    title: str
    description: str
    required_skills: list[str] = []
    min_years: float = 0


class JobOut(JobIn):
    model_config = {"from_attributes": True}
    id: int


class RankedCandidate(BaseModel):
    candidate_id: int
    full_name: str
    score: float
    matched_skills: list[str]
    missing_skills: list[str]
    explanation: str
