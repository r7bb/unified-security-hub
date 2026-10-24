# Learner Lab deploy

Region `us-east-1`. The lab account cannot create IAM roles. Terraform uses the
existing `LabRole` and `LabInstanceProfile`. Credentials expire every few hours.
Refresh them from the lab page when AWS calls start failing. Credits are limited:
leave `enable_api = false` until the API deploy task, and run `make destroy`
before the session ends.

## Before apply

1. Start the Learner Lab and confirm `aws sts get-caller-identity`.
2. Copy `infra/terraform/terraform.tfvars.example` to
   `infra/terraform/terraform.tfvars`. That file is gitignored.
3. Set `alert_email` if this session should send SNS mail. Confirm the
   subscription email after apply.
4. `make secrets` writes the webhook secret, API key, and GitHub token to SSM
   (`/ush/webhook_secret`, `/ush/api_key`, `/ush/github_token`).

## Apply and images

```bash
make build     # zips dispatcher and processor into build/
make plan
make apply     # pipeline only while enable_api is false
make images    # ECR images for sast, pentest, and api
```

`make plan` and `make apply` run `build` first. CI validates Terraform with
`init -backend=false` and does not apply. When `enable_api` is true, the same
instance runs the API on port 8000 and the Next.js console on port 3000.
`make secrets` must already have written `/ush/dashboard_password` and
`/ush/session_secret`. `make images` pushes the `web` image with the others.

Scanner images build from the repository root:

```bash
docker build -f workers/sast/Dockerfile -t ush-sast .
docker build -f workers/pentest/Dockerfile -t ush-pentest .
```

## After the session

```bash
make destroy
```

Stop there. A NAT gateway, interface VPC endpoints, or a larger instance adds
fixed hourly cost. Record that choice in `docs/DECISIONS.md` before adding it.
The cost shape in the proposal is about $35 per month, almost all of it the
`t3.small` and the load balancer.
