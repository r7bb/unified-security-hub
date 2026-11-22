# Our private Juice Shop practice target for B2 pentests (docs/DECISIONS.md D13, D23). Off by default.
#
# Two tasks, because every container in an ECS task can fetch that task's role credentials and Juice Shop is built to
# be exploited (SSRF, XXE, file read):
# * juice-shop: the vulnerable app, with NO task role. Reachable on 3001 from the facade only.
# * juice-proof: the verification facade, with LabRole to read the ownership proof from S3. Reachable on 3000 from
#   the API (ownership check) and the pentest worker; it forwards everything else to juice-shop.ush.internal:3001.
# Both run in the private subnets with no public IP, so this needs enable_private_workers (the ECR and Logs endpoints).
# About 0.04 USD an hour while on: 0.5 vCPU and 1 GB for Juice Shop, 0.25 vCPU and 0.5 GB for the facade, plus a small
# Cloud Map namespace charge.

locals {
  juice_shop = var.enable_juice_shop ? 1 : 0
  target_logs = { for name in ["juice", "juice-proof"] : name => {
    logDriver = "awslogs"
    options = {
      awslogs-group         = aws_cloudwatch_log_group.workers[name].name
      awslogs-region        = var.region
      awslogs-stream-prefix = name
    }
  } }
}

resource "aws_ecs_cluster" "targets" {
  count = local.juice_shop
  name  = "${local.name}_targets"
}

# Lets the facade find Juice Shop, whose task IP changes, as juice-shop.ush.internal.
resource "aws_service_discovery_private_dns_namespace" "internal" {
  count = local.juice_shop
  name  = "ush.internal"
  vpc   = aws_vpc.main.id
}

resource "aws_service_discovery_service" "juice_shop" {
  count = local.juice_shop
  name  = "juice-shop"
  dns_config {
    namespace_id   = aws_service_discovery_private_dns_namespace.internal[0].id
    routing_policy = "MULTIVALUE"
    dns_records {
      ttl  = 10
      type = "A"
    }
  }
}

resource "aws_security_group" "juice_shop" {
  count       = local.juice_shop
  name        = "${local.name}_juice_shop"
  description = "Juice Shop: port 3001 from the facade only"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "juice_proof" {
  count       = local.juice_shop
  name        = "${local.name}_juice_proof"
  description = "Juice Shop facade: port 3000 from the API and pentest worker"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "juice_shop_from_facade" {
  count                        = local.juice_shop
  security_group_id            = aws_security_group.juice_shop[0].id
  referenced_security_group_id = aws_security_group.juice_proof[0].id
  ip_protocol                  = "tcp"
  from_port                    = 3001
  to_port                      = 3001
}

resource "aws_vpc_security_group_ingress_rule" "juice_proof" {
  for_each = var.enable_juice_shop ? merge(
    { pentest = aws_security_group.pentest.id },
    var.enable_api ? { api = aws_security_group.api[0].id } : {},
  ) : {}
  security_group_id            = aws_security_group.juice_proof[0].id
  referenced_security_group_id = each.value
  description                  = "Port 3000 from the ${each.key}"
  ip_protocol                  = "tcp"
  from_port                    = 3000
  to_port                      = 3000
}

resource "aws_vpc_security_group_egress_rule" "facade_to_juice_shop" {
  count                        = local.juice_shop
  security_group_id            = aws_security_group.juice_proof[0].id
  referenced_security_group_id = aws_security_group.juice_shop[0].id
  ip_protocol                  = "tcp"
  from_port                    = 3001
  to_port                      = 3001
}

# Both tasks pull images and write logs through the endpoints; the facade also reads the proof from S3.
resource "aws_vpc_security_group_egress_rule" "target_endpoints" {
  for_each = var.enable_juice_shop ? {
    juice_shop = aws_security_group.juice_shop[0].id
    facade     = aws_security_group.juice_proof[0].id
  } : {}
  security_group_id            = each.value
  referenced_security_group_id = aws_security_group.endpoints[0].id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_egress_rule" "target_s3" {
  for_each = var.enable_juice_shop ? {
    juice_shop = aws_security_group.juice_shop[0].id
    facade     = aws_security_group.juice_proof[0].id
  } : {}
  security_group_id = each.value
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_ecs_task_definition" "juice_shop" {
  count                    = local.juice_shop
  family                   = "${local.name}_juice_shop"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = local.lab_role_arn # pulls the image and writes logs; never visible to the app
  # No task_role_arn on purpose (D23): nothing in this task can fetch AWS credentials.

  container_definitions = jsonencode([{
    name             = "juice-shop"
    image            = "${aws_ecr_repository.repo["juice"].repository_url}:${var.image_tag}"
    essential        = true
    user             = "65532" # the image's non root user, stated so the task cannot drift to root
    portMappings     = [{ containerPort = 3001 }]
    logConfiguration = local.target_logs["juice"]
  }])
}

resource "aws_ecs_task_definition" "juice_proof" {
  count                    = local.juice_shop
  family                   = "${local.name}_juice_proof"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = local.lab_role_arn
  task_role_arn            = local.lab_role_arn # reads the ownership proof object

  container_definitions = jsonencode([{
    name                   = "juice-proof"
    image                  = "${aws_ecr_repository.repo["juice-proof"].repository_url}:${var.image_tag}"
    essential              = true
    readonlyRootFilesystem = true
    portMappings           = [{ containerPort = 3000 }]
    environment = [for k, v in {
      AWS_REGION              = var.region
      JUICE_SHOP_PROOF_BUCKET = data.aws_s3_bucket.artifacts.bucket
      JUICE_SHOP_PROOF_KEY    = "targets/juice-shop-verification.txt"
      JUICE_SHOP_BACKEND      = "juice-shop.ush.internal:3001"
    } : { name = k, value = v }]
    logConfiguration = local.target_logs["juice-proof"]
  }])
}

resource "aws_ecs_service" "juice_shop" {
  count           = local.juice_shop
  name            = "${local.name}_juice_shop"
  cluster         = aws_ecs_cluster.targets[0].id
  task_definition = aws_ecs_task_definition.juice_shop[0].arn
  launch_type     = "FARGATE"
  desired_count   = 1
  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.juice_shop[0].id]
    assign_public_ip = false
  }
  depends_on = [aws_vpc_endpoint.interface, aws_vpc_endpoint.s3] # image pulls and logs need them
  service_registries {
    registry_arn = aws_service_discovery_service.juice_shop[0].arn
  }
}

resource "aws_ecs_service" "juice_proof" {
  count           = local.juice_shop
  name            = "${local.name}_juice_proof"
  cluster         = aws_ecs_cluster.targets[0].id
  task_definition = aws_ecs_task_definition.juice_proof[0].arn
  launch_type     = "FARGATE"
  desired_count   = 1
  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.juice_proof[0].id]
    assign_public_ip = false
  }
  depends_on = [aws_vpc_endpoint.interface, aws_vpc_endpoint.s3]
}
