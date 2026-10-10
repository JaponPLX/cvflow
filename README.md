# CVFlow — SaaS de automatización de CVs

Base funcional (MVP) para empresas: sube CVs, conviértelos en perfiles estructurados,
genera CVs estandarizados con la marca del cliente y rankea candidatos contra vacantes.

## Ejecutar
```bash
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
Interfaz web: http://localhost:8000  ·  API interactiva: http://localhost:8000/docs

Pruebas: `pytest -q`  ·  Con PostgreSQL: `docker compose up --build`

## Flujo rápido
1. `POST /auth/register` → crea empresa + admin, devuelve token.
2. `POST /candidates/upload?consent=true` (PDF/DOCX/TXT) → perfil estructurado.
3. `POST /jobs` → crea una vacante con habilidades requeridas.
4. `GET /jobs/{id}/ranking` → candidatos ordenados con explicación.
5. `GET /candidates/{id}/cv.pdf?lang=en&anonymize=true` → CV estandarizado.

## Qué incluye
- **Interfaz web** (`app/static/index.html`, sin dependencias): resumen con habilidades más frecuentes, subida de CVs arrastrando archivos, búsqueda y filtros en vivo, panel lateral con edición y vista previa del PDF, ranking visual por vacante, y color de marca que se aplica en tiempo real
- Multi-tenant (aislamiento por empresa) y roles: admin / recruiter / viewer
- JWT, contraseñas con PBKDF2, auditoría de acciones, borrado de candidato (derecho al olvido)
- Parser heurístico sin internet + parser con IA si defines `ANTHROPIC_API_KEY`
- Ranking explicable (habilidades + similitud TF-IDF + años de experiencia)
- PDF con color de marca, ES/EN y modo anónimo (reducir sesgos)

## Estructura
```
app/
  main.py  config.py  database.py  models.py  schemas.py  security.py  deps.py
  routers/   auth.py  candidates.py  jobs.py
  services/  extractor.py  parser.py  ranking.py  generator.py
tests/test_api.py
```

## Siguiente en la hoja de ruta
| Prioridad | Tarea |
|---|---|
| Alta | Alembic (migraciones), OCR para PDFs escaneados (pytesseract), cola Celery/Redis para procesar en lote |
| Alta | SSO SAML/OIDC, rate limiting, cifrado de archivos, política de retención de datos |
| Media | Búsqueda semántica con embeddings + pgvector, traducción automática de CVs |
| Media | Integraciones ATS/HRIS (Workday, Greenhouse), webhooks, API keys por cliente |
| Media | Portal del candidato; migrar la interfaz a Next.js si el equipo crece |
| Baja | Analítica de contratación, talento interno, auditoría de sesgo del ranking, facturación (Stripe) |

## Aviso legal
Un CV es dato personal. Antes de producción: consentimiento explícito, GDPR/LGPD/Ley 1581,
y decisión humana final sobre cada candidato (el ranking solo recomienda).
