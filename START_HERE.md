# Start here

A step by step guide for Rohit to go from this zip to a shared GitHub repo that both of you work on with Claude Code. Allen's steps are in Part 4.

## Part 1. What is in this zip

| Path | What it is | Who |
|---|---|---|
| `START_HERE.md` | This guide | You, once |
| `AGENTS.md` | Rules for every coding agent: ownership, security, AWS paths, checks, pull requests | Agents, every session |
| `CLAUDE.md` | Points Claude Code at `AGENTS.md` | Claude Code |
| `CONTRIBUTING.md` | Branches, local checks, and review | Both |
| `README.md` | Project overview, architecture, repo map, quick start | Anyone |
| `docs/PROGRESS.md` | **The tracker.** Task list for you (A0 to A9) and Allen (B1 to B6) with acceptance checks, plus a session log of what was done and what is next | Both, every session |
| `docs/CONTRACTS.md` | The interfaces between your track and Allen's (worker inputs, report format, tables, API). Change only together | Both |
| `docs/DECISIONS.md` | Design choices and open questions (D1 to D21) | Both |
| `docs/THREAT_MODEL.md` | The STRIDE table from the slides, mapped to code and tests | Both |
| `core/ush_core/` | Shared Python library, no AWS calls, 40 passing tests: safe zip, webhook check, fingerprints, parsers, SARIF, lifecycle, PR gate, target safety | Shared |
| `services/api/` | FastAPI app on ECS: scans, uploads, findings, targets | Rohit |
| `services/dispatcher/` | Lambda that takes jobs from SQS and starts Fargate scans, with a concurrency cap | Rohit |
| `services/processor/` | Lambda that turns reports into findings, runs the gate, posts to GitHub, sends email | Rohit |
| `infra/terraform/` | The whole AWS stack as code, built for Learner Lab (uses LabRole) | Rohit |
| `scripts/` | Build Lambdas, push Docker images, store secrets in SSM | Rohit |
| `workers/sast/`, `workers/pentest/` | Scanner containers, stubs with TODOs | Allen |
| `dashboard/`, `benchmark/` | Next.js console in `dashboard/`. Benchmark still a plan | Allen |
| `tests/` | Unit and threat tests | Shared |
| `Makefile`, `pyproject.toml`, `requirements-dev.txt`, `.github/workflows/ci.yml`, `.gitignore`, `.env.example` | Tooling and CI | Shared |

**Done so far:** everything above is written and the core library is tested. **Not done:** nothing is deployed, Terraform has not been validated, and the API has not been run. That is your first task (A1).

## Part 2. One time setup on your laptop

Install these if you do not have them (check with the command on the right):

| Tool | Check |
|---|---|
| Git | `git --version` |
| GitHub CLI | `gh --version` (install from cli.github.com) |
| Python 3.12 | `python3 --version` |
| Docker Desktop | `docker --version` |
| Terraform | `terraform -version` |
| AWS CLI v2 | `aws --version` |
| Claude Code | `claude --version` (install guide: <https://docs.claude.com/en/docs/claude-code/overview>) |

Then log in to GitHub once:

```bash
gh auth login        # choose GitHub.com, HTTPS, log in with browser
```

## Part 3. Create the repo (Rohit)

### Step 1. Unzip and enter the folder

```bash
unzip unified-security-hub.zip
cd unified-security-hub
```

### Step 2. Check the tests pass on your machine

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
make test                          # expect 40 passed
```

### Step 3. Make the first commit

```bash
git init -b main
git add .
git commit -m "A0: project scaffold"
```

### Step 4. Create the GitHub repo and push

```bash
gh repo create r7bb/unified-security-hub --private --source . --push
```

(Or on github.com: New repository, name `unified-security-hub`, private, no README. Then run the `git remote add origin ...` and `git push -u origin main` lines GitHub shows you.)

### Step 5. Add Allen

```bash
gh repo edit r7bb/unified-security-hub --add-collaborator all3n2601
```

If that flag is not available in your gh version:

```bash
gh api -X PUT repos/r7bb/unified-security-hub/collaborators/all3n2601 -f permission=push
```

Allen gets an email invite and must accept it.

**Step 6. Look at the Actions tab on GitHub.** CI runs on the first push. The Terraform job may fail on formatting or validation. That is expected and is exactly what task A1 fixes.

### Step 7. Start Claude Code in the repo folder

```bash
claude
```

First prompt:
> I'm Rohit. Read AGENTS.md and docs/PROGRESS.md, then start task A1.

Claude Code will run the tests, fix lint and Terraform issues, and update the session log at the end. Commit and push when it finishes.

**Step 8. Next sessions.** Open `claude` in the folder and say "I'm Rohit, continue with my next task." A2 (first deploy) needs AWS, so before that session: start the Learner Lab, copy the credentials from AWS Details into `~/.aws/credentials`, and run `aws sts get-caller-identity` to confirm. Run `make destroy` when you finish each AWS session.

## Part 4. What Allen does

First accept the repo invite from the GitHub email, or at <https://github.com/r7bb/unified-security-hub/invitations>. Then:

```bash
gh auth login
gh repo clone r7bb/unified-security-hub
cd unified-security-hub
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
make test
claude
```

First prompt:
> I'm Allen. Read AGENTS.md, docs/PROGRESS.md, docs/CONTRACTS.md and docs/DECISIONS.md, then start task B1.

B1 is local Docker work, so Allen does not need AWS until B3. Read D12 and D22 in `docs/DECISIONS.md` first: the team builds the worker using pinned Semgrep and Gitleaks with offline rules and the existing parsers.

## Part 5. Working together without conflicts

* Nothing goes straight to `main`. Each of you works on a branch: `git checkout -b rohit/a1` or `allen/b1`. Push and open a PR into `main`. Merge only after CI is green and the PR has been reviewed.
* Before starting a session: `git checkout main && git pull`, then branch.
* `docs/PROGRESS.md` is edited by both. If you get a merge conflict there, keep both log entries (newest on top).
* Anything that changes `docs/CONTRACTS.md`: message the other person first.
