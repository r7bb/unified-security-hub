# Contributing to Unified Security Hub

Read [AGENTS.md](AGENTS.md) before changing code. Task status is in
[docs/PROGRESS.md](docs/PROGRESS.md). Setup is in [START_HERE.md](START_HERE.md)
and [README.md](README.md).

## Setup

Install Git, Python 3.12, Docker, Terraform, and the AWS CLI. Copy
`.env.example` only when you need a local API config. Never commit `.env`,
`infra/terraform/terraform.tfvars`, Terraform state, or `build/`.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
make test
```

## Branches

1. Fetch `origin` and start from the latest `origin/main`.
2. Use one branch per task: `rohit/a2-first-deploy` or `allen/b1-sast-worker`.
3. Commit with the task id first: `A2: plan the learner lab stack`.
4. Open a pull request into `main`. The other teammate reviews it.

Rohit (`r7bb`) owns `infra/`, `services/`, and `scripts/`. Allen (`all3n2601`)
owns `workers/`, `dashboard/`, and `benchmark/`. Changes to `core/`,
`docs/CONTRACTS.md`, the Makefile, or CI need both of you.

## Verify before pushing

The CI baseline is [.github/workflows/ci.yml](.github/workflows/ci.yml).

| Area | Local verification |
| --- | --- |
| Python | `ruff check core services workers tests`, `python -m pytest -q` |
| Dashboard | In `dashboard/`: `npm ci`, `npm run typecheck`, `npm run lint`, `npm run build` |
| Terraform | `./scripts/build_lambdas.sh`, then `terraform -chdir=infra/terraform fmt -check`, `init -backend=false`, and `validate` |
| Documentation only | Check accuracy, paths, and Markdown |

Learner Lab credentials expire. `make apply` and `make destroy` are session
commands, not CI. Run `make destroy` before the lab session ends.
`enable_api` stays false until the API deploy task needs the load balancer.

## Pull requests

Use the pull request template. GitHub requests reviewers from
[.github/CODEOWNERS](.github/CODEOWNERS). Required CI jobs are `test` and
`terraform`. Squash merge, and use the pull request title as the squash title.

Authors cannot approve their own pull request. A pull request that only touches
one track still needs the other teammate when it changes a shared contract.
