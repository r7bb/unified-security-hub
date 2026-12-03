# Architecture

The design we build toward, and our answers to the professor's review of the proposal slides (2026-10-24). Each answer points to a numbered decision in [DECISIONS.md](DECISIONS.md) and a task in [PROGRESS.md](PROGRESS.md).

**Status: agreed and built.** D15 to D21 were agreed by both of us (PR #29, 2026-11-22) and run on AWS; the table in [DECISIONS.md](DECISIONS.md) lists the evidence for each. A fresh rebuild from an empty account on 2026-12-03 passed the end-to-end checks in the [PROGRESS.md](PROGRESS.md) log. Two later changes sit outside the diagram below: Juice Shop and its verification facade run as two private tasks found by IP (D23, D26), and starting a scan no longer checks the zip, the worker does (D27).

## One design, from both reflections

Both reflections added a VPC with public and private subnets, security groups, endpoints, a split of the console from the API, and Terraform with shared state. They differed in three places. The proposal:

| Question | Rohit's reflection | Allen's reflection | Proposed |
|---|---|---|---|
| Where does the pentest worker run? | Public subnet | Private subnet | **Private.** Our only pentest target is the Juice Shop we host inside the VPC (D13), so the worker needs no internet. Scanning a registered public target is a stretch goal; it would then get its own security group with egress to that target only. |
| Where does the GitHub webhook run? | Lambda | On the API host | **Lambda behind the ALB.** PR gating then keeps working when the API is down, and an ALB to Lambda target adds no fixed cost (D18). |
| Where do the API and console run? | API on ECS | API and console split, one host | **Both on one ECS Fargate service, two containers.** Allen's split stays (separate containers, ALB path rules, D14). ECS replaces a failed task by itself, and deploys become a new image instead of EC2 user data (D18). |

## Diagram for slide 3

```mermaid
flowchart LR
  gh[GitHub PR] -->|webhook| alb
  user[Browser] -->|HTTP| alb
  subgraph vpc[VPC 10.20.0.0/16 in us-east-1, two AZs]
    subgraph pub[Public subnets]
      alb[ALB]
      svc[ECS service: console :3000 + API :8000<br/>SG: inbound from ALB only]
    end
    subgraph priv[Private subnets, no route to the internet]
      sast[SAST task<br/>SG: egress to endpoints only]
      pen[Pentest task<br/>SG: egress to Juice Shop and endpoints]
      juice[Juice Shop]
      vpce[Interface endpoints:<br/>ECR api, ECR dkr, Logs]
    end
    s3gw[S3 gateway endpoint]
  end
  alb -->|/webhooks/*| hook[Webhook Lambda]
  alb -->|default| svc
  hook --> sqs[SQS + DLQ]
  svc --> sqs
  sqs --> disp[Dispatcher Lambda]
  disp -->|RunTask| sast & pen
  pen --> juice
  sast & pen --> vpce
  sast & pen --> s3gw --> s3[(S3 reports)]
  s3 -->|ObjectCreated| proc[Processor Lambda]
  proc --> ddb[(DynamoDB)] & sns[SNS email] & ghs[GitHub status]
  ecs[ECS task STOPPED events<br/>+ 5 min schedule] --> reaper[Reaper Lambda] -->|error report| s3
```

The Lambdas stay outside the VPC. They only call AWS APIs and GitHub, so keeping them out avoids a NAT gateway.

## Think through before you build

### What ends an in progress job if Fargate fails?

SQS only covers the dispatcher. A message is deleted once `RunTask` succeeds, so the three receives and the dead letter queue protect against `RunTask` errors, not against a scan that dies later. After that, the jobs table is the source of truth, and every scan must reach `COMPLETED` or `FAILED` (D16):

```text
QUEUED ──claim──> STARTING ──task ARN saved──> RUNNING ──> COMPLETED
                      │                           │
                      └──────────────┬────────────┘
                                     └──> FAILED   (terminal states never change)
```

| What goes wrong | How we notice | Who reports it |
|---|---|---|
| Scanner raises a handled error | Worker writes an error envelope | Processor (exists today) |
| Crash, out of memory (exit 137), non zero exit, image pull failure, task never starts | ECS Task State Change `STOPPED` event through EventBridge, no report in S3 | **Reaper Lambda** (A7) writes an error report |
| Exit 0 without a report | Same `STOPPED` event, report key missing in S3 | Reaper writes an error report |
| Scan hangs | Worker time box (`SCAN_TIMEOUT_SECONDS`, SAST 10 min, pentest 30 min), then a reaper sweep every 5 minutes for tasks past the limit plus 5 minutes | Reaper writes an error report, then calls `StopTask` |
| `RunTask` keeps failing | Three receives, then the dead letter queue and its alarm | SQS; the sweep also reports scans stuck in `STARTING` |
| PR source download fails or hangs | The webhook's fetch, or the sweep for jobs stuck in `FETCHING_SOURCE` | Webhook or reaper writes an error report |

The reaper never writes job state. It writes the missing report as an error envelope, only if no report exists (an S3 conditional write), and the processor fails the scan through its normal path. So the processor is the one writer of outcomes, alerts and the PR status, and every outcome write is conditional on the scan not being finished yet. A report that arrives after the scan finished is logged and ignored.

**Could one job start two scan tasks?** Today, yes, and that's a bug we found while answering this (A11):

* SQS standard queues deliver at least once. Two copies can both read `QUEUED` and both call `RunTask`, because `dispatch()` checks status, launches, and only then writes `RUNNING`.
* If the Lambda dies after `RunTask` but before the update, the message comes back and launches again.

The fix (D17) has three parts:

* Claim each scan with a conditional update from `QUEUED` to `STARTING` before calling `RunTask`, so only one delivery wins.
* Pass `clientToken = "{job_id}:{scan_type}"` to `RunTask`, so a retry returns the same task.
* Cap dispatcher concurrency on the event source mapping.

### Where do workers live, and how do they reach AWS?

Today they run in the default VPC's public subnets with a public IP, and reach ECR, S3 and CloudWatch Logs over the internet on port 443 (D4 phase 1). The target (D15):

* Workers run in private subnets whose route tables have no internet route.
* A Fargate task in a private subnet needs these endpoints:
  * ECR API and ECR Docker endpoints, to pull the image.
  * The S3 gateway endpoint, for image layers and for writing the report.
  * A CloudWatch Logs endpoint, for the awslogs driver.
* Workers never call DynamoDB, SQS or SSM. The processor does that work outside the VPC, so three interface endpoints are enough.
* Security groups:
  * SAST egress goes only to the endpoint security group and the S3 prefix list.
  * Pentest egress goes only to the Juice Shop security group, the endpoint security group and the S3 prefix list.

### What would endpoints or NAT cost?

These are approximate `us-east-1` list prices; check the AWS pricing pages before quoting them.

| Option | Hourly | Per month (730 h) | Notes |
|---|---|---|---|
| S3 gateway endpoint | free | 0 | Also free for DynamoDB |
| One interface endpoint, one AZ | about 0.01 USD | about 7.30 USD | Plus about 0.01 USD per GB |
| Our three interface endpoints, one AZ | about 0.03 USD | **about 22 USD** | Two AZs double it |
| NAT gateway, one AZ | about 0.045 USD | **about 33 USD** | Plus about 0.045 USD per GB; it also gives SAST the internet access we want to remove |

Running full time, either option alone uses most of our 35 USD per month target. So:

* Endpoints are created only when `enable_private_workers = true`, for demo and test sessions, and destroyed after.
* Workers use one AZ.
* We never create a NAT gateway.

Without the flag, workers keep today's public subnet setup at no fixed cost.

### Can scans finish if the API host is down?

Scans already in the pipeline do. After a job is queued, its path is SQS, the dispatcher Lambda, a Fargate task, S3, the processor Lambda, then DynamoDB, the GitHub status and SNS. None of those touch the API host.

What stops today:

* The dashboard.
* New uploads and scans, and target registration.
* GitHub webhooks. GitHub does not retry a failed delivery on its own, so a PR opened during the outage is never scanned unless someone redelivers it.
* Any PR source zip still being downloaded in the background. That job is left in `FETCHING_SOURCE`.

With D18:

* The webhook moves to a Lambda behind the ALB, so PR gating needs no API host.
* The API and console run as an ECS service that ECS restarts.
* The sweep also fails jobs stuck in `FETCHING_SOURCE`.

### What are the DynamoDB tables and keys?

All three use on demand capacity. Full field list in [CONTRACTS.md](CONTRACTS.md) C4.

| Table | Partition key | Sort key | Indexes | Main reads |
|---|---|---|---|---|
| `ush_jobs` | `job_id` | | `by_project_branch` (`project_branch`, `created_at`) | Job detail, job history per branch, reaper sweep (filtered table scan) |
| `ush_findings` | `project_branch` (`"{project}#{branch}"`) | `fingerprint` | | Current state of every finding on a branch, lifecycle diff, suppress |
| `ush_targets` | `target_id` | | | Target lookup and ownership verification |

The reaper's sweep scans the jobs table with a filter on unfinished statuses every 5 minutes. At our size that costs almost nothing and needs no extra index; a sparse index on in flight scans is the upgrade if the table grows.

## Worth considering as you build

### How does the dashboard learn a job's status?

It polls `GET /api/scans/{job_id}` with TanStack Query (D20):

* **Rate:** every 3 s while the job is in flight, slowing to 10 s after 2 minutes and 30 s after 10 minutes. Polling stops at `COMPLETED` or `FAILED`.
* **Hidden tab:** polling pauses and resumes on focus.
* **Closing the tab:** changes nothing. The job lives in DynamoDB and never depends on the browser. The PR status and the SNS email still arrive, and reopening the page reloads the current state.
* **Long pentests:** the page shows each scan's status and elapsed time against its time box.
* **Cost:** each poll is one DynamoDB read. Push over WebSockets would mean API Gateway and connection state for little gain.

### How would we trace a scan that never finished?

`job_id` is the one shared ID (D21). It's already in the SQS message, the task environment, the S3 keys and the processor's lookups. To close the gaps:

* **Logs:** every log line about a job contains its job ID (a UUID), so one CloudWatch Logs Insights search across the log groups shows the whole path.
* **Task tags:** tasks get a `job_id` tag. Today `startedBy` is cut to 36 characters, which drops the end of the job ID.
* **Trace script:** `scripts/trace_job.sh JOB_ID` prints the job item, each task's stop reason and exit code, the S3 objects, and the log lines.
* **Alarms, all to the SNS topic:**
  * dead letter queue not empty (exists)
  * oldest queue message older than 10 minutes
  * errors in the dispatcher, processor or reaper Lambda
  * scans the reaper failed
  * scans the sweep found stuck
  * API 5xx responses on the ALB (any from the API or console; more than five of the load balancer's own 503s in 5 minutes)

## Additional questions

### Scope: what comes first?

1. **Shared Terraform state and first deploy** (A10, A2). Everything else needs a working stack both of us can use.
2. **The pipeline end to end with a fake worker** (A3, A4). This proves the path all the questions above are about.
3. **Every scan reaches an end state** (A11, A7), before real scanners, so every later test ends in `COMPLETED` or `FAILED`.
4. **The real SAST worker and the PR gate** (B1, A12, A6). This is the core value of the product.
5. **API and console live, with status polling** (A13, B4).
6. **Private network and the pentest on Juice Shop** (A9, B2).
7. **Monitoring, tracing, load test, benchmark** (A8, B5).
8. **Stretch:** SAST and pentest correlation (B6), public pentest targets.

### How is the work divided?

| Rohit, Track A (platform and pipeline) | Allen, Track B (scanners and experience) | Both |
|---|---|---|
| Terraform state, VPC and endpoints, dispatcher claim, reaper, webhook Lambda, API service, alarms and tracing, load test | SAST and pentest workers with their time boxes, Juice Shop in the private subnet, dashboard polling and views, benchmark | Contracts C1 and C4 changes, slide 3, threat tests, demo, report |

### Where does the Terraform state live?

Today it's nowhere shared. There's no backend block, so `terraform.tfstate` sits on the laptop of whoever ran `apply` (it's gitignored). D19 changes that:

* **Where:** an S3 bucket `ush-tfstate-{account_id}`, versioned, encrypted, with public access blocked.
* **Locking:** S3 native locking (`use_lockfile = true`). Terraform has deprecated the DynamoDB lock table.
* **Lifecycle:** the bucket is created once by `scripts/bootstrap_state.sh`, outside the main stack, so `make destroy` never deletes it. The same script creates the artifacts bucket (D24).
* **Configuration:** the backend block is partial. `make init` fills in the bucket from the current account ID.
* **Accounts:** each Learner Lab account is a separate AWS account. The shared demo stack and its state live in Rohit's account. Allen can deploy his own copy into his account, with its own bucket and state.
* **CI** has no AWS credentials (Learner Lab credentials expire every few hours), so it keeps running `init -backend=false` and `validate`.

We keep one Terraform root with one file per concern, rather than modules. Modules pay off when something is reused, and nothing is yet. If the network grows, `network.tf` can become a module without moving state, using `moved` blocks.
