.PHONY: test lint build plan apply destroy images secrets

test:            ## unit and threat tests
	python -m pytest -q

lint:
	ruff check core services workers tests
	terraform -chdir=infra/terraform fmt -check

build:           ## package Lambdas into build/
	./scripts/build_lambdas.sh

plan: build
	terraform -chdir=infra/terraform init -upgrade
	terraform -chdir=infra/terraform plan

apply: build
	terraform -chdir=infra/terraform apply

destroy:         ## run at the end of every Learner Lab session
	terraform -chdir=infra/terraform destroy

images:
	./scripts/push_images.sh

secrets:
	./scripts/create_secrets.sh
