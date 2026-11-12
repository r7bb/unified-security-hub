# Run scripts/build_lambdas.sh first. It copies ush_core next to each handler.
data "archive_file" "dispatcher" {
  type        = "zip"
  source_dir  = "${path.module}/../../build/dispatcher"
  output_path = "${path.module}/../../build/dispatcher.zip"
}

data "archive_file" "processor" {
  type        = "zip"
  source_dir  = "${path.module}/../../build/processor"
  output_path = "${path.module}/../../build/processor.zip"
}

resource "aws_lambda_function" "dispatcher" {
  function_name    = "${local.name}_dispatcher"
  role             = local.lab_role_arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  depends_on       = [aws_cloudwatch_log_group.lambda] # monitoring.tf
  filename         = data.archive_file.dispatcher.output_path
  source_code_hash = data.archive_file.dispatcher.output_base64sha256
  timeout          = 60
  memory_size      = 256

  environment {
    variables = {
      CLUSTER                 = aws_ecs_cluster.scans.name
      QUEUE_URL               = aws_sqs_queue.scans.url
      JOBS_TABLE              = aws_dynamodb_table.jobs.name
      BUCKET                  = data.aws_s3_bucket.artifacts.bucket
      SUBNETS                 = join(",", local.worker_subnets)
      ASSIGN_PUBLIC_IP        = var.enable_private_workers ? "DISABLED" : "ENABLED"
      MAX_CONCURRENT_SCANS    = tostring(var.max_concurrent_scans)
      SAST_TASK_DEF           = aws_ecs_task_definition.worker["sast"].arn
      PENTEST_TASK_DEF        = aws_ecs_task_definition.worker["pentest"].arn
      SAST_SG                 = aws_security_group.sast.id
      PENTEST_SG              = aws_security_group.pentest.id
      SAST_TIMEOUT_SECONDS    = tostring(var.scan_timeout_seconds["sast"])
      PENTEST_TIMEOUT_SECONDS = tostring(var.scan_timeout_seconds["pentest"])
    }
  }
}

resource "aws_lambda_event_source_mapping" "scans" {
  event_source_arn        = aws_sqs_queue.scans.arn
  function_name           = aws_lambda_function.dispatcher.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
  scaling_config {
    maximum_concurrency = 2
  }
}

resource "aws_lambda_function" "processor" {
  function_name    = "${local.name}_processor"
  role             = local.lab_role_arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  depends_on       = [aws_cloudwatch_log_group.lambda] # monitoring.tf
  filename         = data.archive_file.processor.output_path
  source_code_hash = data.archive_file.processor.output_base64sha256
  timeout          = 120
  memory_size      = 512

  environment {
    variables = {
      JOBS_TABLE         = aws_dynamodb_table.jobs.name
      FINDINGS_TABLE     = aws_dynamodb_table.findings.name
      ALERT_TOPIC_ARN    = aws_sns_topic.alerts.arn
      GITHUB_TOKEN_PARAM = var.github_token_param
      DASHBOARD_URL      = try("http://${aws_lb.api[0].dns_name}", "")
    }
  }
}

resource "aws_lambda_permission" "s3_invoke_processor" {
  statement_id  = "AllowS3Invoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.processor.function_name
  principal     = "s3.amazonaws.com"
  source_arn    = data.aws_s3_bucket.artifacts.arn
}

resource "aws_s3_bucket_notification" "reports" {
  bucket = data.aws_s3_bucket.artifacts.id
  lambda_function {
    lambda_function_arn = aws_lambda_function.processor.arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "reports/"
    filter_suffix       = ".raw.json"
  }
  depends_on = [aws_lambda_permission.s3_invoke_processor]
}
