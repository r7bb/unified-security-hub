# Local console and API

Runs the Next.js console and the FastAPI process together. The scan pipeline
still deploys with Terraform. This file does not start SQS, Fargate, or DynamoDB.

From the repository root, with AWS settings in `.env` and console settings in
the environment:

```bash
export API_KEY=... DASHBOARD_PASSWORD=... SESSION_SECRET=...
docker compose -f deploy/compose/compose.yaml up --build
```

The console listens on 127.0.0.1:3000. FastAPI listens on 127.0.0.1:8000. The console server calls
the API at `http://api:8000` and adds `X-API-Key`. The browser never sees that key.

Sign in at <http://localhost:3000/login> with `DASHBOARD_PASSWORD`.
