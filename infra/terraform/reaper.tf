# Reaper: every scan ends COMPLETED or FAILED (docs/DECISIONS.md D16).
# ECS STOPPED events and a 5 minute sweep; it writes an error report and the processor fails the scan.
data "archive_file" "reaper" {
  type        = "zip"
  source_dir  = "${path.module}/../../build/reaper"
  output_path = "${path.module}/../../build/reaper.zip"
}

resource "aws_lambda_function" "reaper" {
  function_name    = "${local.name}_reaper"
  role             = local.lab_role_arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  depends_on       = [aws_cloudwatch_log_group.lambda] # monitoring.tf
  filename         = data.archive_file.reaper.output_path
  source_code_hash = data.archive_file.reaper.output_base64sha256
  timeout          = 60
  memory_size      = 256

  environment {
    variables = {
      CLUSTER                 = aws_ecs_cluster.scans.name
      JOBS_TABLE              = aws_dynamodb_table.jobs.name
      BUCKET                  = data.aws_s3_bucket.artifacts.bucket
      SAST_TIMEOUT_SECONDS    = tostring(var.scan_timeout_seconds["sast"])
      PENTEST_TIMEOUT_SECONDS = tostring(var.scan_timeout_seconds["pentest"])
    }
  }
}

resource "aws_cloudwatch_event_rule" "task_stopped" {
  name = "${local.name}_task_stopped"
  event_pattern = jsonencode({
    source        = ["aws.ecs"]
    "detail-type" = ["ECS Task State Change"]
    detail = {
      clusterArn = [aws_ecs_cluster.scans.arn]
      lastStatus = ["STOPPED"]
    }
  })
}

resource "aws_cloudwatch_event_rule" "reaper_sweep" {
  name                = "${local.name}_reaper_sweep"
  schedule_expression = "rate(5 minutes)"
}

resource "aws_cloudwatch_event_target" "reaper" {
  for_each = {
    task_stopped = aws_cloudwatch_event_rule.task_stopped.name
    sweep        = aws_cloudwatch_event_rule.reaper_sweep.name
  }
  rule = each.value
  arn  = aws_lambda_function.reaper.arn
}

resource "aws_lambda_permission" "reaper" {
  for_each = {
    task_stopped = aws_cloudwatch_event_rule.task_stopped.arn
    sweep        = aws_cloudwatch_event_rule.reaper_sweep.arn
  }
  statement_id  = "AllowEventBridge_${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.reaper.function_name
  principal     = "events.amazonaws.com"
  source_arn    = each.value
}
