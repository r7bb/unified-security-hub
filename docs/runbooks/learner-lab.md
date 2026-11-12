# Learner Lab deploy

Region `us-east-1`. The lab account cannot create IAM roles. Terraform uses the
existing `LabRole` and `LabInstanceProfile`. Credentials expire every few hours.
Refresh them from the lab page when AWS calls start failing. Credits are limited:
leave `enable_api = false` until the API deploy task, and run `make destroy`
before the session ends.

## Before apply

1. Start the Learner Lab and confirm `aws sts get-caller-identity`.
2. The first time in this AWS account, run `make state`. It creates the
   Terraform state bucket `ush-tfstate-<account id>` (versioned, encrypted,
   public access blocked) outside the main stack, so `make destroy` keeps it.
   Running it again is harmless. Every `make plan`, `apply` and `destroy` runs
   `make init` first, which points Terraform at that bucket. Locking uses an S3
   lock file, so two people running `plan` at once wait for each other.
3. Copy `infra/terraform/terraform.tfvars.example` to
   `infra/terraform/terraform.tfvars`. That file is gitignored.
4. Set `alert_email` if this session should send SNS mail. Confirm the
   subscription email after apply.
5. `make secrets` writes the webhook secret, API key, and GitHub token to SSM
   (`/ush/webhook_secret`, `/ush/api_key`, `/ush/github_token`).

## Apply and images

```bash
make build     # zips dispatcher and processor into build/
make plan
make apply     # pipeline only while enable_api is false
make images    # ECR images for sast, pentest, and api
```

`make plan` and `make apply` run `build` first. CI validates Terraform with
`init -backend=false` and does not apply. When `enable_api` is true, one ECS
Fargate task runs the API on port 8000 and the Next.js console on port 3000
(D18). ECS starts a new task if it stops. The console's secrets come from SSM
through the task definition, so run `make secrets` before the first apply with
`enable_api = true`; otherwise the apply waits for a task that cannot start and
fails.
`make secrets` must already have written `/ush/dashboard_password` and
`/ush/session_secret`. `make images` pushes the `web` image with the others.

Scanner images build from the repository root:

```bash
docker build -f workers/sast/Dockerfile -t ush-sast .
docker build -f workers/pentest/Dockerfile -t ush-pentest .
```

## Private workers (demo and test sessions)

`enable_private_workers = true` in `terraform.tfvars` moves the scan workers
into a private subnet with no internet route (D15). They reach ECR, S3 and
CloudWatch Logs through VPC endpoints. The three interface endpoints cost about
0.03 USD per hour together, roughly 22 USD a month if left on, so turn the flag
on for the session that needs it and `make destroy` afterwards. The S3 gateway
endpoint is free and always present. If Learner Lab refuses to create an
interface endpoint, set the flag back to false; everything else still works.

To check it: in the VPC console the `ush_private` route table has no
`0.0.0.0/0` route, and a SAST scan with the flag on still completes (its image
pull, logs and report all go through the endpoints). The S3 endpoint only
allows our artifacts bucket and ECR's layer bucket.

A private pentest still needs D13 settled: `validate_target_url` blocks private
addresses, so it has no valid target until the VPC allowlist lands with tests.

## Load test (A8)

With the API live (`enable_api = true`) and the fake or real SAST image
pushed:

```bash
make load URL=$(terraform -chdir=infra/terraform output -raw dashboard_url)
```

It submits 20 scans at once through the dashboard's API flow (create, upload,
start), then polls each until it ends. It passes when the p95 latency of the
burst (create and start calls) is 300 ms or less, no call errors, no job is
still unfinished after 15 minutes, and at least 95 percent complete. Poll
latency is printed but does not decide the result.
The jobs land in a `load/...` project. The key comes from `USH_API_KEY` or SSM.

## Fake worker end to end (A4) and reaper checks (A7)

```bash
scripts/push_images.sh fake        # the fake worker becomes ush/sast:latest
```

Then start a SAST scan (dashboard, or the API with curl) and watch it with
`scripts/trace_job.sh <job id>`: it should go `QUEUED`, `RUNNING`, `COMPLETED`
within a minute of submitting (A4). For A7, push `FAKE_MODE=crash` and then
`FAKE_MODE=hang` builds and confirm each scan ends `FAILED` with an alert email;
for the image that cannot be pulled, set `image_tag` to a tag that does not
exist and apply. Finish with `scripts/push_images.sh sast` to put the real
scanner back.

## Juice Shop practice target (B2, D23)

For a pentest session, set `enable_private_workers = true` and
`enable_juice_shop = true`, apply, and push the target images:

```bash
scripts/push_images.sh juice juice-proof pentest
```

This runs two small private tasks, about 0.04 USD an hour on top of the
endpoints: Juice Shop with no task role, and the verification facade, which
finds it at `juice-shop.ush.internal`. Register the facade task's private IP
(`http://<ip>:3000`) through `/api/targets`, write the returned token to
`targets/juice-shop-verification.txt` in the artifacts bucket, then verify the
target. Push the images right after the apply that creates their ECR repos;
the tasks retry until the images exist. Juice Shop has no TCP path out of the
VPC, but DNS lookups through the VPC resolver still work. If Learner Lab
refuses the Cloud Map namespace, the facade cannot find
Juice Shop; say so in the log and we will fall back to a fixed address.

## Smoke test the processor (A3)

After `make apply`, `make smoke` creates two jobs on a fresh `smoke/...`
project, uploads the Semgrep sample as each job's report, and waits for the
processor. It passes when both jobs end `COMPLETED` with findings rows and a
SARIF file, and the second run reports zero NEW findings. The first run finds
a new high severity issue, so expect one alert email per run. The `smoke/...`
jobs, findings, reports and SARIF files stay behind so you can look at them;
they show up in job listings with requester `smoke`.

## Tracing a scan

Every alarm emails the SNS topic (set `alert_email`): the dead letter queue,
a scan waiting over 10 minutes in the queue, errors in any Lambda, scans the
reaper ended or found stuck, and 5xx from the load balancer. To follow one job:

```bash
scripts/trace_job.sh <job id> [hours]
```

It prints the job item, its ECS tasks with stop reasons and exit codes, its
S3 objects, and every log line that names the job across the webhook,
dispatcher, workers, reaper, processor and API. ECS keeps stopped tasks for
about an hour, so run it soon after a failure for the stop reason; the logs
last 14 days.

## After the session

```bash
make destroy
```

The state bucket survives `make destroy` on purpose. Each Learner Lab account
is its own AWS account, so each of us has a separate bucket and a separate
stack; the shared demo stack lives in Rohit's account (D19). A lab reset deletes
the bucket along with everything else, which is fine because the stack is gone
too. If you ever applied with local state, run
`terraform -chdir=infra/terraform init -migrate-state` once after `make state`.

Stop there. A NAT gateway, interface VPC endpoints, or a larger instance adds
fixed hourly cost. Record that choice in `docs/DECISIONS.md` before adding it.
The built design costs about 0.06 USD per session hour with the API on, and
about 49 USD a month if left running; see `docs/COST.md`.
