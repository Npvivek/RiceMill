# Backend analytics accuracy, query performance, and AI guardrails

- **Status:** `COMPLETE`
- **Branch / PR:** `fix/backend-analytics-ai-and-perf`
- **Owner sign-off:** self-approved autonomously per R3

## Goal & non-goals
- **Goal:** Fix silent `10,001`-row dataset truncation in `PostgresAnalysisRepository.load()`, eliminate `1 + N` queries in `PostgresImportRepository.list()`, bound `export_rows()` memory on `scope != "all"`, fix parser `split_amounts` zero-debit / `subtotal` edge cases, and harden AI tool filter normalization, cursor limits, and synthesis fallback.
- **Non-goals:** No database migrations, no FastAPI OpenAPI schema/route changes, no changes to `public.reports`, and no modifications to frontend files.

## Acceptance criteria
- [x] `PostgresAnalysisRepository.load()` loads up to `MAX_ROWS` (`25,000`) rows without truncating `10,002`–`25,000`-row datasets and raises `AnalysisInputError` cleanly above `25,000`.
- [x] `PostgresImportRepository.list()` executes one batched SQL query (`LEFT JOIN LATERAL` on latest committed `dataset_versions`) with exact parity to `_summary()` for `staged`, `failed`, and reparsed multi-version imports.
- [x] `PostgresImportRepository.export_rows()` with `scope != "all"` uses the two-step `(t.id, t.description)` filter-before-hydrate pattern so `raw_cells` JSONB memory stays bounded to `<= 25,000` rows.
- [x] `parser.py` classifies explicit `0.00` in split `Debit`/`Credit` columns as `zero_amount` (not `missing_amount`) and excludes exact `subtotal` / `sub total` summary rows via `TOTAL_LABELS`.
- [x] `tools.py` ignores empty-string filter values (`start`, `end`, `direction`, `category`), `chat_graph.py` aligns `TransactionsArgs.cursor <= 25_000` and attempts a `tool_choice="none"` synthesis pass inside `agent()` before abstaining when evidence exists, and `openrouter.py` omits `tools`/`tool_choice` on 400 fallback for `tool_choice="none"`.
- [x] Regression tests cover every fix and `make check` passes cleanly.

## Contract & safety impact
- **DB migration:** none
- **API routes / schemas:** none (`make check` verifies OpenAPI/TS parity unchanged)
- **Env vars:** none
- **Security / money checks:** Preserves `Decimal` money arithmetic, `mill_runtime` workspace-scoped queries, read-only AI tools, and fail-closed `<cite>` validation.

## Tasks
- [x] Implement parser and import repository fixes + regression tests
- [x] Implement AI repository, tool, chat graph, and OpenRouter adapter fixes + regression tests
- [x] Run `make check`, black-box acceptance tests, and code review
- [x] Confirm CI green, merge PR to `main`, delete branch, and archive task doc

## Release notes / open follow-ups
- Merged as PR #26 (`9ca2c9f`) with 8/8 CI checks passing; remote branch deleted.
- Pure backend Python/SQL changes; safe to deploy ahead of or alongside frontend slices.
