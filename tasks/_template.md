# <Feature name>

- **Status:** `DRAFT` | `APPROVED` | `IN_PROGRESS` | `COMPLETE`
- **Branch / PR:** `<branch-name>`
- **Owner sign-off:** pending

## Goal & non-goals
- **Goal:** <1–2 sentences on user value>
- **Non-goals:** <what this deliberately excludes>

## Acceptance criteria
- [ ] <observable user behavior>
- [ ] <edge case / error state>

## Contract & safety impact
- **DB migration:** none | `supabase/migrations/<timestamp>_<name>.sql` (additive, `mill_runtime` grants + RLS)
- **API routes / schemas:** none | <routes; run `make gen-api`>
- **Env vars:** none | <keys added to `.env.example` / `render.yaml`>
- **Security / money checks:** <RLS, `Decimal`, secret handling, or N/A>

## Tasks
- [ ] Backend / migration slice + focused synthetic tests
- [ ] Frontend slice using generated API client
- [ ] Run `make check` and confirm CI green
- [ ] Manual smoke test with synthetic data (then delete fixtures)

## Release notes / open follow-ups
- <deployment order, verified commit/URLs, or link to follow-up issues>
