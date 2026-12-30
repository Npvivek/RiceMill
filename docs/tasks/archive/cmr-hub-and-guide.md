# Govt CMR Hub & Plain-English Business Guide (Phase 1)

- **Status:** `COMPLETE`
- **Branch / PR:** `feat/cmr-hub-and-guide` (PR #28, `99b75da`)
- **Owner sign-off:** Approved (`cmr_portal_integration_plan.md` on 2026-12-30 — Phase 1 first)

## Goal & non-goals
- **Goal:** Give family members a single protected `/cmr` page linking directly to verified AP Paddy Procurement Portal (`paddyprocurement.ap.gov.in`) reports, a weekly export checklist, and a plain-English CMR lifecycle + glossary so anyone can learn the business quickly.
- **Non-goals:** Zero database migrations, zero backend/API changes, zero portal passwords stored, zero scraping/bot-check bypasses, and no portal report parsing yet (reserved for Phase 2 once 1 sample export per report is reviewed).

## Acceptance criteria
- [x] Protected `/cmr` route reuses `DashboardShell` and redirects unauthenticated visitors to `/login?next=/cmr`.
- [x] `Govt CMR` link appears in `DashboardShell` sidebar (desktop & mobile) between `Workbook imports` and `Public website`.
- [x] `Portal Links & Checklist` tab includes a browser-local weekly export checklist (4 core reports + reset) and verified external bookmark links (`target="_blank" rel="noopener noreferrer"`).
- [x] `Business Guide` tab shows the 6-stage CMR lifecycle flow and searchable 12-term glossary mapped directly from the portal.
- [x] `npm run lint --prefix frontend && npm run build --prefix frontend && make check-api` and GitHub CI pass green.
- [x] Live verification confirms `/cmr` works on `1280×800` desktop and `390×844` mobile with zero overflow or console errors.

## Contract & safety impact
- **DB migration:** none
- **API routes / schemas:** none
- **Env vars:** none
- **Security / money checks:** Zero credentials stored, zero portal requests from server, zero personal/account data hardcoded.

## Release notes / open follow-ups
- Phase 2 (auto-detecting portal export/paste/PDF importer + CMR dashboard) waits for 1 sample file per report exported manually by the owner.
- Phase 3 top priority (`3a`): reconcile pending `Miller Claims` against Excel receipts in `/import`.
