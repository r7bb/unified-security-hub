# SAST worker

Owner: Allen, task B1. Semgrep and Gitleaks on a source zip. No internet egress
at scan time, so rule packs are baked into `rules/` and tool versions are pinned
in the image.

```bash
docker build -f workers/sast/Dockerfile -t ush-sast .
```

The image user is uid 10001 (`scanner`). `HOME` and scratch writes use
`/scratch`. The entrypoint must emit the raw report envelope, including an
error envelope on a handled failure.
