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
    status: str = "nuevo"
    applied_job_id: int | None = None
    ai_analysis: dict | None = None
    notes: str = ""
    created_at: datetime


class CandidateUpdate(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    summary: str | None = None
    skills: list[str] | None = None
    status: str | None = None
    applied_job_id: int | None = None
    ai_analysis: dict | None = None
    notes: str | None = None


class JobIn(BaseModel):
    title: str
    description: str
    required_skills: list[str] = []
    min_years: float = 0
    target_candidates: int = 5


class JobOut(JobIn):
    model_config = {"from_attributes": True}
    id: int
    ai_selection: dict | None = None


class RankedCandidate(BaseModel):
    candidate_id: int
    full_name: str
    score: float
    matched_skills: list[str]
    missing_skills: list[str]
    explanation: str
    ai_fit_score: float | None = None
    ai_reasoning: str | None = None
    status: str = "nuevo"
    email: str = ""
    is_suitable: bool | None = None
    suitability_level: str | None = None


class JobGenerateIn(BaseModel):
    title: str
    notes: str = ""


class AICoachIn(BaseModel):
    cv_text: str = ""
    job_id: int | None = None


class AIConfigIn(BaseModel):
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    ai_provider: str | None = None


class PublicJobOut(BaseModel):
    id: int
    tenant_id: int
    title: str
    description: str
    required_skills: list[str] = []
    min_years: float = 0
    target_candidates: int = 5
    company: str
    brand_color: str
    created_at: datetime


class PublicApplyOut(BaseModel):
    id: int
    full_name: str
    email: str
    message: str
    coach_feedback: dict | None = None
