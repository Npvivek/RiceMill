## Summary
- 

## Checklist
- [ ] `make check` passes locally (`ruff`, `mypy`, `pytest`, `eslint`, `next build`, OpenAPI/TS sync).
- [ ] If FastAPI routes/schemas changed: ran `make gen-api` and pinned explicit `"description"` on any `422` response.
- [ ] Money invariants preserved (`Decimal` on backend, `BigInt` paise on frontend).
- [ ] No secrets, `.env` values, LLM prompts, or raw workbook rows committed or logged.
- [ ] If SQL migrations changed: additive-first and tested on a throwaway Postgres (no startup DDL, `mill_runtime` RLS scoped).
- [ ] Updated `docs/architecture.md` if component boundaries, routes, tables, or core pipelines changed.
