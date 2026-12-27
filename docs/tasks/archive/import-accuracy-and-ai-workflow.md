# Import accuracy and AI workflow hardening

- **Status:** `COMPLETE`
- **Branch / PR:** PRs #8 (`c51f254`), #9 (`fb1f986`), #10 (`8369f16`), #11 (`a85d72c`), #12 (`5658371`)
- **Owner sign-off:** approved in chat on 2026-12-27 (hybrid formula handling, best-practice sheet directions, configurable OpenRouter fallback, automatic once-per-dataset anomaly generation when configured)

## Goal & non-goals
- **Goal:** Accurately import real ledger sheets (`Summary` expenses, `ack transport`, literal and cached formulas) without double-counting (`breakup of paddy`, `raja paddy`), expose an excluded-rows breakdown, surface real FastAPI error messages, and harden deterministic Insights plus the OpenRouter AI chat/anomalies workflow.
- **Non-goals:** Mutating uploaded workbook rows via LLM, introducing an interactive column-mapping wizard, adding DB schema migrations in this slice, or altering legacy `/dashboard/reports`.

## Acceptance criteria
- [x] `Summary`-style sheets with valid `(date, description, amount)` headers are parsed instead of skipped by sheet name.
- [x] `breakup of paddy` and payable-reconciliation sheets (both `balance` and `total paid` columns) stay excluded with clear per-row reasons so totals are never double-counted.
- [x] Header priority resolves `amount`/`amt` ahead of `advance`/`total paid` and `description`/`descn` ahead of `party` without collapsing valid sheets.
- [x] Literal arithmetic formulas (`=50*16`) evaluate via a safe `Decimal` AST allowlist (`formula_evaluated`); cell-reference formulas use finite numeric Excel cached values when available (`formula_cached`), and missing/error/unsafe formulas stay excluded as `formula_value`.
- [x] `GET /v2/imports/{import_id}` returns `excluded_summary` grouped by `(sheet_name, reason)` and `value_source` per transaction without exposing raw workbook rows.
- [x] Frontend `client.ts` extracts FastAPI `detail` / `detail.message` and error codes; `GET /v2/conversations?dataset_version_id=...` reloads persisted threads from Postgres and exposes `ai_configured`.
- [x] `OPENROUTER_MODEL` is env-configurable; `404` tool-unsupported, `429`, `5xx`, and transport errors trigger deterministic fallback cleanly with no orphan `conversations` rows.
- [x] `anomalies` mode inspects `get_transactions`, `get_data_quality`, `find_unusual_entries`, and `find_duplicate_candidates`; deterministic Insights report top outliers, duplicates, and date-year outliers; `MAX_ROWS` raised to `25_000`.
- [x] UI shows `en-IN` formatted Income, Expense, and Net cash flow, collapsible excluded breakdown, formula provenance badges, calm setup state when AI is unconfigured, and Postgres-backed thread reload.

## Contract & safety impact
- **DB migration:** none (formula provenance is derived server-side from `source_rows.raw_cells` without altering stored raw JSON).
- **API routes / schemas:** additive fields on `ImportDetailResponse` (`excluded_summary`) and `TransactionResponse` (`value_source`); new `GET /v2/conversations?dataset_version_id=...` returning `{ items, ai_configured }`. Run `make gen-api`.
- **Env vars:** optional `OPENROUTER_MODEL` added to `backend/.env.example` and `render.yaml` (defaults to `inclusionai/ling-3.0-flash-fin:free`).
- **Security / money checks:** strict `Decimal` math (no `eval()`, no float money), membership-scoped RLS unchanged, `mill_runtime` unchanged, zero secret/raw-row logging, strict `<cite>` zero-hallucinated-math guard preserved.

## Tasks
- [x] Update parser (`Summary` ledger support, reconciliation/breakdown exclusions, header priority, safe AST `Decimal` formula evaluation, lazy `data_only=True` cached fallback) and `service.py` / `routes/imports.py`
- [x] Harden `config.py`, `openrouter.py`, `tools.py`, `graph.py`, `chat_graph.py`, `citations.py`, `conversations.py`, `routes/conversations.py`
- [x] Run `make gen-api` and update `frontend/src/lib/api/client.ts`, `frontend/src/app/import/page.tsx`, `frontend/src/app/import/ai-assistant.tsx`
- [x] Update/add synthetic unit & route tests; run read-only aggregate verification on the sample workbook
- [x] Run `make check` and confirm all checks pass (ruff, mypy, 83 passed / 1 skipped, OpenAPI/TS sync, eslint, next build)

## Release notes / open follow-ups
- Owner to verify `OPENROUTER_API_KEY` (and optional `OPENROUTER_MODEL`) plus port-`5432` session-pooler `RUNTIME_DATABASE_URL` in Render before manual end-to-end smoke test.
- Follow-up: rotate `mill_runtime` password tracked in `tasks/rice-mill-v2.md`.
