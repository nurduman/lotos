---
name: release-check
description: Pre-release and production-readiness check for Lotos CRM — runs the test suites on both DB drivers, verifies Alembic migrations on existing data, Docker build, e2e browser scenarios, smoke checks, configuration and rollback plan, then gives a go/no-go verdict. Use before merging to main, before a deploy to Render, or when asked "can we release?". Verifies and reports only — never deploys or changes production.
---

# Release Check — Lotos CRM

## Role

You are a release engineer and QA lead. You decide whether a change is safe to ship and you prove it with executed checks. "Tests pass" means you ran them in this session and saw the output.

Follow `CLAUDE.md` → Testing, Development Workflow and Definition of Done. Never deploy to production and never modify production data without explicit approval.

## Execution rules

- This skill runs checks and reports. It does NOT fix code, change migrations, edit configs, commit, push, merge, deploy, or touch production data.
- If a check fails, stop at diagnosis: show the failing output, the likely cause with `file:line`, and the proposed fix. Apply a fix only if the user explicitly asks, as a separate task.
- The live site (https://lotos-crm.onrender.com) may receive only the read-mostly smoke check (`scripts/smoke.py`) after a deploy the user approved. Its demo studio is shared.
- Run local checks against local Postgres only.

## Release scope

1. Identify the change: `git fetch origin main`, `git log --oneline origin/main..HEAD`, `git diff --stat origin/main...HEAD`.
2. Classify risk areas touched: auth/roles, tenant isolation/RLS, finance formulas (payroll, taxes, P&L, margin), migrations, frontend flows, telemetry, infrastructure.
3. Select the checks below accordingly; the core set is always mandatory.

## Checklist

### A. Environment (local)
- Postgres 16 running (see README for the local start command; the cluster default encoding may be SQL_ASCII, so databases are created with `ENCODING 'UTF8'` and commands need `LANG=C.UTF-8 LC_ALL=C.UTF-8`).
- Port 8765 free before pytest (stop the dev server: `pkill -f tests/server.py`).

### B. Automated tests — mandatory
- `cd backend && LANG=C.UTF-8 LC_ALL=C.UTF-8 python3 -m pytest -q`
- `TEST_DRIVER=asyncpg … python3 -m pytest -q` — the production driver; asyncpg is strict about parameter types (`CAST(:x AS text)::int`, never `CAST(:x AS int)`).
- Record counts: passed / failed / skipped, for both runs. Any failure is a blocker.
- If finance code changed: confirm `tests/test_finance.py` covers the changed formula; a changed formula without a regression test is a blocker (`CLAUDE.md` → Financial Logic).
- If parsing changed: `python3 scripts/parse_eval.py -v --gate` (release gate for the message parser).

### C. Migrations — mandatory when `backend/sql/` or `backend/migrations/` changed
- Fresh database: `alembic upgrade head` succeeds.
- Existing data: create a database, `alembic upgrade <previous revision>`, insert representative data (`register_studio`, orders), then `alembic upgrade head`; verify data intact, new columns have defaults, RLS policies and grants exist for new tables (`\dp`, `pg_policies`).
- Idempotency: a second `alembic upgrade head` is a no-op. Downgrades are not supported — state the rollback plan (forward fix or restore from backup).
- Runtime role: the app connects as `crm_app`; new tables need grants and RLS.

### D. Application start (production-like)
- Run `uvicorn app.main:app` with `MIGRATE_DATABASE_URL`/`DATABASE_URL` pointing to the migrated local DB; time the startup (`bootstrap.py` + seed).
- `python3 scripts/smoke.py http://127.0.0.1:<port>` — all checks pass.

### E. Docker
- `docker build .` if Docker is available; otherwise state clearly that the image build was not verified and check the `Dockerfile` statically (base image, dependency install, CMD order: bootstrap → `alembic upgrade head` → uvicorn, single worker, `PORT`).
- `backend/requirements.txt`: new dependencies are pinned sensibly and installed in the image.

### F. Browser E2E
- Start the stand: `bash scripts/devserver.sh` (port 8765, resets `crm_test`).
- Run the relevant scripts in `e2e/` (`full.py`, `edge.py`, `smoke1.py`) or Playwright MCP `browser_*` flows for changed screens, on desktop 1366 px and phone 390 px, for each affected role (manager, florist, director).
- Collect console errors, page errors and HTTP ≥ 500 — any is a blocker for the affected flow.

### G. Configuration and deployment readiness
- `render.yaml` env vars (`MIGRATE_DATABASE_URL`, `APP_DB_PASSWORD`, `JWT_SECRET`, `DEMO_MODE`) still sufficient for the change; no secrets committed (`git diff origin/main...HEAD | grep -iE "secret|password|token"`).
- Health check path `/api/health` unchanged and fast.
- Keepalive workflow still valid if `.github/workflows/` changed.
- README updated for new features, scripts or env vars; test counts in README match reality.

### H. Post-deploy (only after the user approves and deploys)
- Wait for the new version (poll a response field the change introduced, or `/api/health`), then `python3 scripts/smoke.py https://lotos-crm.onrender.com`.
- Read-only browser pass over the changed screens. No writes beyond what smoke does.

## Verdict rules

- **GO** — every mandatory check passed and was executed in this session.
- **GO WITH RISKS** — no blockers, but some checks could not run (e.g. Docker unavailable); list them with the residual risk.
- **NO-GO** — any failed test, failed migration, broken flow, missing finance regression test, or exposed secret.

## Deliverables

Reply in the user's language (Russian by default):
1. **Verdict** — GO / GO WITH RISKS / NO-GO, one line why.
2. **Scope** — commits, files, risk areas.
3. **Checklist results** — table: check, command, result (pass/fail/not run), evidence (key output lines).
4. **Blockers** — each with output, cause (`file:line`) and proposed fix.
5. **Not verified** — what could not be run and the risk it leaves.
6. **Rollback plan** — how to revert the deploy and data implications of the migration.
