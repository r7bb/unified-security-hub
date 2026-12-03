# Dashboard

Next.js console for Unified Security Hub. It talks to the FastAPI routes in
`docs/CONTRACTS.md` C6. The browser calls `/bff`. The server adds `X-API-Key`.

| Path | Role |
|---|---|
| `app/(console)/` | Scans, Findings, Targets |
| `features/` | Screen logic and TanStack Query calls |
| `components/ui/` | shadcn primitives |
| `lib/api/client.ts` | The only browser client |
| `stores/selection.ts` | Selected project and branch, plus the requester name and recent projects and branches (all kept in the browser; the dropdowns prefer the API's `/projects` list and use this history only when it is unavailable) |
| `app/bff/` | Session check, then FastAPI |

```bash
cp .env.example .env.local
npm install
npm run dev
```

Set `DASHBOARD_PASSWORD` and `SESSION_SECRET` in `.env.local`. Sign in at
`/login`. `API_BASE_URL` defaults to `http://127.0.0.1:8000`.

Rules for this directory are in `AGENTS.md` here and the Console section of
the repository `AGENTS.md`.

## Security regression checks

Use Node 22 or newer. After installing dependencies, run:

```bash
npm run typecheck
npm run lint
npm run build
npm test
```

The tests use Node's built-in runner and the existing TypeScript compiler; no
new dependency is needed. Route tests start a local production Next.js server
with fixture credentials and an unavailable local API. They check sign-in
throttling, cookie flags, Origin checks, session rejection, BFF traversal and
upstream failures. Build first so the route tests exercise the current code.

Production ingress must come through the single ALB, with its default
`X-Forwarded-For` append mode. `clientAddress` uses the final address appended
by that ALB, ignoring client-supplied prefixes. The service security group must
continue to restrict ingress to the ALB. A new proxy in that path requires a
review of the trusted hop. Local compose ports stay bound to loopback.

The eight-failure, ten-minute sign-in limit is per process and resets when the
process restarts. Multiple replicas would need a shared limiter.
