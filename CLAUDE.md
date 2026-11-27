# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

ChileAid: a humanitarian-aid platform connecting donors with verified receiving organizations during Chilean emergencies. Monorepo with three parts:

- `chileaid-backend/` — FastAPI + SQLAlchemy 2.0 (sync, psycopg2) + Alembic, PostgreSQL 15. JWT auth, S3 for org documents, Nominatim geocoding, slowapi rate limiting.
- `chileaid-frontend/` — Nuxt 4 (`srcDir` = `app/`) + Vue 3 `<script setup lang="ts">` + TailwindCSS 3 + Leaflet.
- `tests/` — smoke (httpx) and E2E (pytest-bdd Gherkin in Spanish + Playwright) suites that run against a deployed stack.

Domain docs (Spanish) live in `documentación/`: `CU.md` (20 use cases), `TC.md` (test cases). Requirement codes (RF-xx), use cases (CU-xx) and test cases (TC-CUxx-nn) are referenced throughout code comments and test names — keep that traceability when adding features/tests. Code, comments, and domain vocabulary are in Spanish.

`chileaid-backend/CLAUDE.md` and `chileaid-frontend/CLAUDE.md` exist locally (gitignored, long, partly outdated — e.g. they still describe `init_db()`/no Alembic). Use them for endpoint/DTO detail and design rules, but trust the code when they disagree.

## Commands

Full stack (from repo root; `cp .env.example .env` first). `docker-compose.yml` is the **VPS** compose (no published ports, joins the external `proxy` network of the `vps-proxy` repo); `docker-compose.override.yml` is auto-applied locally and publishes 8000/3000 without `proxy`:

```bash
docker compose up -d --build        # local: db → seed (alembic upgrade + seed) → backend → frontend
docker compose down -v && docker compose up -d --build   # local only: reset DB to fresh seed
deploy/deploy.sh                    # VPS: build + up --wait (adds the "demo" profile if DEMO_MODE=true)
```

Deployment to `chileaid.testarossa.cl` (Caddy routes `/` → web, `/api/*` → API with the prefix stripped, hence `ROOT_PATH=/api`) is documented step by step in `deploy/README.md`. Keep the explicit `postgresql+psycopg2://` driver in `DATABASE_URL`: dependencies are unpinned and SQLAlchemy ≥2.1 defaults `postgresql://` to psycopg v3, which isn't installed.

