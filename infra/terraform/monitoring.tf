# Alarms and log groups for tracing a scan by its job ID (docs/DECISIONS.md D21). Every alarm emails the
# SNS topic. scripts/trace_job.sh follows one job through these log groups.

locals {
  # Names, not references, so the log groups do not wait for the functions: a function that logs before its
  # group exists makes Lambda create the group, and Terraform's create then fails.
  lambdas = { for fn in ["dispatcher", "processor", "reaper", "webhook"] : fn => "${local.name}_${fn}" }
}

# Created here rather than by Lambda on first run, so they get a retention and the metric filters below.
resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = local.lambdas
  name              = "/aws/lambda/${each.value}"
  retention_in_days = 14
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  for_each            = local.lambdas
  alarm_name          = "${local.name}_${each.key}_errors"
  alarm_description   = "The ${each.key} Lambda raised an error; trace the job with scripts/trace_job.sh"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = each.value }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "queue_age" {
  alarm_name          = "${local.name}_queue_oldest_message"
  alarm_description   = "A scan has waited more than 10 minutes in the queue"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = aws_sqs_queue.scans.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 600
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# The reaper logs "job <id> <type> failed: <reason>" for every scan it ends, and a separate warning when an
# overdue scan already has a report the processor never finished (stuck in the processor).
resource "aws_cloudwatch_log_metric_filter" "reaper" {
  for_each = {
    ReaperFailures = "\"failed:\""
    StuckScans     = "\"already has a report the processor has not finished\""
  }
  name           = "${local.name}_${each.key}"
  log_group_name = aws_cloudwatch_log_group.lambda["reaper"].name
  pattern        = each.value
  metric_transformation {
    name          = each.key
    namespace     = "USH"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "reaper" {
  for_each            = aws_cloudwatch_log_metric_filter.reaper
  alarm_name          = "${local.name}_${each.key}"
  alarm_description   = "The reaper ended or found a stuck scan; see its log and scripts/trace_job.sh"
  namespace           = "USH"
  metric_name         = each.key
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "alb_5xx" {
  for_each = var.enable_api ? {
    # A 5xx from the API or the console is a real error: alert on the first one.
    target = { metric = "HTTPCode_Target_5XX_Count", threshold = 0 }
    # The load balancer answers 503 while no task is healthy, as during a deploy; alert on more than a blip.
    alb = { metric = "HTTPCode_ELB_5XX_Count", threshold = 5 }
  } : {}
  alarm_name          = "${local.name}_alb_${each.key}_5xx"
  alarm_description   = "The API, console or load balancer returned 5xx responses"
  namespace           = "AWS/ApplicationELB"
  metric_name         = each.value.metric
  dimensions          = { LoadBalancer = aws_lb.api[0].arn_suffix }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
