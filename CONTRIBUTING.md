# Contributing

Thanks for contributing to **Panduranga Rice Mill**. Read [AGENTS.md](AGENTS.md) for non-negotiable invariants and [docs/architecture.md](docs/architecture.md) for system design before opening a PR.

## Local Setup

Use **Python 3.12** (see `.python-version`, `backend/Dockerfile`, and CI) and **Node 22**.

```bash
# Backend
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
test -f .env || cp .env.example .env
.venv/bin/uvicorn app.main:app --reload

# Frontend (separate terminal)
cd frontend
npm install
test -f .env.local || cp .env.example .env.local
npm run dev
```

- **Sample workbook:** private workbooks in `Data/` are gitignored. Use `backend/tests/fixtures/synthetic_mill_accounts.xlsx` to test `/import` safely without real family records.
- **Database:** `RUNTIME_DATABASE_URL` must always use the restricted `mill_runtime` role over session pooler port `5432` — never commit credentials or attach admin URLs to the API server.
- **OpenAPI parity:** Python 3.14 changes HTTP `422` phrases (`"Unprocessable Content"` vs 3.12 `"Unprocessable Entity"`). Always pin explicit `"description"` strings on FastAPI `422` responses.

## Workflow & Checks

1. Branch off `main` (one focused change per PR).
2. For new features, start from [docs/tasks/_template.md](docs/tasks/_template.md) and align on scope before editing code.
3. If you change any FastAPI route or schema, regenerate types:
   ```bash
   make gen-api
   ```
4. Run the full verification suite before pushing:
   ```bash
   make check
   ```
5. Never commit API keys, `.env` files, LLM prompts, or raw workbook rows.
6. Test SQL migrations in `supabase/migrations/` against a throwaway Postgres before applying to Supabase (e.g., `docker compose up -d postgres` using the local-only `docker-compose.yml`), and always make migrations additive first.
