# Services

Track A (Rohit). These processes call AWS. Shared logic stays in `core/ush_core`.

| Directory | Runtime | Deploy |
|---|---|---|
| [api](api/README.md) | FastAPI on ECS Fargate behind the ALB, next to the console | Image from `services/api/Dockerfile`, only when `enable_api` is true |
| [dispatcher](dispatcher/README.md) | Lambda | Zip built by `scripts/build_lambdas.sh` |
| [processor](processor/README.md) | Lambda | Zip built by `scripts/build_lambdas.sh` |
| [reaper](reaper/README.md) | Lambda on ECS stop events and a 5 minute schedule | Zip built by `scripts/build_lambdas.sh` |
| [webhook](webhook/README.md) | Lambda behind the ALB at `/webhooks/*` | Zip built by `scripts/build_lambdas.sh` |

Lambda handlers use boto3 and the standard library so the zip stays small.
The build copies `core/ush_core` in beside each handler.
