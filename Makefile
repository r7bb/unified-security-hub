.PHONY: test lint check build state init plan apply destroy images secrets load smoke

test:            ## unit and threat tests
	python -m pytest -q

lint:
	ruff check core services workers tests scripts
	terraform -chdir=infra/terraform fmt -check

check: test lint ## everything CI runs except the dashboard build: tests, ruff, Terraform fmt, Pyright, markdownlint
	npx --yes pyright@1.1.389
	npx --yes markdownlint-cli2@0.18.1 "**/*.md" "#node_modules" "#dashboard/node_modules" "#.venv" "#build"

build:           ## package Lambdas into build/
	./scripts/build_lambdas.sh

state:           ## create the state and artifacts buckets if missing (D19, D24); safe to rerun
	./scripts/bootstrap_state.sh

init: state      ## point Terraform at this account's state bucket
	terraform -chdir=infra/terraform init -upgrade -input=false \
	  -backend-config="bucket=ush-tfstate-$$(aws sts get-caller-identity --query Account --output text)"

plan: build init
	terraform -chdir=infra/terraform plan

apply: build init
	terraform -chdir=infra/terraform apply

destroy: init    ## run at the end of every Learner Lab session; both buckets stay, with their settings
	terraform -chdir=infra/terraform destroy
	./scripts/bootstrap_state.sh

images:
	./scripts/push_images.sh

secrets:
	./scripts/create_secrets.sh

load:            ## A8: burst of 20 scans through the API, make load URL=http://<alb dns>
	python scripts/load_test.py --url $(URL)

smoke:           ## A3: processor smoke test against the deployed stack
	python scripts/smoke_processor.py
