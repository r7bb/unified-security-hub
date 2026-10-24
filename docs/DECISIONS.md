# Decisions

Short record of choices and open questions. Add new ones at the bottom with the next number.

**D1 Learner Lab constraints.** Region us-east-1. We cannot create IAM roles, so every service uses `LabRole` and EC2 uses `LabInstanceProfile`. Sessions expire, so run `make destroy` when done and redeploy with Terraform.

**D2 What fails a PR.** HIGH or CRITICAL findings whose status is NEW or REGRESSED. A fixed issue coming back counts as newly introduced by that PR. OPEN and SUPPRESSED never fail the gate.

**D3 Lifecycle baseline.** Compare against the latest state of the same project and branch. If the branch has no history (first scan of a new PR branch), use the PR base branch, so old debt on main does not fail a fresh PR.

**D4 SAST egress.** Goal: no internet for SAST tasks. Phase 1 (now): default VPC public subnets, security group allows only outbound 443 (needed for ECR, S3, Logs without NAT). Phase 2 (A9): private subnets with an S3 gateway endpoint (free) and ECR api, ECR dkr and CloudWatch Logs interface endpoints (small hourly cost, so create them only for demo sessions). GitHub code is fetched by the webhook Lambda (D18), never by workers. **Open:** confirm interface endpoints are allowed in Learner Lab.

**D5 HTTP on the ALB.** Learner Lab gives us no domain, so no ACM certificate. HTTP for development; mention in the report that production uses an HTTPS listener with ACM. **Open:** try a self signed cert imported into ACM for the demo.

**D6 Auth.** MVP uses one shared API key stored in SSM and sent as `X-API-Key`. Cognito is out of scope unless time allows.

**D7 Worker crashes.** Workers always write an error envelope on handled failures. Crashes, OOM kills and timeouts write nothing, so the job would hang in RUNNING. **Open:** EventBridge rule on ECS Task State Change (STOPPED, exit code not 0) to a small Lambda or the processor that marks the scan FAILED (task A7).

**D8 Concurrency cap.** The dispatcher defers a job by resending it with a delay and a counter instead of failing the SQS message, so the 3 receive attempts before the DLQ are reserved for real errors.

**D9 SAST fingerprint ignores line numbers.** Rule plus file plus normalized snippet hash. Moving code does not create a new finding; editing the flagged line does.

**D10 Secrets.** Webhook secret, GitHub token and API key live in SSM Parameter Store, written by `scripts/create_secrets.sh`, never in Terraform state or the repo.

**D11 Gitleaks output.** The parser drops the secret and match text. Only rule, file and line are stored.

**D12 Course scanners.** The course brief and our proposal (slides 2 and 3) say the workers run the course provided `sast/` and `pentest/` scanners. Semgrep, Gitleaks and ZAP are context only. The pipeline does not care which tool runs, as long as the worker writes a C3 envelope whose `tool` has a parser in `normalize.PARSERS`. **Open:** get the course `sast/` and `pentest/` code, learn its output format, and add a parser and test for each (B1, B2). The supported tool list in CONTRACTS C3 changes when that lands.

**D13 Private practice target.** The course brief says the vulnerable API (Juice Shop) must stay private to our VPC and never be exposed publicly. `validate_target_url` blocks every non public address unless `allow_private` is set, which is right for customer targets but also blocks a private Juice Shop. **Open:** proposed fix is a config allowlist of our own VPC CIDR that `validate_target_url` accepts, while link local and metadata addresses stay blocked, plus pentest worker egress limited to that CIDR during the demo. Tests come first, since `targets.py` is a hard rule file. Needs agreement from both of us because it touches B2.

**D14 Console.** The dashboard is a Next.js app in `dashboard/`, next to the API (one ECS task since D18, an EC2 instance before). The ALB sends `/api/*`, `/webhooks/*`, and `/health` to port 8000 and every other path to port 3000. The browser holds an httpOnly session cookie. The Next server adds `X-API-Key` when it calls FastAPI. DynamoDB stays the system of record. Local UI uses `deploy/compose/compose.yaml`.
