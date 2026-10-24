#!/usr/bin/env bash
# Follow one scan through the pipeline by its job ID (docs/DECISIONS.md D21):
# the job item, its ECS tasks, its S3 objects, then every log line that names it.
# Usage: scripts/trace_job.sh JOB_ID [HOURS]   (default: last 24 hours of logs)
# Works with the bash 3.2 that ships with macOS; needs only the AWS CLI.
set -euo pipefail

JOB_ID="${1:-}"
HOURS="${2:-24}"
# [[ =~ ]] tests the whole string, so a newline cannot smuggle text into the queries below.
if ! [[ "$JOB_ID" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]; then
  echo "usage: $0 JOB_ID [HOURS]  (JOB_ID is the scan's UUID)" >&2
  exit 1
fi
if ! [[ "$HOURS" =~ ^[0-9]+$ ]] || [ "$HOURS" -lt 1 ] || [ "$HOURS" -gt 336 ]; then
  echo "HOURS must be a whole number from 1 to 336 (logs are kept 14 days)" >&2
  exit 1
fi

PREFIX="${NAME_PREFIX:-ush}"
REGION="${AWS_REGION:-us-east-1}"
export AWS_REGION="$REGION"

echo "== job item (${PREFIX}_jobs)"
aws dynamodb get-item --table-name "${PREFIX}_jobs" --key "{\"job_id\":{\"S\":\"$JOB_ID\"}}" \
  --query 'Item.{status:status.S,scan_status:scan_status.M,errors:errors.M,started_at:started_at.M,updated_at:updated_at.S}' \
  --output json

echo "== ECS tasks (ECS keeps stopped tasks for about an hour)"
ARNS="$(aws dynamodb get-item --table-name "${PREFIX}_jobs" --key "{\"job_id\":{\"S\":\"$JOB_ID\"}}" \
  --query 'Item.task_arns.M.*.S' --output text)"
if [ -z "$ARNS" ] || [ "$ARNS" = "None" ]; then
  echo "no task ARNs saved: the dispatcher never got as far as RunTask"
else
  for arn in $ARNS; do
    aws ecs describe-tasks --cluster "${PREFIX}_scans" --tasks "$arn" --output table \
      --query 'tasks[].{status:lastStatus,stopCode:stopCode,reason:stoppedReason,exit:containers[0].exitCode}'
  done
fi

echo "== S3 objects"
if [ -z "${BUCKET:-}" ]; then
  BUCKET="$(terraform -chdir="$(dirname "$0")/../infra/terraform" output -raw bucket 2>/dev/null)" || {
    echo "set BUCKET=<artifacts bucket> or run make init first" >&2
    exit 1
  }
fi
aws s3 ls "s3://$BUCKET/uploads/$JOB_ID/" || echo "no upload"
aws s3 ls "s3://$BUCKET/reports/$JOB_ID/" || echo "no reports: no worker or reaper wrote one"

echo "== log lines naming the job, last $HOURS hours"
LOG_GROUPS=""
for group in "/aws/lambda/${PREFIX}_webhook" "/aws/lambda/${PREFIX}_dispatcher" "/${PREFIX}/sast" "/${PREFIX}/pentest" \
  "/aws/lambda/${PREFIX}_reaper" "/aws/lambda/${PREFIX}_processor" "/${PREFIX}/api"; do
  found="$(aws logs describe-log-groups --log-group-name-prefix "$group" --query 'logGroups[0].logGroupName' --output text)"
  if [ "$found" = "$group" ]; then
    LOG_GROUPS="$LOG_GROUPS $group"
  fi
done
if [ -z "$LOG_GROUPS" ]; then
  echo "no log groups yet: nothing has run in this account"
  exit 0
fi
NOW="$(date +%s)"
QUERY_ID="$(aws logs start-query --log-group-names $LOG_GROUPS --start-time $((NOW - HOURS * 3600)) --end-time "$NOW" \
  --query-string "fields @timestamp, @log, @message | filter @message like '$JOB_ID' | sort @timestamp asc | limit 500" \
  --query queryId --output text)"
for _ in $(seq 1 30); do
  STATUS="$(aws logs get-query-results --query-id "$QUERY_ID" --query status --output text)"
  case "$STATUS" in Complete | Failed | Cancelled | Timeout) break ;; esac
  sleep 2
done
# One line per log event: timestamp, log group, message.
aws logs get-query-results --query-id "$QUERY_ID" --output text --query 'results[*][?field!=`@ptr`].value'
if [ "$STATUS" = "Complete" ]; then
  echo "== query complete"
else
  echo "== query still $STATUS after 60 s; results may be partial, rerun with fewer hours" >&2
fi
