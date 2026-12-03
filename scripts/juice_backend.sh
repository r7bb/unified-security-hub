#!/usr/bin/env bash
# Point the Juice Shop facade at the running Juice Shop task (D26). Learner Lab denies Cloud Map, so the facade cannot
# look Juice Shop up by name. Run after the first apply with enable_juice_shop = true, and again whenever the Juice Shop
# task restarts and gets a new IP.
# Usage: scripts/juice_backend.sh [extra terraform apply arguments, e.g. -var enable_api=false]
# The address goes in juice_backend.auto.tfvars (gitignored), which Terraform loads on every later apply, so a plain
# `make apply` keeps it and this apply keeps every other setting in terraform.tfvars.
set -euo pipefail
cd "$(dirname "$0")/.."

REGION="${AWS_REGION:-us-east-1}"
CLUSTER=ush_targets
TASK="$(aws ecs list-tasks --region "$REGION" --cluster "$CLUSTER" --service-name ush_juice_shop \
  --desired-status RUNNING --query 'taskArns[0]' --output text)"
if [ -z "$TASK" ] || [ "$TASK" = None ]; then
  echo "no running ush_juice_shop task yet; wait for it to start and run this again" >&2
  exit 1
fi
IP="$(aws ecs describe-tasks --region "$REGION" --cluster "$CLUSTER" --tasks "$TASK" \
  --query "tasks[0].attachments[0].details[?name=='privateIPv4Address'].value | [0]" --output text)"
if ! [[ "$IP" =~ ^10\.20\.1[01]\.([0-9]|[1-9][0-9]|1[0-9]{2}|2[0-4][0-9]|25[0-5])$ ]]; then
  echo "unexpected Juice Shop address '$IP': expected an IP in our private subnets 10.20.10.0/24 or 10.20.11.0/24" >&2
  exit 1
fi
echo "Juice Shop task is at $IP:3001"
printf 'juice_shop_backend = "%s:3001"\n' "$IP" > infra/terraform/juice_backend.auto.tfvars
terraform -chdir=infra/terraform apply "$@"
