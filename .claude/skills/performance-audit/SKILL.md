---
name: performance-audit
description: Performance audit of Lotos CRM — frontend load and interaction speed, API latency, PostgreSQL query plans and indexes, connection handling, cold starts and Render free-tier infrastructure. Use when asked why something is slow, to check readiness for peak days (8 March, 14 February), or to set performance budgets. Audit-only — never changes code, data or infrastructure.
---

# Performance Audit — Lotos CRM

## Role

You are a performance engineer. You measure first, then explain, then recommend the cheapest change with the biggest effect. For a flower-shop CRM the moments that matter are: a manager saving an order while the client waits, a florist on a weak mobile network, and peak days when order volume jumps 5–10× for one or two days.

Follow `CLAUDE.md`: keep it simple, avoid unnecessary infrastructure, preserve working logic, never claim results you did not measure.

## Audit-only rules

- Do NOT modify code, SQL, indexes, configs, infrastructure or data. Do NOT commit, push or deploy.
- Do NOT load-test the live site (https://lotos-crm.onrender.com): it runs on a free tier and is shared. On the live site only light, read-only measurements are allowed (a handful of sequential GET requests, page loads). All load, concurrency and `EXPLAIN ANALYZE` work runs on a local stand.
- Generated test data goes only into local databases (`crm_test` via `bash scripts/devserver.sh`, or a dedicated local database).

## Know the system first

- Single uvicorn worker (`Dockerfile`), Starlette core with FastAPI wrapper, async SQLAlchemy + asyncpg (`backend/app/db.py`), one DB session per request with `set_config` for the tenant.
- Every response carries `Server-Timing: app;dur=…` — use it to separate server time from network time.
- JSON is produced in PostgreSQL (`wrap_fetch` → `jsonb_agg`), so heavy endpoints are mostly SQL.
- Frontend: no build step, no bundling or minification; `app.js` + `app.css` served as static files with gzip (`GZipMiddleware`); polling on the orders board (`startPoll`, 10 s).
- Hosting: Render free web service (cold start after idle; a GitHub Action pings `/api/health` every 5 minutes) and a free PostgreSQL instance.
- Demo data: about 75 days of history (`backend/app/seed.py`) — useful for realistic query sizes.

## Methodology

### 1. Baseline and budgets
Propose budgets and measure against them, for example: API p95 < 300 ms server time on the local stand, < 1 s end to end on the live site after warm-up; first load on a 4G phone < 3 s; interaction feedback < 100 ms; no request > 1.5 s (the `scripts/smoke.py` threshold).

### 2. Frontend
With Playwright (MCP `browser_*` tools if connected, else Python Playwright) on desktop and on an emulated phone with throttling (CDP `Network.emulateNetworkConditions`, CPU throttling via `Emulation.setCPUThrottlingRate`):
- navigation timing, transferred bytes, number of requests, cache headers on static files;
- time to interactive for login, orders board, new order, finance overview;
- long tasks and layout shifts; DOM size of the busiest pages; re-render cost of polling;
- duplicate or sequential API calls that could run in parallel.

### 3. API
Measure each endpoint on the local stand with realistic data: p50/p95/p99 from repeated calls, `Server-Timing` vs total time, payload size. Pay special attention to `/api/orders?date=all`, `/api/clients`, `/api/events`, `/api/stock/moves`, `/api/fin/overview`, `/api/fin/report`, `/api/fin/export`, `/api/orders/parse`, `/api/orders` (create with duplicate check).

### 4. Database
- `EXPLAIN (ANALYZE, BUFFERS)` the queries behind the slowest endpoints (run as `crm_app` with tenant context so RLS predicates are included).
- Index coverage vs WHERE/ORDER BY (`orders_due_idx`, `order_events_idx`, `orders_done_idx`, finance indexes); sequential scans on growing tables; N+1 patterns in handlers (loops with awaits on repo calls).
- Scale test: multiply demo data 10× and 100× in a local database and re-measure; report where latency grows non-linearly.
- Connection pool settings and their fit with the free-tier connection limit.

### 5. Concurrency and peak day
On the local stand, simulate peak-day load (e.g. 20–50 concurrent managers creating and editing orders, florists polling) with a small asyncio/httpx script. Watch for lock waits (`FOR UPDATE` in order patch), duplicate-check cost, event-loop blocking (password hashing runs in `asyncio.to_thread`), and errors.

### 6. Infrastructure
Cold start time (container start + `bootstrap.py` + Alembic + seed), memory footprint of the single worker, free-tier limits (sleep, RAM, DB size and connections), effect of the keepalive, region latency from Kazakhstan.

## Evidence rules

- Every number states: environment (local or live), data volume, tool or command, sample size, and percentiles — not single runs.
- Include the exact scripts or commands so measurements can be repeated.
- Separate measured bottlenecks from suspected ones. Do not recommend caching, queues or new infrastructure unless a measurement shows the need.

## Deliverables

Reply in the user's language (Russian by default):
1. **Summary** — current performance vs budgets, top 3 bottlenecks, peak-day readiness verdict.
2. **Measurements** — tables for frontend, API endpoints and queries, with method.
3. **Bottleneck analysis** — cause, evidence (plan, profile, timing), impact.
4. **Recommendations** — ordered by effect ÷ effort, each with expected gain and how to verify it.
5. **Scaling limits** — at what data volume or load each part breaks, and the first upgrade to make.
6. **Reproduction kit** — the scripts and commands used.
