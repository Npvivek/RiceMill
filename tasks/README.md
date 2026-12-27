# Project documentation index

Start new features from [tasks/_template.md](_template.md) following the 5-stage ADLC workflow in [AGENTS.md](../AGENTS.md).

| File | Type | Status | Last updated | Description |
|---|---|---|---|---|
| [tasks/README.md](README.md) | index | active | 2026-12-27 | Index and read order for project documentation. |
| [tasks/_template.md](_template.md) | template | active | 2026-12-27 | Combined 1-page spec + checklist template for new features. |
| [tasks/rice-mill-v2.md](rice-mill-v2.md) | handoff | active | 2026-09-24 | Deployed A-C and D code, hosted D smoke evidence, and remaining release gates. |
| [tasks/rice-mill-v2-ai-chat.md](rice-mill-v2-ai-chat.md) | handoff | active | 2026-09-25 | AI chat implementation checklist and deployment test gate. |
| [tasks/archive/rice-mill-v2-recon-2026-09-23.md](archive/rice-mill-v2-recon-2026-09-23.md) | recon | archived | 2026-09-23 | Dated pre-C code and schema findings with a proposed build order. |
| [specs/ai-backend-and-dashboard.md](../specs/ai-backend-and-dashboard.md) | spec | active | 2026-09-23 | Intended behavior and acceptance criteria for the dashboard and v2 backend. |
| [specs/ai-chat-and-anomalies.md](../specs/ai-chat-and-anomalies.md) | spec | active | 2026-09-24 | Intended behavior and safety rules for AI anomalies and chat. |
| [specs/decisions.md](../specs/decisions.md) | decision | active | 2026-09-25 | Append-only record of architectural and security decisions. |

## Read order

Before acting, read this index, then the relevant active doc in `tasks/`, then [specs/decisions.md](../specs/decisions.md) if touching a settled architectural or security choice. Existing feature specs in `specs/` remain linked from their handoffs; consult [tasks/archive/](archive/) only for historical context.
