# Import UX overhaul, inline evidence & AI grounding

- **Status:** `IN_PROGRESS`
- **Branch / PR:** 3 sequential PRs (PR A: `feat/ai-search-inline-evidence-and-docs`, PR B: `feat/unified-shell-tabbed-import`, PR C: `feat/public-mobile-polish`)
- **Owner sign-off:** approved in plan artifact on 2026-12-27

## Goal & non-goals
- **Goal:** Fix AI chat search/date-span inaccuracies (`"bran"` count returning total rows, sub-period totals missing date labels), attach inline evidence previews to Insights, add Ledger search/filters/sort/pagination, unify `/import` inside the Dashboard shell without the `Workspaces` tab, retire the redundant `Intelligent anomalies` box, and polish public site mobile UX.
- **Non-goals:** DB schema migrations, modifying `/dashboard/reports` data, removing backend `/v2/workspaces` or `mode="anomalies"` contracts, or touching `.claude/` until explicitly confirmed.

## Acceptance criteria
- [ ] `get_transactions()` supports `query` description search and returns `matching_income`, `matching_expense`, `matching_net` so `"How many bran entries?"` returns `385` instead of `9,157`.
- [ ] Chat context injects full dataset date span (`earliest_date`, `latest_date`, `transaction_count`) and validator enforces citing `start`/`end` whenever `summarize_cash_flow` totals are cited.
- [ ] `FindingResponse.evidence` includes scoped transaction previews; `GET /v2/imports/{import_id}` supports optional `q`, `direction`, `sheet`, `sort`, returning `available_sheets` and `filtered_total`.
- [ ] `specs/` and `tasks/` consolidated under `docs/specs/` and `docs/tasks/` with links updated.
- [ ] Shared `DashboardShell` wraps both `/dashboard/*` and `/import`; `Workspaces` tab removed and `/dashboard/workspaces` redirects to `/import`.
- [ ] Redundant `Intelligent anomalies` box retired; `/import` uses 3 tabs (`Ledger` default, `Insights`, `Ask AI`), grouped Insights with collapsible inline evidence dropdowns, no-unmount React-state `highlightedTxId`, and `New conversation`.
- [ ] Public site mobile (`390×844`): nav drawer on `/`, no WhatsApp FAB overlap on `/` or `/contact`, aligned `/products` copy + clickable quote CTA.

## Contract & safety impact
- **DB migration:** none.
- **API routes / schemas:** additive fields on `FindingResponse` (`evidence`) and `ImportDetailResponse` (`available_sheets`, `filtered_total`); optional filter query params on `GET /v2/imports/{import_id}`. Run `make gen-api`.
- **Env vars:** none.
- **Security / money checks:** strict `Decimal` math, parameterized `ilike` search with escaped wildcards, allowlisted static `ORDER BY`, membership-scoped RLS unchanged, zero secret/raw-row logging.

## Tasks
- [ ] PR A: `docs/` reorg + archive old feature doc + backend AI search/span enforcement + inline Finding evidence + Ledger filters + `make gen-api` + tests + CI merge
- [ ] PR B: Shared `DashboardShell`, remove `Workspaces`, retire `Intelligent anomalies`, 3-tab `/import`, grouped Insights + inline evidence tables, no-unmount `highlightedTxId`, Ledger filters + `Page X of Y`, `New conversation` + CI merge
- [ ] PR C: Public site mobile drawer, WhatsApp FAB fix, `/products` copy + clickable quote CTA + live desktop/mobile verification + archive doc
