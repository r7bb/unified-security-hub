resource "aws_ecr_repository" "repo" {
  for_each             = toset(["sast", "pentest", "api", "web", "juice", "juice-proof"])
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
  for_each          = toset(["sast", "pentest", "api", "web", "juice", "juice-proof"])
  name              = "/${local.name}/${each.key}"
  retention_in_days = 14
}

# Worker security groups (docs/DECISIONS.md D15). No inbound. Egress depends on where the workers run:
# * public subnets (enable_private_workers = false): HTTPS anywhere for ECR, S3 and Logs, as before;
# * private subnets: HTTPS only to the interface endpoints and the S3 prefix list. Pentest may also
#   reach targets inside the VPC (our Juice Shop, D13) and nothing else.
resource "aws_security_group" "sast" {
  name        = "${local.name}_sast_worker"
  description = "SAST worker: no inbound, HTTPS to AWS only"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "pentest" {
  name        = "${local.name}_pentest_worker"
  description = "Pentest worker: no inbound, HTTPS to AWS and HTTP to scan targets"
  vpc_id      = aws_vpc.main.id
}

locals {
  worker_sgs = { sast = aws_security_group.sast.id, pentest = aws_security_group.pentest.id }
}

resource "aws_vpc_security_group_egress_rule" "worker_https_anywhere" {
  for_each          = var.enable_private_workers ? {} : local.worker_sgs
  security_group_id = each.value
  description       = "ECR, S3 and Logs over the internet"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "worker_endpoints" {
  for_each                     = var.enable_private_workers ? local.worker_sgs : {}
  security_group_id            = each.value
  description                  = "ECR and Logs interface endpoints"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = aws_security_group.endpoints[0].id
}

resource "aws_vpc_security_group_egress_rule" "worker_s3" {
  for_each          = var.enable_private_workers ? local.worker_sgs : {}
  security_group_id = each.value
  description       = "S3 gateway endpoint"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
}

resource "aws_vpc_security_group_egress_rule" "pentest_http_anywhere" {
  count             = var.enable_private_workers ? 0 : 1
  security_group_id = aws_security_group.pentest.id
  description       = "Registered targets on HTTP"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

# Only the private subnets, so ZAP can never be pointed at our own ALB or API in the public subnets.
resource "aws_vpc_security_group_egress_rule" "pentest_targets_in_vpc" {
  for_each = var.enable_private_workers ? {
    for pair in setproduct(var.pentest_target_ports, range(length(var.azs))) :
    "${pair[0]}_${pair[1]}" => { port = pair[0], cidr = aws_subnet.private[pair[1]].cidr_block }
  } : {}
  security_group_id = aws_security_group.pentest.id
  description       = "Targets in our private subnets (Juice Shop)"
  ip_protocol       = "tcp"
  from_port         = each.value.port
  to_port           = each.value.port
  cidr_ipv4         = each.value.cidr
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
    name      = each.key
    image     = "${aws_ecr_repository.repo[each.key].repository_url}:${var.image_tag}"
    essential = true
    user      = each.value.user
    # D13: for the pentest worker's own target check (the worker change is a handoff to Allen).
    environment = each.key == "pentest" ? [
      { name = "PENTEST_ALLOWED_NETWORKS", value = join(",", aws_subnet.private[*].cidr_block) }
    ] : []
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
