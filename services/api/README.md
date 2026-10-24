# API

FastAPI app on ECS Fargate behind the ALB, in one task with the console (D18). It accepts scan requests,
presigned uploads and registered targets. GitHub webhooks go to `services/webhook/` (D18).

AWS access goes through `app/store.py`. Secrets come from SSM at runtime
(`app/config.py`). Every `/api` route needs `X-API-Key` and fails closed with 503 when no key is
configured; a local run can set `API_KEY` instead of `API_KEY_PARAM`.

Terraform creates this instance only when `enable_api` is true. Leave that
false while the queue and workers are still coming up.

`scripts/push_images.sh` builds it from the repo root:

```bash
docker build -f services/api/Dockerfile -t ush-api .
```

Routes live in `app/routers/`. `app/store.py` is the only module that calls AWS.
`app/main.py` mounts the routers and stays the uvicorn target (`app.main:app`).
