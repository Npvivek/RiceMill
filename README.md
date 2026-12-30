# Panduranga Rice Mill

Public website and private family workbook workbench (Next.js 16 on Vercel, FastAPI on Render, Supabase Postgres/Auth/Storage).

## Local Setup

### Frontend
```bash
cd frontend
npm install
test -f .env.local || cp .env.example .env.local
npm run dev
```

### Backend
```bash
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
test -f .env || cp .env.example .env
.venv/bin/uvicorn app.main:app --reload
```

- Apply `supabase/migrations/*.sql` in filename order.
- Set `RUNTIME_DATABASE_URL` to the Supabase **session pooler (port 5432)** using the restricted `mill_runtime` role only—never admin/migration credentials.
- Set `OPENROUTER_API_KEY` (and optional `OPENROUTER_MODEL`) on the backend for Ask AI; deterministic ledger imports and Insights work without it.
- Set `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, and `NEXT_PUBLIC_V2_API_URL` in Vercel / `frontend/.env.local`.

## Checks & Docs

- Run all checks: `make check` (`ruff`, `mypy`, `pytest`, `eslint`, `next build`, OpenAPI/TS sync).
- After changing FastAPI routes or schemas: `make gen-api`.
- Workflow & docs: [CONTRIBUTING.md](CONTRIBUTING.md) · [AGENTS.md](AGENTS.md) · [docs/architecture.md](docs/architecture.md) · [docs/tasks/README.md](docs/tasks/README.md).
- Test sample workbook (fake data): `backend/tests/fixtures/synthetic_mill_accounts.xlsx`.
