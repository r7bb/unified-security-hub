# Terraform

Learner Lab stack for `us-east-1`. Apply and destroy with the Makefile targets,
which always `chdir` here. Local state stays in this directory and is gitignored.
Copy `terraform.tfvars.example` to `terraform.tfvars` for a real apply.

| File | Resources |
|---|---|
| `versions.tf` | Terraform and AWS provider |
| `variables.tf` | Region, name prefix, alert email, concurrency, `enable_api` |
| `main.tf` | Caller identity, `LabRole`, default VPC, name locals |
| `storage.tf` | S3 uploads and reports, DynamoDB tables |
| `messaging.tf` | SQS, dead-letter queue, SNS |
| `lambda.tf` | Dispatcher and processor, zipped from `build/` |
| `reaper.tf` | Reaper Lambda and its EventBridge rules (D16) |
| `webhook.tf` | GitHub webhook Lambda and its ALB target (D18) |
| `ecs.tf` | Cluster, task definitions, SAST and Pentest security groups |
| `api.tf` | ALB and the API and console ECS service on its own cluster, created only when `enable_api` is true |
| `outputs.tf` | Bucket, queue URL, table names, and parameter names |

Lambda zips must exist before plan or apply. `make plan` and `make apply` run
`scripts/build_lambdas.sh` first. CI does the same, then `fmt -check`,
`init -backend=false`, and `validate`.

IAM: reference `data.aws_iam_role.lab`. Do not declare a new role or policy.
`enable_api` defaults to false so a pipeline-only apply does not start the
load balancer or the API and console service.
