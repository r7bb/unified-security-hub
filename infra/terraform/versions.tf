terraform {
  required_version = ">= 1.11" # S3 native state locking (use_lockfile)

  # State lives in S3, one bucket per AWS account (docs/DECISIONS.md D19).
  # `make init` passes the bucket: ush-tfstate-<account id>, made by scripts/bootstrap_state.sh.
  backend "s3" {
    key          = "ush/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 5.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.4" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "unified-security-hub", Course = "CS6620" }
  }
}
