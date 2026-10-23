resource "aws_ecr_repository" "repo" {
  for_each             = toset(["sast", "pentest", "api", "web"])
  name                 = "${local.name}/${each.key}"
  force_delete         = true
  image_tag_mutability = "MUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecs_cluster" "scans" {
  name = "${local.name}_scans"
}

resource "aws_cloudwatch_log_group" "workers" {
  for_each          = toset(["sast", "pentest", "api", "web"])
  name              = "/${local.name}/${each.key}"
  retention_in_days = 14
}

# SAST: HTTPS only egress for now (ECR pull, S3, logs). Target state is no
# internet egress via VPC endpoints, see docs/DECISIONS.md D4.
resource "aws_security_group" "sast" {
  name        = "${local.name}_sast_worker"
  description = "SAST worker: no inbound, HTTPS outbound only"
  vpc_id      = data.aws_vpc.default.id
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "pentest" {
  name        = "${local.name}_pentest_worker"
  description = "Pentest worker: no inbound, HTTP and HTTPS outbound"
  vpc_id      = data.aws_vpc.default.id
  egress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  # TODO(Allen): add the Juice Shop port if it is not served on 80 or 443.
}

locals {
  worker_defs = {
    # user must match the non root user baked into each image
    sast    = { cpu = 512, memory = 1024, user = "10001" }
    pentest = { cpu = 512, memory = 1024, user = "1000" } # zap user in the ZAP image
  }
}

resource "aws_ecs_task_definition" "worker" {
  for_each                 = local.worker_defs
  family                   = "${local.name}_${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = local.lab_role_arn
  task_role_arn            = local.lab_role_arn

  volume {
    name = "scratch"
  }

  container_definitions = jsonencode([{
    name                   = each.key
    image                  = "${aws_ecr_repository.repo[each.key].repository_url}:${var.image_tag}"
    essential              = true
    user                   = each.value.user
    readonlyRootFilesystem = true
    stopTimeout            = 30
    mountPoints            = [{ sourceVolume = "scratch", containerPath = "/scratch", readOnly = false }]
    linuxParameters        = { initProcessEnabled = true }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.workers[each.key].name
        awslogs-region        = var.region
        awslogs-stream-prefix = each.key
      }
    }
  }])
}
