# Project documentation index

Start new features from [docs/tasks/_template.md](_template.md) following the 5-stage ADLC workflow in [AGENTS.md](../../AGENTS.md).

## Active docs

| File | Type | Purpose |
|---|---|---|
| [docs/architecture.md](../architecture.md) | architecture | Living HLD + LLD reference (diagrams, DB/RLS, API map, parser, AI flows). |
| [docs/decisions.md](../decisions.md) | decisions | Append-only log of hard-to-reverse architectural and security choices. |
| [docs/tasks/_template.md](_template.md) | template | Combined 1-page spec + checklist template for every new feature. |

## Open ops reminders

- Rotate the `mill_runtime` password in Supabase and update Render's `RUNTIME_DATABASE_URL` when convenient.
- Run the opt-in two-workspace live RLS test against an isolated database (never against production) when a test DB is available.
- Complete a backup/restore drill against an isolated target.

## Archive (historical context only)

- **Superseded specs:** [docs/archive/](../archive/) — Sep 2026 specs (`ai-backend-and-dashboard.md`, `ai-chat-and-anomalies.md`).
- **Completed tasks & handoffs:** [docs/tasks/archive/](archive/) — `analytics-hygiene-and-reparse.md`, `backend-analytics-ai-and-perf.md`, `cmr-hub-and-guide.md`, `import-accuracy-and-ai-workflow.md`, `import-ux-and-chat-polish.md`, `rice-mill-v2.md`, `rice-mill-v2-ai-chat.md`, `rice-mill-v2-recon-2026-09-23.md`.
