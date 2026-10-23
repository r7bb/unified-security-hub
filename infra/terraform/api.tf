# EC2 + ALB for the dashboard and REST API. Only created when enable_api = true.
# HTTP only for now: Learner Lab has no domain for an ACM cert (docs/DECISIONS.md D5).

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_security_group" "alb" {
  count  = var.enable_api ? 1 : 0
  name   = "${local.name}_alb"
  vpc_id = data.aws_vpc.default.id
  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "api" {
  count  = var.enable_api ? 1 : 0
  name   = "${local.name}_api"
  vpc_id = data.aws_vpc.default.id
  ingress {
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb[0].id]
  }
  ingress {
    from_port       = 3000
    to_port         = 3000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb[0].id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "api" {
  count                  = var.enable_api ? 1 : 0
  ami                    = data.aws_ssm_parameter.al2023.value
  instance_type          = var.api_instance_type
  subnet_id              = local.subnets[0]
  vpc_security_group_ids = [aws_security_group.api[0].id]
  iam_instance_profile   = "LabInstanceProfile"

  metadata_options {
    http_tokens = "required" # IMDSv2 only
  }

  user_data_replace_on_change = true
  user_data                   = <<-EOT
    #!/bin/bash
    set -eux
    dnf install -y docker
    systemctl enable --now docker
    REGISTRY=${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com
    aws ecr get-login-password --region ${var.region} | docker login --username AWS --password-stdin "$REGISTRY"
    docker network inspect ush >/dev/null 2>&1 || docker network create ush
    docker rm -f ush-api ush-web || true
    API_KEY="$(aws ssm get-parameter --region ${var.region} --name ${var.api_key_param} --with-decryption --query Parameter.Value --output text)"
    DASH_PASSWORD="$(aws ssm get-parameter --region ${var.region} --name ${var.dashboard_password_param} --with-decryption --query Parameter.Value --output text)"
    SESSION_SECRET="$(aws ssm get-parameter --region ${var.region} --name ${var.session_secret_param} --with-decryption --query Parameter.Value --output text)"
    docker run -d --name ush-api --network ush --restart unless-stopped -p 8000:8000 \
      --log-driver awslogs --log-opt awslogs-region=${var.region} --log-opt awslogs-group=${aws_cloudwatch_log_group.workers["api"].name} \
      -e AWS_REGION=${var.region} \
      -e BUCKET=${aws_s3_bucket.artifacts.bucket} \
      -e QUEUE_URL=${aws_sqs_queue.scans.url} \
      -e JOBS_TABLE=${aws_dynamodb_table.jobs.name} \
      -e TARGETS_TABLE=${aws_dynamodb_table.targets.name} \
      -e FINDINGS_TABLE=${aws_dynamodb_table.findings.name} \
      -e WEBHOOK_SECRET_PARAM=${var.webhook_secret_param} \
      -e GITHUB_TOKEN_PARAM=${var.github_token_param} \
      -e API_KEY_PARAM=${var.api_key_param} \
      ${aws_ecr_repository.repo["api"].repository_url}:${var.image_tag}
    docker run -d --name ush-web --network ush --restart unless-stopped -p 3000:3000 \
      --log-driver awslogs --log-opt awslogs-region=${var.region} --log-opt awslogs-group=${aws_cloudwatch_log_group.workers["web"].name} \
      -e API_BASE_URL=http://ush-api:8000 \
      -e API_KEY="$$API_KEY" \
      -e DASHBOARD_PASSWORD="$$DASH_PASSWORD" \
      -e SESSION_SECRET="$$SESSION_SECRET" \
      ${aws_ecr_repository.repo["web"].repository_url}:${var.image_tag}
  EOT

  tags = { Name = "${local.name}_api" }
}

resource "aws_lb" "api" {
  count              = var.enable_api ? 1 : 0
  name               = "${local.name}-alb"
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb[0].id]
  subnets            = local.subnets
}

resource "aws_lb_target_group" "api" {
  count    = var.enable_api ? 1 : 0
  name     = "${local.name}-api"
  port     = 8000
  protocol = "HTTP"
  vpc_id   = data.aws_vpc.default.id
  health_check {
    path    = "/health"
    matcher = "200"
  }
}

resource "aws_lb_target_group_attachment" "api" {
  count            = var.enable_api ? 1 : 0
  target_group_arn = aws_lb_target_group.api[0].arn
  target_id        = aws_instance.api[0].id
  port             = 8000
}

resource "aws_lb_target_group" "web" {
  count    = var.enable_api ? 1 : 0
  name     = "${local.name}-web"
  port     = 3000
  protocol = "HTTP"
  vpc_id   = data.aws_vpc.default.id
  health_check {
    path    = "/healthz"
    matcher = "200"
  }
}

resource "aws_lb_target_group_attachment" "web" {
  count            = var.enable_api ? 1 : 0
  target_group_arn = aws_lb_target_group.web[0].arn
  target_id        = aws_instance.api[0].id
  port             = 3000
}

resource "aws_lb_listener" "http" {
  count             = var.enable_api ? 1 : 0
  load_balancer_arn = aws_lb.api[0].arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.web[0].arn
  }
}

resource "aws_lb_listener_rule" "api_paths" {
  count        = var.enable_api ? 1 : 0
  listener_arn = aws_lb_listener.http[0].arn
  priority     = 10
  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api[0].arn
  }
  condition {
    path_pattern {
      values = ["/api/*", "/webhooks/*", "/health"]
    }
  }
}
