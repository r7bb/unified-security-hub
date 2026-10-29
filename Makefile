.PHONY: test lint build state init plan apply destroy images secrets smoke

test:            ## unit and threat tests
	python -m pytest -q

lint:
	ruff check core services workers tests
	terraform -chdir=infra/terraform fmt -check

build:           ## package Lambdas into build/
	./scripts/build_lambdas.sh

state:           ## once per AWS account: create the Terraform state bucket (D19)
	./scripts/bootstrap_state.sh

init:            ## point Terraform at this account's state bucket
	terraform -chdir=infra/terraform init -upgrade -input=false \
	  -backend-config="bucket=ush-tfstate-$$(aws sts get-caller-identity --query Account --output text)"

plan: build init
	terraform -chdir=infra/terraform plan

apply: build init
	terraform -chdir=infra/terraform apply

destroy: init    ## run at the end of every Learner Lab session; the state bucket stays
	terraform -chdir=infra/terraform destroy

images:
	./scripts/push_images.sh

secrets:
	./scripts/create_secrets.sh

smoke:           ## A3: processor smoke test against the deployed stack
	python scripts/smoke_processor.py
