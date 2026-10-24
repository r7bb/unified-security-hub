# API

FastAPI app for the EC2 instance behind the ALB. It accepts scan requests,
presigned uploads, registered targets, and the GitHub webhook.

AWS access goes through `app/store.py`. Secrets come from SSM at runtime
(`app/config.py`). Every `/api` route needs `X-API-Key` and fails closed with 503 when no key is
configured; a local run can set `API_KEY` instead of `API_KEY_PARAM`. The webhook check uses `ush_core.webhook`.

Terraform creates this instance only when `enable_api` is true. Leave that
false while the queue and workers are still coming up.

`scripts/push_images.sh` builds it from the repo root:

```bash
docker build -f services/api/Dockerfile -t ush-api .
```

Routes live in `app/routers/`. `app/store.py` is the only module that calls AWS.
`app/main.py` mounts the routers and stays the uvicorn target (`app.main:app`).
