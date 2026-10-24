# Dashboard rules

These rules add to the repository `AGENTS.md`. Read both before editing this
directory.

- `app/(console)` pages render one feature component. Data fetching lives in
  `features/*/`. shadcn primitives live in `components/ui`.
- Browser calls go through `lib/api/client.ts` to `/bff`. Do not call FastAPI
  from a page, and do not put `API_KEY` in a `NEXT_PUBLIC_` variable.
- TanStack Query holds scans, findings, and targets. Zustand holds only the
  selected project and branch.
- The sign-in cookie is httpOnly. `middleware.ts` and the BFF both check it.
- Keep `/api` for FastAPI. Console routes use `/login`, `/bff`, and `/healthz`.
- Build the image from this directory: `docker build -f dashboard/Dockerfile dashboard`.

```tsx
// BAD: the page fetches and the key can leak
const jobs = await fetch(process.env.NEXT_PUBLIC_API_URL + "/api/scans");

// GOOD: the feature uses the shared client
const jobs = useQuery({ queryKey: ["scans", project, branch], queryFn: () => hub<Job[]>(path) });
```
