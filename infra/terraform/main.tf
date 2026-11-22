# AWS Academy Learner Lab: we cannot create IAM roles, so every service uses LabRole.
data "aws_caller_identity" "current" {}

data "aws_iam_role" "lab" {
  name = "LabRole"
}

locals {
  name         = var.name_prefix
  lab_role_arn = data.aws_iam_role.lab.arn
  subnets      = aws_subnet.public[*].id # ALB and the API and console service
  # Scan workers: one private subnet behind the endpoints, or the public subnets with a public IP (D15).
  worker_subnets = var.enable_private_workers ? [aws_subnet.private[0].id] : aws_subnet.public[*].id
}
