# Category breakdown, date-outlier toggle, CSV export, operating Insights & re-parse

- **Status:** `COMPLETE`
- **Branch / PR:** `feat/category-breakdown-and-csv` (PR #23), `feat/operating-insights-and-reparse` (PR #24)
- **Owner sign-off:** Approved (`"do all"` on 2026-12-30)

## Goal & non-goals
- **Goal:** Give family reviewers clear category-level cash-flow visibility, clean chart scaling around year typos (`2002`), downloadable CSV exports of filtered ledger and trend rows, operating-scope filtering on `Insights`, and an in-app `Re-parse` button so existing imports can be re-run with the latest parser without re-uploading a modified ZIP.
- **Non-goals:** No database schema migrations, no mutation of stored `source_rows` or past `dataset_versions`, no LLM calls for analytics/exports, no destructive cleanup of production imports, and no production credential changes.

## Acceptance criteria
- [ ] `Trends` tab shows a deterministic `Category breakdown` (top income & expense categories with exact `Decimal`/`BigInt` totals, percentages, and row counts) synced to the `All entries` / `Operating only` / `Non-operating` scope toggle. Clicking a category filters the `Ledger` tab to that category.
- [ ] `Trends` tab displays a `"Hide date outliers (N rows)"` toggle when rows fall ≥ 5 years from the median year (e.g., `2002`), cleanly excluding them from chart/trend scaling without mutating workbook rows.
- [ ] Filtered `Ledger` CSV export (`GET /v2/imports/{import_id}/export.csv`) downloads all matching rows (not just the visible page) with formula-injection neutralization and exact `Decimal` amounts. `Trends` tab also offers a client-side `Export Trends CSV` button.
- [ ] `Insights` evidence rows include `cash_flow_scope` so users can filter deterministic findings by `All`, `Operating only`, or `Non-operating` without re-running analysis.
- [ ] `POST /v2/imports/{import_id}/reparse` downloads the stored `.xlsx` with the user's JWT, re-parses it using the current `PARSER_VERSION`, and appends a new committed `dataset_version` (`version_number + 1`) while scoping `_summary()` and `detail()` strictly to the latest committed version so totals never double-count.
- [ ] Local checks (`make check`) and CI pass on every PR; live verification confirms desktop and mobile layouts.

## Contract & safety impact
- **DB migration:** none (`public.dataset_versions` already supports `version_number > 1` with `unique (import_id, version_number)` and `mill_runtime` already holds `select, insert, update` grants).
- **API routes / schemas:**
  - Extend `GET /v2/imports/{import_id}` with optional `category`, `category_breakdown`, `date_outlier_count`, `date_outlier_years`, and `hide_outliers`.
  - Add `GET /v2/imports/{import_id}/export.csv` (`text/csv`, membership-scoped `mill_runtime`, CSV formula neutralization).
  - Add `POST /v2/imports/{import_id}/reparse` (user JWT Storage download, atomic new `dataset_version`).
  - Extend `FindingEvidenceResponse` with `cash_flow_scope`.
  - Run `make gen-api` after route/schema changes.
- **Env vars:** none.
- **Security / money checks:** `Decimal` backend totals, `BigInt` paise frontend scaling, `mill_runtime` RLS on every query, formula-injection escaping (`=`, `+`, `-`, `@`, `\t`, `\r`) on CSV cells, zero logging of raw workbook rows or tokens.

## Tasks
- [x] PR 23: Backend (`category`, `category_breakdown`, `date_outlier_*`, `hide_outliers`, `export.csv`) + unit/route tests + `make gen-api`
- [x] PR 23: Frontend (`Category breakdown`, `Hide date outliers`, Ledger & Trends CSV export)
- [x] PR 24: Backend (`dataset_version` latest-version scoping in `_summary()`/`detail()`, `Storage.download()`, `reparse`, `cash_flow_scope` on `FindingEvidenceResponse`) + tests + `make gen-api`
- [x] PR 24: Frontend (`Insights` scope filter + `Re-parse` button) + update [architecture.md](../architecture.md)
- [x] Run `make check` and confirm CI green on each PR
- [x] Live smoke test on `https://rice-mill-steel.vercel.app/import` (read-only; do not mutate live imports unless verifying safely)

## Release notes / open follow-ups
- PR #23 (`35cede9`) and PR #24 (`10a824b`) merged with 8/8 CI checks and verified live on `https://rice-mill-steel.vercel.app/import` (Render `dep-dcq01l5bedkc73eq0v60`).
- No local Postgres/Docker is available in this workspace, so the opt-in two-workspace RLS integration test and backup/restore drill remain open owner ops items against an isolated test DB.
- Owner-only ops items remain untouched: rotate `mill_runtime` password, optional Sep 24 `2,209`-row import cleanup, optional OpenRouter credit.
