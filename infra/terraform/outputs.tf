output "bucket" {
  value = aws_s3_bucket.artifacts.bucket
}

output "queue_url" {
  value = aws_sqs_queue.scans.url
}

output "tables" {
  value = {
    jobs     = aws_dynamodb_table.jobs.name
    targets  = aws_dynamodb_table.targets.name
    findings = aws_dynamodb_table.findings.name
  }
}

output "ecr_repos" {
  value = { for k, r in aws_ecr_repository.repo : k => r.repository_url }
}

output "alert_topic_arn" {
  value = aws_sns_topic.alerts.arn
}

output "dashboard_url" {
  value = try("http://${aws_lb.api[0].dns_name}", "API disabled (enable_api = false)")
}

output "webhook_url" {
  value = try("http://${aws_lb.api[0].dns_name}/webhooks/github", "")
}
