# Infrastructure

AWS Academy Learner Lab stack. Terraform lives in [terraform/](terraform/README.md).
The operational steps are in [docs/runbooks/learner-lab.md](../docs/runbooks/learner-lab.md).

`make plan`, `make apply`, and `make destroy` all use
`terraform -chdir=infra/terraform`. Keep that path.
