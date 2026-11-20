# GitHub webhook Lambda (docs/DECISIONS.md D18). The ALB sends /webhooks/* here, so PR gating does not
# depend on the API service. The function always exists; the ALB pieces only when enable_api is true.
data "archive_file" "webhook" {
  type        = "zip"
  source_dir  = "${path.module}/../../build/webhook"
  output_path = "${path.module}/../../build/webhook.zip"
}

resource "aws_lambda_function" "webhook" {
  function_name    = "${local.name}_webhook"
  role             = local.lab_role_arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  depends_on       = [aws_cloudwatch_log_group.lambda] # monitoring.tf
  filename         = data.archive_file.webhook.output_path
  source_code_hash = data.archive_file.webhook.output_base64sha256
  timeout          = 120 # the async fetch downloads and checks the PR zip
  memory_size      = 512

  environment {
    variables = {
      JOBS_TABLE           = aws_dynamodb_table.jobs.name
      BUCKET               = data.aws_s3_bucket.artifacts.bucket
      QUEUE_URL            = aws_sqs_queue.scans.url
      WEBHOOK_SECRET_PARAM = var.webhook_secret_param
      GITHUB_TOKEN_PARAM   = var.github_token_param
    }
  }
}

# The fetch reports its own failures as an error report; a Lambda retry would only download twice.
resource "aws_lambda_function_event_invoke_config" "webhook" {
  function_name          = aws_lambda_function.webhook.function_name
  maximum_retry_attempts = 0
}

resource "aws_lb_target_group" "webhook" {
  count       = var.enable_api ? 1 : 0
  name        = "${local.name}-webhook"
  target_type = "lambda"
}

resource "aws_lambda_permission" "webhook_alb" {
  count         = var.enable_api ? 1 : 0
  statement_id  = "AllowALB"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.webhook.function_name
  principal     = "elasticloadbalancing.amazonaws.com"
  source_arn    = aws_lb_target_group.webhook[0].arn
}

resource "aws_lb_target_group_attachment" "webhook" {
  count            = var.enable_api ? 1 : 0
  target_group_arn = aws_lb_target_group.webhook[0].arn
  target_id        = aws_lambda_function.webhook.arn
  depends_on       = [aws_lambda_permission.webhook_alb]
}

resource "aws_lb_listener_rule" "webhook" {
  count        = var.enable_api ? 1 : 0
  listener_arn = aws_lb_listener.http[0].arn
  priority     = 5
  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.webhook[0].arn
  }
  condition {
    path_pattern {
      values = ["/webhooks/*"]
    }
  }
}
