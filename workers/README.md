# Workers

Track B (Allen). One Fargate task per scan. Each image copies `core/ush_core`,
so the Docker build context is the repository root.

```bash
docker build -f workers/sast/Dockerfile -t ush-sast .
docker build -f workers/pentest/Dockerfile -t ush-pentest .
```

| Directory | Scanner | Task |
|---|---|---|
| [sast](sast/README.md) | Course scanner pending D12; lifecycle wrapper in progress | B1 |
| [pentest](pentest/README.md) | ZAP against an owned API | B2 |
| [fake](fake/README.md) | Canned report, crash or hang (Rohit) | A4, A7 |

Both write the raw report envelope from `docs/CONTRACTS.md` and run as non-root
with writes only under `/scratch`. They analyze uploaded code. They do not
execute it.
