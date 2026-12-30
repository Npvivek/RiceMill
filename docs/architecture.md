# System Architecture (HLD & LLD)

Living engineering reference for **Panduranga Rice Mill**—grounded in `main` (`cb2d952`). Update this file only when a component boundary, schema table, API route, or core pipeline changes. For *why* hard-to-reverse choices were made, see [docs/decisions.md](decisions.md).

---

## 1. High-Level Design (HLD)

### System Context

```mermaid
flowchart LR
  User["Browser (Public + Family)"] --> Vercel["Vercel (Next.js 16)"]
  User -->|"Supabase Auth login"| SupaAuth["Supabase Auth (JWKS)"]
  Vercel -->|"SSR + Proxy session check"| SupaAuth
  User -->|"Bearer JWT + REST"| Render["Render (FastAPI Docker)"]
  Render -->|"JWKS verify"| SupaAuth
  Render -->|"mill_runtime (port 5432, RLS)"| SupaDB["Supabase Postgres"]
  Render -->|"User JWT (private bucket)"| SupaStorage["Supabase Storage (mill-workbooks)"]
  Render -->|"Ordered free fallback chain"| OpenRouter["OpenRouter API"]
```

### Hosting & Trust Boundaries

| Component | Service & Tier | Key Behavior / Constraint |
|---|---|---|
| **Frontend** | Vercel (`rice-mill-steel.vercel.app`) | Next.js 16 App Router. Proxy verifies session on protected routes (`/import`, `/import/:path*`, `/cmr`, `/cmr/:path*`, `/dashboard/*`); redirects to `/login?error=service-unavailable` if Supabase Auth is unreachable. |
| **Backend API** | Render Free (`panduranga-rice-mill-api`) | Dockerized FastAPI. Sleeps after ~15 idle minutes (~20–30s cold wake). **Zero admin/migration credentials** on the server—connects only as `mill_runtime`. |
| **Auth / DB / Storage** | Supabase Free (`ap-southeast-2`) | Auto-pauses after 7 days of inactivity. Auth uses asymmetric JWKS (`SUPABASE_JWKS_URL`). Postgres enforces membership-scoped RLS via `request.jwt.claim.sub`. Private bucket `mill-workbooks` accepts `.xlsx` up to 10 MB. |
| **LLM Provider** | OpenRouter (Free tier) | Used strictly for read-only interpretation in **Ask AI**. Shared free pools intermittently return `429`; handled by an ordered fallback chain + deterministic fallback UI. |

### Route Map

- **Public:** `/` (landing + mobile drawer), `/products` (Products & Availability + clickable WhatsApp/`tel:` rate links), `/contact` (WhatsApp inquiry form; floating FAB removed to avoid mobile overlap).
- **Auth:** `/login`, `/forgot-passcode`, `/reset-passcode`, `/auth/callback`.
- **Private (shared `DashboardShell`):** `/import` (default workbench: `Ledger`, `Trends`, `Insights`, `Ask AI`), `/cmr` (AP Paddy Procurement Portal links, weekly checklist, and plain-English CMR guide), `/dashboard` → `/import`, `/dashboard/reports` → `/import` (legacy UI retired; `public.reports` table preserved), `/dashboard/workspaces` → `/import`.

---

## 2. Low-Level Design (LLD)

### A. Workbook Import Pipeline (`PARSER_VERSION = "c3"`)

```mermaid
sequenceDiagram
  actor U as User
  participant FE as Next.js (/import)
  participant API as FastAPI (/v2/imports)
  participant DB as Postgres (mill_runtime)
  participant ST as Supabase Storage

  U->>FE: Upload .xlsx (<= 10 MB)
  FE->>API: POST /v2/imports (multipart + Bearer JWT)
  API->>DB: Reserve (workspace_id, sha256) as 'staged'
  alt Duplicate committed hash
    DB-->>API: Return existing ImportResult (HTTP 200)
  else New or uploader retrying failed hash
    API->>ST: Upload raw workbook (user JWT)
    Note over API: Parse in memory: ZIP bomb check, <= 50 sheets, Decimal money
    API->>DB: Atomic commit: dataset_versions + source_rows + transactions + 'committed'
    DB-->>API: ImportResult (HTTP 201)
  end
  API-->>FE: ImportSummaryResponse
```

**Parser rules (`backend/app/v2/imports/parser.py`):**
- **Ledger-shaped `Summary` sheets** with valid `(date, description, amount)` headers are parsed normally (no blanket `"summary"` skip).
- **Double-count guards:** `breakup` sheets → excluded per row as `breakdown_reference_sheet`; sheets with both `balance` and `total paid` headers (e.g., `raja paddy`) → excluded per row as `reconciliation_sheet`; `pending|debt|due|balance|stock` sheets → `reference_or_summary_sheet`.
- **Tiered header matching:** `amount`/`amt` takes priority over `advance`/`total paid`; `description`/`descn` takes priority over `party`/`name`. `TOTAL_LABELS` includes `subtotal` and `sub total`; split `Debit`/`Credit` rows with `0.00` are excluded as `zero_amount`.
- **Hybrid formula handling:**
  - Literal arithmetic (`=50*16`) → evaluated via safe AST allowlist in exact `Decimal` (`formula_evaluated`).
  - Cell-reference formulas (`=C2*D2`) → lazy `data_only=True` numeric cache within `0.000001` float epsilon (`formula_cached`).
  - Missing, error, div-by-zero, or unsafe formulas → excluded as `formula_value`.
