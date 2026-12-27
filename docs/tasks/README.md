# Project documentation index

Start new features from [docs/tasks/_template.md](_template.md) following the 5-stage ADLC workflow in [AGENTS.md](../../AGENTS.md).

## Active docs

| File | Type | Purpose |
|---|---|---|
| [docs/architecture.md](../architecture.md) | architecture | Living HLD + LLD reference (diagrams, DB/RLS, API map, parser, AI flows). |
| [docs/specs/decisions.md](../specs/decisions.md) | decisions | Append-only log of hard-to-reverse architectural and security choices. |
| [docs/tasks/_template.md](_template.md) | template | Combined 1-page spec + checklist template for every new feature. |

## Open ops reminders

- Rotate the `mill_runtime` password in Supabase and update Render's `RUNTIME_DATABASE_URL` when convenient.
- Run the opt-in two-workspace live RLS test against an isolated database (never against production) when a test DB is available.
- Complete a backup/restore drill against an isolated target (and optionally delete the old Sep 24 `2,209`-row import row in Supabase SQL Editor).

## Archive (historical context only)

- **Specs:** [docs/specs/archive/](../specs/archive/) — superseded Sep 2026 specs (`ai-backend-and-dashboard.md`, `ai-chat-and-anomalies.md`).
- **Tasks & handoffs:** [docs/tasks/archive/](archive/) — completed feature docs (`import-accuracy-and-ai-workflow.md`, `import-ux-and-chat-polish.md`) and dated Sep 2026 handoffs (`rice-mill-v2.md`, `rice-mill-v2-ai-chat.md`, `rice-mill-v2-recon-2026-09-23.md`).
