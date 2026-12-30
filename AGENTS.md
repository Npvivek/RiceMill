# Project guide & ADLC workflow

Panduranga Rice Mill is two things in one repo: a public website for the mill, and a private family accounts workbench turning messy Telugu/English `.xlsx` workbooks into auditable cash-flow records and evidence-backed explanations.

## Non-negotiable invariants

- **Money:** use `Decimal` on the backend; never use floats for canonical ledger totals.
- **Database & security:** keep admin/migration credentials off the request service; run API requests as `mill_runtime` with membership-scoped RLS. Never run schema setup at request startup.
- **Privacy & secrets:** never commit or log API keys, credentials, prompts, or raw workbook rows.
- **Source of truth:** never mutate uploaded workbook records via an LLM or let an LLM invent unverified numbers.
- **API contract:** after changing FastAPI routes or schemas, run `make gen-api` and keep `make check` green.
- **Frontend docs:** check [frontend/AGENTS.md](frontend/AGENTS.md) before writing Next.js 16 code.
- **Legacy DB data:** `public.reports` table remains untouched in Postgres (UI retired in favor of `/import`).

## Documentation layout

- **Read order:** `docs/tasks/README.md` → `docs/architecture.md` (HLD/LLD reference) → active `docs/tasks/<feature>.md` → `docs/decisions.md` (only if touching a settled architectural/security choice).
- **One file per active feature:** put goal, acceptance criteria, contract changes, safety/test plan, and checklist in `docs/tasks/<feature>.md` (copy [docs/tasks/_template.md](docs/tasks/_template.md)).
- **Living architecture doc:** update [docs/architecture.md](docs/architecture.md) only when a component boundary, schema table, API route, or core pipeline changes.
- **Decisions are append-only:** use [docs/decisions.md](docs/decisions.md) strictly for hard-to-reverse architectural or security choices (auth, RLS, hosting, schema boundaries). Put small behavioral tweaks in commit/PR descriptions; never rewrite past entries.
- **Archive when done:** move completed feature docs to `docs/tasks/archive/` (superseded Sep 2026 specs live in `docs/archive/`). Do not edit files marked `COMPLETE` or archived recon reports.
- **Code citations:** in task/archive docs, use line-fragment Markdown links like `[file.py](../../backend/app/file.py#L18)`, without `(line 18)` in the link text.

## Module map (where new features go)

- **Backend domain modules:** `backend/app/v2/<domain>/` (`models.py`, `repository.py`, `storage.py`, `analytics.py`, `service.py` as needed) + routes under `backend/app/v2/api/routes/<domain>.py` registered in `router.py`.
- **Frontend routes & domain helpers:** `frontend/src/app/<domain>/` (page + `components/` + hooks) and pure helpers in `frontend/src/lib/<domain>/`.
- **Shared API types:** generated into `frontend/src/lib/api/schema.d.ts` via `make gen-api` (never hand-edit).
- **Migrations:** additive SQL files in `supabase/migrations/` in timestamp order.
- **Synthetic sample workbook:** `backend/tests/fixtures/synthetic_mill_accounts.xlsx` (`Data/` is local-only and gitignored).

## ADLC workflow (for every new feature)

1. **Align:** discuss problem, scope, non-goals, and data/security impact before writing code or docs.
2. **Spec (`DRAFT` → `APPROVED`):** write one short `docs/tasks/<feature>.md` from `docs/tasks/_template.md`. Stop for owner approval before implementing.
3. **Implement slices:** branch off `main` (one branch per feature; keep unrelated fixes separate). Check off items as they land; run `make gen-api` when API contracts change.
4. **Verify:** pass `make check` (`ruff`, `mypy`, `pytest`, `eslint`, `next build`, OpenAPI/TS sync) and CI. Test SQL migrations against a throwaway Postgres before applying to Supabase, then run a manual smoke test with synthetic data (and delete fixtures).
5. **Ship & archive:** merge PR, apply additive migrations first, deploy backend and frontend from the same commit, mark the doc `COMPLETE`, and `git mv` it to `docs/tasks/archive/`.