- **Provenance without schema migration:** `value_source` is derived server-side from preserved `source_rows.raw_cells`. Raw workbook rows are never mutated.

### B. Database & RLS Map (`supabase/migrations/`)

- **`public` schema (all RLS enabled, `mill_runtime` scoped via `request.jwt.claim.sub`):**
  - `workspaces`, `workspace_members` (workspace resolution; `/v2/workspaces` kept for scoping even though UI tab is removed)
  - `imports`, `dataset_versions`, `source_rows`, `transactions` (`DELETE` disabled for `mill_runtime`; `source_rows` preserves excluded rows + reasons)
  - `analysis_runs`, `tool_results`, `findings`, `graph_checkpoints` (30-day pruning for terminal runs)
  - `conversations`, `conversation_messages` (author-owned threads; `mode` in `'chat'`, `'anomalies'`)
- **`chat_graph` schema (pinned `langgraph-checkpoint-postgres` 3.1.2):**
  - `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`
  - Accessed via dedicated autocommit `psycopg` connection using **session pooler port `5432`** (never transaction pooler `6543`). Schema setup never runs at request startup.

### C. API Surface (`/v2/*`, synced via `make gen-api`)

| Method & Path | Purpose |
|---|---|
| `GET /health/live`, `GET /health/ready` | Liveness + DB role (`mill_runtime`) readiness |
| `GET /v2/me` | Authenticated user identity |
| `GET /v2/workspaces`, `GET /v2/workspaces/{id}` | Membership-scoped workspace lookup |
| `POST /v2/imports`, `GET /v2/imports` | Upload/deduplicate `.xlsx`, list paginated imports via a single `LEFT JOIN LATERAL` query |
| `GET /v2/imports/{id}` | Paginated ledger (latest committed `dataset_version`) with optional `q`, `direction`, `sheet`, `category`, `scope`, allowlisted `sort`, `focus_transaction_id`, and `include_summary` (default `true`; skipped on filter/sort/page calls to avoid redundant summary queries). Returns `excluded_summary`, `available_sheets`, `filtered_total`, `operating_totals`, `non_operating_totals`, `yearly_trends`, `monthly_trends`, `category_breakdown`, `date_outlier_years`, `date_outlier_count`, `value_source`, and `cash_flow_scope` |
| `GET /v2/imports/{id}/export.csv` | Filtered CSV download (bounded two-step JSONB hydrate when `scope != "all"`, max 25k rows, formula-injection escaping, `Cache-Control: no-store`, CORS `expose_headers=["Content-Disposition"]`) |
| `POST /v2/imports/{id}/reparse` | Re-download stored `.xlsx` with user JWT and append a new committed `dataset_version` (uploader only; history preserved) |
| `POST /v2/datasets/{version_id}/analysis-runs` | Start or reclaim expired deterministic Insights run (max 3 attempts) |
| `GET /v2/analysis-runs`, `GET /v2/analysis-runs/{id}` | Fetch runs + findings + inline `evidence` transaction previews (including `cash_flow_scope`) |
| `POST /v2/analysis-runs/{id}/cancel` | Cancel active run |
| `GET /v2/conversations?dataset_version_id=...` | List author's threads + `ai_configured` flag (batched 2-query `list_for_version()` using `partition by conversation_id`, memoized lightweight `static_findings()`, lazy-mounted in `/import` on first click of **Ask AI**) |
| `POST /v2/conversations`, `GET /v2/conversations/{id}`, `POST /v2/conversations/{id}/messages` | Create, read, and continue evidence-validated chat threads |

### D. Deterministic Insights Engine (`backend/app/v2/ai/graph.py`)

4-stage LangGraph executed via FastAPI `BackgroundTasks` (max 8 tool calls, 180s lease, checkpointed between stages):
1. `assess_quality` → `get_data_quality`
2. `compute_metrics` → `summarize_cash_flow` across full date span (`_range` allows up to 100 years so year-typo dates never crash)
3. `investigate` → `find_duplicate_candidates` (top 3), `find_unusual_entries` (top 5, `multiplier = 3`), and date-year outlier check (≥ 5 years from median year)
4. `validate_findings` → enforces Pydantic contract, valid metric/source UUIDs, and zero raw digits in prose

The backend enriches each `FindingResponse` with inline `evidence` previews via one workspace-scoped batch SQL query. The frontend groups identical titles into collapsible `<details>` tables and jumps to `Ledger` via `tableLoading` + React-state `highlightedTxId` (no unmount flash).

### E. AI Chat Workflow (`backend/app/v2/ai/chat_graph.py`)

