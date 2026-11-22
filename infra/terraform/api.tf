# ALB plus one ECS Fargate service running the REST API (8000) and the Next.js console (3000)
# (docs/DECISIONS.md D14, D18). Only created when enable_api = true. ECS replaces a failed task by
# itself. HTTP only: Learner Lab has no domain for an ACM cert (D5).

resource "aws_security_group" "alb" {
  count  = var.enable_api ? 1 : 0
  name   = "${local.name}_alb"
  vpc_id = aws_vpc.main.id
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
  vpc_id = aws_vpc.main.id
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

resource "aws_lb" "api" {
  count              = var.enable_api ? 1 : 0
  name               = "${local.name}-alb"
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb[0].id]
  subnets            = local.subnets
}

resource "aws_lb_target_group" "api" {
  count       = var.enable_api ? 1 : 0
  name        = "${local.name}-api"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip" # Fargate tasks register by IP
  vpc_id      = aws_vpc.main.id
  health_check {
    path    = "/health"
    matcher = "200"
  }
}

resource "aws_lb_target_group" "web" {
  count       = var.enable_api ? 1 : 0
  name        = "${local.name}-web"
  port        = 3000
  protocol    = "HTTP"
  target_type = "ip" # Fargate tasks register by IP
  vpc_id      = aws_vpc.main.id
  health_check {
    path    = "/healthz"
    matcher = "200"
  }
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
      values = ["/api/*", "/health"]
    }
  }
}

# Its own cluster: the dispatcher's concurrency cap counts running tasks in the scan cluster, and the
# reaper watches that cluster's STOPPED events.
resource "aws_ecs_cluster" "web" {
  count = var.enable_api ? 1 : 0
  name  = "${local.name}_web"
}

resource "aws_ecs_task_definition" "web" {
  count                    = var.enable_api ? 1 : 0
  family                   = "${local.name}_web"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.service_cpu
  memory                   = var.service_memory
  execution_role_arn       = local.lab_role_arn # pulls images and reads the console secrets from SSM
  task_role_arn            = local.lab_role_arn # the API's DynamoDB, S3, SQS and SSM calls

  container_definitions = jsonencode([
    {
      name         = "api"
      image        = "${aws_ecr_repository.repo["api"].repository_url}:${var.image_tag}"
      essential    = true
      portMappings = [{ containerPort = 8000 }]
      environment = [for k, v in {
        AWS_REGION     = var.region
        BUCKET         = data.aws_s3_bucket.artifacts.bucket
        QUEUE_URL      = aws_sqs_queue.scans.url
        JOBS_TABLE     = aws_dynamodb_table.jobs.name
        TARGETS_TABLE  = aws_dynamodb_table.targets.name
        FINDINGS_TABLE = aws_dynamodb_table.findings.name
        API_KEY_PARAM  = var.api_key_param
        # D13: pentest targets may be in our private subnets (Juice Shop) and nowhere else private.
        PENTEST_ALLOWED_NETWORKS = join(",", aws_subnet.private[*].cidr_block)
      } : { name = k, value = v }]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.workers["api"].name
          awslogs-region        = var.region
          awslogs-stream-prefix = "api"
        }
      }
    },
    {
      name         = "web"
      image        = "${aws_ecr_repository.repo["web"].repository_url}:${var.image_tag}"
      essential    = true
      portMappings = [{ containerPort = 3000 }]
      dependsOn    = [{ containerName = "api", condition = "START" }]
      environment  = [{ name = "API_BASE_URL", value = "http://localhost:8000" }] # same task network
      # ECS reads these from SSM at start; the values never appear in Terraform or the task definition.
      secrets = [for k, param in {
        API_KEY            = var.api_key_param
        DASHBOARD_PASSWORD = var.dashboard_password_param
        SESSION_SECRET     = var.session_secret_param
      } : { name = k, valueFrom = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${param}" }]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.workers["web"].name
          awslogs-region        = var.region
          awslogs-stream-prefix = "web"
        }
      }
    },
  ])
}

resource "aws_ecs_service" "web" {
  count                             = var.enable_api ? 1 : 0
  name                              = "${local.name}_web"
  cluster                           = aws_ecs_cluster.web[0].id
  task_definition                   = aws_ecs_task_definition.web[0].arn
  launch_type                       = "FARGATE"
  desired_count                     = var.service_desired_count
  health_check_grace_period_seconds = 60
  # Fail the apply loudly if the task cannot start (for example `make secrets` was never run),
  # instead of reporting success while the circuit breaker gives up.
  wait_for_steady_state = true

  # Our public subnets with a public IP so the task can pull from ECR without a NAT gateway (D15);
  # the security group only accepts traffic from the ALB.
  network_configuration {
    subnets          = local.subnets
    security_groups  = [aws_security_group.api[0].id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api[0].arn
    container_name   = "api"
    container_port   = 8000
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.web[0].arn
    container_name   = "web"
    container_port   = 3000
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  depends_on = [aws_lb_listener.http, aws_lb_listener_rule.api_paths]
}