Backend (`cd chileaid-backend`):

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest                                           # integration suite, SQLite in-memory, no env needed
pytest tests/test_donation.py::test_oversell_returns_422_with_needid   # single test
alembic revision --autogenerate -m "msg"        # new migration (schema is migration-driven, not create_all)
alembic upgrade head
uvicorn app.main:app --reload                   # needs DATABASE_URL and SECRET_KEY (>=32 chars) in env/.env
python seed.py                                   # idempotent dev seed
```

Frontend (`cd chileaid-frontend`):

```bash
npm install
npm run dev        # http://localhost:3000, API at NUXT_PUBLIC_API_BASE (default http://localhost:8000)
npm run build
npx eslint .       # @nuxt/eslint config; no npm lint script
```

Smoke / E2E (`cd tests`, against running compose stack with seed):

```bash
pip install -r requirements.txt && playwright install chromium
pytest smoke
pytest smoke -m "smoke and not mutating"   # read-only subset (what CI runs against deployed envs)
pytest e2e                                 # add --headed to watch
```

Env overrides: `API_BASE_URL`, `FRONT_BASE_URL`, `SMOKE_{DONOR,ORG,ADMIN}_{EMAIL,PASSWORD}` (defaults are seed accounts in `tests/helpers.py`). Login is rate-limited to 5/min per IP — repeated smoke/E2E runs can hit 429; wait a minute.

## Demo mode (portfolio version)

`DEMO_MODE=true` (one `.env` var, fed to the backend as `DEMO_MODE` and to Nuxt as `NUXT_PUBLIC_DEMO_MODE`) turns the app into the recruiter demo; `false` is the full app. The same code serves both (`main` = demo deployment, `develop` = full version), so new features must keep working with the flag off.

- `POST /auth/demo/{role}` issues the normal JWT for a fixed seed account (`DEMO_*_EMAIL` settings); 404 when the flag is off. `/login` renders `DemoRolePicker` instead of `LoginForm`; `DemoBanner` in the role layouts offers "Cambiar rol".
- Disabled in demo via `dependencies/demo.py::forbid_in_demo` (403): registration and document upload. Document listings return `DEMO_DOCUMENT_URL` (a static PDF in `chileaid-frontend/public/demo/`) instead of S3 presigned URLs. `middleware/demo.global.ts` redirects `/register/*` to `/login`.
- `reset_demo.py` wipes all tables and re-runs `seed(db)` in one transaction; it refuses to run unless `DEMO_MODE=true`. The `demo-reset` compose service (profile `demo`) runs it every `DEMO_RESET_INTERVAL_SECONDS`.

## Backend architecture

Layers: `routers/` (HTTP, auth deps, call one service function) → `services/` (all business logic, owns commit/rollback) → `models/` (ORM; all enums in `models/enums.py`). `schemas/` are Pydantic request/response models.

- **API contract mirrors frontend DTOs.** JSON keys are Spanish camelCase (`fechaInicio`, `totalCentros`, `emergenciaId`) via Pydantic `alias` + `populate_by_name=True`; Python attributes stay snake_case. String enum values must match the TypeScript unions exactly. Dates are ISO `YYYY-MM-DD`. Before changing a response shape, check the consuming service/type in `chileaid-frontend/app/services/`.
- **Auth:** `dependencies/auth.py` — `get_current_user` (JWT `sub` = user UUID, 401), `require_role(*roles)` (403), `get_current_organization_id` (reads `organization_id` claim from the JWT). Roles: DONOR, ORG, ADMIN.
- **Concurrency / no-oversell (core invariant):** donations, cancellations, receptions and distribution lots lock `needs` rows with `SELECT ... FOR UPDATE` (`with_for_update()`) before recalculating; `Need` also has a `version_id` optimistic lock and a `ck_need_no_sobrestock` check constraint as a backstop (SQLite in tests ignores `FOR UPDATE`, so the optimistic lock is what fires there). Follow the same pattern for any code that mutates need quantities.
- **Derived, not stored:** center/emergency `cobertura` (always "cobertura", never "saturación") and center status are computed from needs; inventory stock = Σ `need.cantidad_recibida` − Σ `distribution_lots.cantidad`. A need auto-completes when committed reaches the goal.
- **Donations** are header (`donations`, tracking code `CA-…`) + `donation_items` (one per need, all in one center). Cancellation is soft (`activo=False` with `motivo_cancelacion`); closing a need cascades cancellation of its pending items.
- Catalog `insumos` use soft-delete (`activo`). `activity_log` is an immutable feed written on org register/approve/reject.

### Backend tests

`chileaid-backend/tests/conftest.py` sets env vars *before* importing `app`, uses a StaticPool in-memory SQLite engine injected via `app.dependency_overrides[get_db]`, recreates tables per test, and has an autouse fixture that stubs `httpx.get` so geocoding never hits Nominatim (mock `geocoding_service.geocode` in a test to return coordinates). Tests are named after the TC/behavior they cover; `tests/README.md` maps TC → test.

## Frontend architecture — strict MVVM

| Layer | Folder | Rule |
|---|---|---|
| Model | `app/services/` | Data access via `utils/apiFetch.ts`; each function ≈ one endpoint, returns typed DTOs |
| View-model | `app/composables/useXxxViewModel.ts` | Reactive state + intent methods (incl. `navigateTo`). **Only** layer that calls services |
| View | `app/components/<area>/` | Props in, events out. Never import services or data composables (may import `ui/` atoms) |
| Page | `app/pages/` | Wire composable ↔ components; no logic |

When adding data, go service → composable → component → page.

- `apiFetch` picks `runtimeConfig.apiBaseServer` during SSR (Docker: `http://backend:8000`) and `public.apiBase` in the browser, attaches the Bearer token, and logs out on a 401 when a session exists.
- Session: `useAuth()` (`useState` + `chileaid_token`/`chileaid_role` cookies, 7 days, matches backend token expiry); role decoded from JWT in `authService`. `plugins/session-rehydrate.ts` restores it; `middleware/auth-{donor,org,admin}.ts` guard the role areas, each with its own layout.
- Leaflet is client-only (`plugins/leaflet.client.ts`).
- Design: Barlow Condensed / Oswald (not Inter/Space Grotesk); `navy` scale has only `DEFAULT/900/800/600/500` (no `navy-700`); red `alert` is reserved for errors/critical states. Glass utilities and the internal-screen style conventions are documented in `app/assets/css/main.css`.

## E2E conventions

Scenarios in `tests/e2e/features/*.feature` (`# language: es`). The actor under test uses the browser; supporting actors (admin approving, org confirming) act through the API. Selectors rely on real UI texts/placeholders — changing form copy in `LoginForm.vue`, `DonorRegisterForm.vue`, `TrackingView.vue` may break steps. After SSR hydration, wait for `networkidle` before filling forms.