```mermaid
flowchart LR
  Q["User question"] --> Meta["Inject dataset span (min/max date, count)"]
  Meta --> Agent["Agent (OpenRouter fallback chain)"]
  Agent -->|"tool_call"| Tools["8 read-only Decimal tools (MAX_ROWS=25k)"]
  Tools -->|"bounded <= 4KB"| Agent
  Agent -->|"draft answer"| Val["XML <cite> validator (escape bare '&', zero unverified math, mandatory start/end on cash-flow totals)"]
  Val -->|"1st fail"| Agent
  Val -->|"pass"| Out["Verified cited segments"]
  Val -->|"2nd fail"| Abs["Explicit abstention"]
  Agent -->|"all models 429/5xx/empty"| Fb["Deterministic fallback"]
```

- **Read-only tools (`tools.py`):** `get_data_quality`, `summarize_cash_flow`, `summarize_by_period` (`year`/`month`, optional `scope`), `compare_periods`, `breakdown_by_category`, `get_transactions` (supports `query`, `direction`, `category`, `start`, `end`, returning `matching_income`/`matching_expense`/`matching_net`), `find_duplicate_candidates`, `find_unusual_entries`. Backed by a per-turn/per-run `CachingDatasetReader` so repeated tool calls reuse the loaded snapshot (`MAX_ROWS = 25,000`).
- **Budget & retry discipline (`chat_graph.py`):** `MAX_MODEL_CALLS = 5`, `MAX_TOOL_CALLS = 8`. Validation retry forces `tool_choice="none"`, Call 4 forces `tool_choice="none"` synthesis once evidence exists (reserving Call 5 for retry), and tool-call budget overflow synthesizes from gathered evidence before abstaining with an explicit logged reason.
- **OpenRouter ordered fallback chain (`openrouter.py`, `max_tokens = 2000`, 15s timeout):** `OPENROUTER_MODEL` (default `prime-intellect/intellect-4:free`) → `particle-ai/particle-1:free` → `z-ai/glm-5.3:free` → `google/gemma-4-31b-it:free` → `nvidia/nemotron-3.5-lightning:free` → `openrouter/free`. Uses a thread-safe 60s `RATE_LIMIT_COOLDOWN_SECONDS` skip for `429`ed models, strips tools/falls back to `tool_choice="auto"` on provider `400` `tool_choice` rejections, fails fast on `401`/`403`, and logs only `model`, HTTP `status`, and fixed `reason`.
- **Safety boundary:** `_bounded_result()` trims oversized tool arrays without mutating during iteration; `citations.py` rejects any digit, number word, float, quote, backtick, forbidden XML, forged ref, or mismatched scalar outside `<cite>`.

---

## 3. Non-Negotiable Invariants & Decision Guide

| If you are touching… | Must preserve | Record in |
|---|---|---|
| Money calculations / totals | `Decimal` on backend, `BigInt` paise on frontend—never floats | `docs/tasks/<feature>.md` |
| Auth, RLS, pooler, hosting | `mill_runtime` only, port `5432`, membership-scoped RLS, no startup DDL | `docs/decisions.md` (append-only) |
| Workbook parsing / formulas | Never mutate raw `source_rows`; keep double-count guards explicit | `docs/decisions.md` if policy changes |
| FastAPI routes or schemas | Run `make gen-api` and keep `make check` green | PR description + `docs/tasks/<feature>.md` |
| AI prompts / tools / citation | Read-only tools only; never log keys, prompts, or raw workbook rows | `docs/tasks/<feature>.md` |
| Legacy reports DB table | Keep `public.reports` intact (UI redirects to `/import`) | — |

### Known Limits & Upgrade Levers

- **Free-tier limits:** Render sleeps (15 min idle), Supabase pauses (7 days idle), OpenRouter free pools hit `429` under burst load. A one-time \$5–\$10 OpenRouter credit raises daily caps and unlocks dedicated low-cost models (e.g., `inclusionai/ling-3.1-flash`).
- **Parser & analysis bounds:** 10 MB compressed `.xlsx`, 100 MB expanded, 50 sheets, 100k populated rows, 25k transactions per analysis snapshot.
- **Same-hash idempotency & versioned re-parse:** Re-uploading an unmodified committed `.xlsx` returns the existing import record; clicking **Re-parse** (`POST /v2/imports/{id}/reparse`) appends a new committed `dataset_version` (`version_number + 1`) while `_summary()`, `detail()`, and `export.csv` scope strictly to the latest committed version.
- **Operating vs. non-operating classification (`backend/app/v2/imports/classification.py`):** pure deterministic keyword rule (`BG`, `bank guarantee`, `loan`, `gold loan`, `EMI`, `transfer`/`transferred`, `bank transfer`, `fixed deposit`, `deposit`, `FD`, `RD`, `chitti`/`chit`, `Axis Bank`, `SBI`, `HDFC`, `ICICI`) applied at read time without mutating stored `transactions` or `source_rows`.
- **Single-workspace UI:** Backend enforces `workspace_members` RLS while the UI omits workspace switching for simplicity.
