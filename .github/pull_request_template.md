<!-- markdownlint-disable-file MD041 -->
## Change and purpose

<!-- Task id from docs/PROGRESS.md, the problem, and the resulting behavior. -->

## Scope and dependencies

<!-- Track (A Rohit / B Allen), affected paths, and any contract change in
docs/CONTRACTS.md. Link the other open PR if this depends on it. -->

## Verification

<!-- Commands actually run. State skipped or failing checks. -->

| Check or manual scenario | Result |
| --- | --- |
| `ruff check core services workers tests` | |
| `python -m pytest -q` | |
| Terraform fmt / init / validate (if infra changed) | |

## Contracts, security, and AWS (if applicable)

<!-- Envelope, API, Terraform outputs, threat-model tests, secrets, and
enable_api. Say whether make destroy is required after a Learner Lab apply.
Write N/A when there is no impact. -->

## Review checklist

- [ ] One task, one pull request. Unrelated work and secrets are excluded.
- [ ] Title uses `<task-id>: <specific change>`.
- [ ] Shared files (`core/`, `docs/CONTRACTS.md`, Makefile, `.github/`) are called out for both reviewers.
- [ ] Relevant local checks passed, or the limitation is stated above.
- [ ] GitHub `test` and `terraform` checks passed on the final commit.
- [ ] The other teammate approved. The author did not approve their own PR.
- [ ] Squash merge will use this title and a short description.
