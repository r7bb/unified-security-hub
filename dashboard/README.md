# Dashboard

Next.js console for Unified Security Hub. It talks to the FastAPI routes in
`docs/CONTRACTS.md` C6. The browser calls `/bff`. The server adds `X-API-Key`.

| Path | Role |
|---|---|
| `app/(console)/` | Scans, Findings, Targets |
| `features/` | Screen logic and TanStack Query calls |
| `components/ui/` | shadcn primitives |
| `lib/api/client.ts` | The only browser client |
| `stores/selection.ts` | Selected project and branch |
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
