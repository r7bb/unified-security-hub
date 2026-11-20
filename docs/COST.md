# Cost estimate

An estimate of what the built design costs in `us-east-1`, as a baseline for task S4. S4's check compares this with
the spend Learner Lab reports; fill in the measured column after the first full session.

Prices are approximate on demand list prices, read from the AWS pricing pages on 2026-10-31
([Elastic Load Balancing](https://aws.amazon.com/elasticloadbalancing/pricing/),
[Fargate](https://aws.amazon.com/fargate/pricing/), [VPC](https://aws.amazon.com/vpc/pricing/),
[PrivateLink](https://aws.amazon.com/privatelink/pricing/)). A month is 730 hours.

## Unit prices used

| Item | Price |
|---|---|
| Application Load Balancer | 0.0225 USD per hour, plus LCU usage (0.008 USD per LCU hour) |
| Fargate, Linux x86 | about 0.0405 USD per vCPU hour and 0.00445 USD per GB hour |
| Public IPv4 address | 0.005 USD per hour each |
| Interface VPC endpoint | about 0.01 USD per hour per AZ, plus 0.01 USD per GB |
| CloudWatch alarm | 0.10 USD per month each |

## The stack left running for a month

| Component | Sizing | Per month | Measured |
|---|---|---|---|
| Load balancer | 1 ALB, low traffic | about 16.40 USD plus a little LCU | |
| Load balancer public IPv4 | 2 addresses (one per AZ) | about 7.30 USD | |
| API and console service | 1 task, 1 vCPU, 2 GB (D25) | about 36.10 USD | |
| Its public IPv4 | 1 address | about 3.65 USD | |
| Scans | 300 scans of 5 minutes at 0.5 vCPU, 1 GB | about 0.60 USD (0.002 USD per scan) | |
| Scan public IPv4 (public mode) | 300 times 5 minutes | about 0.15 USD | |
| Alarms | 10 | 1.00 USD | |
| Lambda, SQS, DynamoDB on demand, S3, ECR, Logs, SNS | Course scale, mostly free tier | about 1 to 3 USD | |
| **Total, `enable_api = true`** | | **about 66 to 68 USD** | |
| Interface endpoints, if `enable_private_workers` stays on | 3 endpoints, 1 AZ | about 21.90 USD more | |
| **Total, `enable_api = false` (pipeline only)** | | **about 3 to 5 USD** | |

## Against the proposal

The proposal estimated about 35 USD a month (a t3.small at about 15 USD and the ALB at about 17 USD). The built
design costs more if it runs all month:

* **Public IPv4:** about 11 USD a month for the ALB and the API task. The proposal did not count IPv4 charges.
* **API host:** the Fargate task is about 21 USD a month more than the t3.small. In exchange ECS restarts it and there
  is no user data script (D18), and it has 1 vCPU for A8's burst latency (D25), which halves it but does not yet meet the 300 ms target.

## How we keep the bill down

Learner Lab ends every session with `make destroy`, so we never pay for a full month. Per hour of a session:

| Session | Per hour |
|---|---|
| API and console on, workers public | about 0.085 USD |
| Plus private workers and endpoints | about 0.115 USD |
| Pipeline only (`enable_api = false`) | close to nothing until a scan runs |

* Keep `enable_api = false` while working on the pipeline.
* Turn `enable_private_workers` on only for the session that shows it, then `make destroy`.
* `make destroy` at the end of every session. The state and artifacts buckets stay (D19, D24) and cost cents.
