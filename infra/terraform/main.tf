# AWS Academy Learner Lab: we cannot create IAM roles, so every service uses LabRole.
data "aws_caller_identity" "current" {}

data "aws_iam_role" "lab" {
  name = "LabRole"
}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

resource "random_id" "suffix" {
  byte_length = 3
}

locals {
  name         = var.name_prefix
  suffix       = random_id.suffix.hex
  lab_role_arn = data.aws_iam_role.lab.arn
  subnets      = data.aws_subnets.default.ids
}
