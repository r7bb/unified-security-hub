#!/usr/bin/env bash
# Store secrets in SSM Parameter Store, outside Terraform state.
# Usage: GITHUB_TOKEN=ghp_xxx scripts/create_secrets.sh
set -euo pipefail
REGION="${AWS_REGION:-us-east-1}"
WEBHOOK_SECRET="${WEBHOOK_SECRET:-$(openssl rand -hex 32)}"
API_KEY="${API_KEY:-$(openssl rand -hex 24)}"
DASHBOARD_PASSWORD="${DASHBOARD_PASSWORD:-$(openssl rand -hex 18)}"
SESSION_SECRET="${SESSION_SECRET:-$(openssl rand -hex 32)}"
put() { aws ssm put-parameter --region "$REGION" --name "$1" --type SecureString --value "$2" --overwrite >/dev/null; echo "set $1"; }
put /ush/webhook_secret "$WEBHOOK_SECRET"
put /ush/api_key "$API_KEY"
put /ush/dashboard_password "$DASHBOARD_PASSWORD"
put /ush/session_secret "$SESSION_SECRET"
[ -n "${GITHUB_TOKEN:-}" ] && put /ush/github_token "$GITHUB_TOKEN" || echo "skipped /ush/github_token (GITHUB_TOKEN not set)"
echo "Paste the webhook secret into the GitHub webhook settings."
echo "Read /ush/dashboard_password from SSM for the console. Do not commit secrets."
