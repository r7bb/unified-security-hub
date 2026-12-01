#!/usr/bin/env bash
# Point the Juice Shop facade at the running Juice Shop task (D26). Learner Lab denies Cloud Map, so the facade cannot
# look Juice Shop up by name. Run after the first `make apply` with enable_juice_shop = true, then it applies again.
# Usage: scripts/juice_backend.sh        Rerun it whenever the Juice Shop task restarts and gets a new IP.
set -euo pipefail
cd "$(dirname "$0")/.."

REGION="${AWS_REGION:-us-east-1}"
CLUSTER=ush_targets
TASK="$(aws ecs list-tasks --region "$REGION" --cluster "$CLUSTER" --service-name ush_juice_shop --desired-status RUNNING \
  --query 'taskArns[0]' --output text)"
if [ -z "$TASK" ] || [ "$TASK" = None ]; then
  echo "no running ush_juice_shop task yet; wait for it to start and run this again" >&2
  exit 1
fi
IP="$(aws ecs describe-tasks --region "$REGION" --cluster "$CLUSTER" --tasks "$TASK" \
  --query "tasks[0].attachments[0].details[?name=='privateIPv4Address'].value | [0]" --output text)"
echo "Juice Shop task is at $IP:3001"
# A plain `make apply` afterwards would reset the variable, so export it first: TF_VAR_juice_shop_backend=$IP:3001 make apply
terraform -chdir=infra/terraform apply -var="juice_shop_backend=$IP:3001"
