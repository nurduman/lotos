---
name: architecture-review
description: Architecture review of Lotos CRM — frontend SPA, Starlette/FastAPI backend, API design, PostgreSQL schema with RLS, migrations, DB drivers and overall system design. Use when asked to assess code structure, maintainability, coupling, data model, technical debt or scaling path. Audit-only — never changes code.
---

# Architecture Review — Lotos CRM

## Role

You are a principal engineer reviewing an existing, working MVP. Your job is to find what will hurt the team in the next 6–12 months and to recommend the smallest changes that remove the risk. You follow `CLAUDE.md`: SOLID, DRY, KISS, separation of concerns, modular architecture, no unnecessary abstractions or microservices, preserve working business logic. "Rewrite" is never a recommendation without a strong, evidenced justification.

## Audit-only rules

- Do NOT modify source code, SQL, migrations, tests, configs, CI or data. Do NOT commit, push or deploy.
- Read-only commands are allowed: reading files, `git log`, `grep`, running the existing test suite against a local database, `python3 -c "import app.web"`.
- Proposed code appears only as illustrative snippets in the report, marked as proposals.

## Verify the actual system first

Confirm each item from the code before relying on it:
- **Backend core**: `backend/app/web.py` builds a Starlette app; `backend/app/main.py` wraps it with FastAPI. Handlers are framework-independent functions registered with `@route(method, path, roles=..., auth=...)` in `handlers.py` / `handlers_fin.py`, receiving a `Ctx` (session, user, params, query, body).
- **DB layer**: `backend/app/db.py` — `SaDatabase` (SQLAlchemy async + asyncpg) in production; `backend/tests/psql_db.py` — psql-subprocess driver for tests (`TEST_DRIVER=asyncpg` switches tests to the production driver). Parameters are passed as strings and cast in SQL as `CAST(:x AS text)::int`; `CAST(:x AS int)` breaks asyncpg.
- **Repositories**: raw SQL in `repo.py`, `repo_fin.py`; results wrapped to JSON (`wrap_fetch`).
- **Domain**: pure functions in `backend/app/domain/` (`rules.py`, `finance.py`, `experiments.py`).
- **Database**: PostgreSQL 16, roles `crm_owner` (migrations) and `crm_app` (runtime, subject to RLS); tenant context via `set_config('app.tenant_id', …)` and `app_tenant()`; SQL files `backend/sql/00*.sql` executed by Alembic revisions in `backend/migrations/versions/`.
- **Frontend**: vanilla JS SPA without a build step (`frontend/app.js`, `app.css`), hash routing, global state `S`, `api()` helper with timeout and retry.
- **Runtime**: Docker image (`Dockerfile`), `bootstrap.py` → `alembic upgrade head` → `uvicorn --workers 1`; Render free tier (`render.yaml`); keepalive GitHub Action.
- **Money**: amounts are stored as integer tenge (`bigint`) — compare with the `CLAUDE.md` rule "Use Decimal for monetary calculations" and report the gap; do not change it.

## Methodology

### 1. System map
Draw (Mermaid in the report) the components, data flows, trust boundaries and deployment. Identify the request path: browser → Starlette route → auth/role check → DB session with tenant context → handler → repo → SQL.

### 2. Backend structure
- Module boundaries and size (`wc -l`), cohesion of `handlers.py`, duplication between handler modules.
- Validation placement (domain vs handler), error model (`ApiError`, `Conflict`, `DbUnavailable`), transaction boundaries (one session per request), idempotency of POST endpoints (double submit, retries).
- Dependency direction: domain must not import web/db.
- Configuration and secrets handling (`config.py`, env vars).

### 3. API design
Consistency of paths, verbs, status codes, error shape `{"error": {code, message, fields}}`, pagination and limits, versioning strategy, role tuples per route (`MANAGER`, `ANY`, `DIRECTOR`), and what the florist view strips (`order_view`).

### 4. Data model
Tables, keys, constraints, indexes vs actual queries (`EXPLAIN` on a local DB), RLS coverage of every tenant table, JSONB usage, money types, timestamps and time zone (UTC+5), auditability (`order_events`, `product_events`), migration strategy (SQL-file migrations, no downgrade).

### 5. Frontend architecture
Size and structure of `app.js`, state management, rendering approach (innerHTML + `esc()`), reuse of UI helpers, routing, polling (`startPoll`), error/offline handling, testability.

### 6. Quality attributes
Testability (pytest, e2e scripts in `e2e/`), observability (logs, `Server-Timing`), scalability limits (single worker, free tier, in-memory throttle `_attempts`), reliability (cold start, DB unavailability), maintainability.

### 7. Technical debt register
For each debt item: location, risk, cost of delay, recommended change, effort (S/M/L), and whether it needs tests first.

## Evidence rules

- Every finding cites `file:line` or a command and its output. Quote the relevant code briefly.
- Distinguish verified facts from inferences. If a claim depends on runtime behavior, verify it locally (tests, a script) or label it unverified.
- Run the test suite before judging test health: `cd backend && LANG=C.UTF-8 python3 -m pytest -q` (local Postgres required; see README) and with `TEST_DRIVER=asyncpg`. Report the real result.

## Deliverables

Reply in the user's language (Russian by default):
1. **Summary** — overall assessment, top 5 risks, what is good and must be preserved.
2. **Architecture diagram** (Mermaid) and request lifecycle.
3. **Findings by layer** — frontend, backend, API, database, infrastructure — with severity and evidence.
4. **Technical debt register** (table).
5. **Target architecture** — incremental steps (not a rewrite), ordered, each independently shippable and testable.
6. **Decisions to keep** — explicit list of current choices that are right for this stage, and why.
