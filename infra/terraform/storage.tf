# Created by scripts/bootstrap_state.sh (`make state`), not here: Learner Lab denies the
# object lock read that the aws_s3_bucket resource always makes (docs/DECISIONS.md D24).
# Terraform owns the settings below; `make destroy` leaves the bucket and its objects.
data "aws_s3_bucket" "artifacts" {
  bucket = "${local.name}-artifacts-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = data.aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket                = data.aws_s3_bucket.artifacts.id
  expected_bucket_owner = data.aws_caller_identity.current.account_id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket                = data.aws_s3_bucket.artifacts.id
  expected_bucket_owner = data.aws_caller_identity.current.account_id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket                = data.aws_s3_bucket.artifacts.id
  expected_bucket_owner = data.aws_caller_identity.current.account_id
  rule {
    id     = "delete-uploads"
    status = "Enabled"
    filter {
      prefix = "uploads/"
    }
    expiration {
      days = var.upload_retention_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
  }
}

# Browser uploads with presigned POST. Tighten allowed_origins to the ALB URL once it exists.
resource "aws_s3_bucket_cors_configuration" "artifacts" {
  bucket                = data.aws_s3_bucket.artifacts.id
  expected_bucket_owner = data.aws_caller_identity.current.account_id
  cors_rule {
    allowed_methods = ["POST", "GET"]
    allowed_origins = ["*"]
    allowed_headers = ["*"]
    max_age_seconds = 600
  }
}

resource "aws_dynamodb_table" "jobs" {
  name         = "${local.name}_jobs"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "job_id"

  attribute {
    name = "job_id"
    type = "S"
  }
  attribute {
    name = "project_branch"
    type = "S"
  }
  attribute {
    name = "created_at"
    type = "S"
  }

  global_secondary_index {
    name            = "by_project_branch"
    hash_key        = "project_branch"
    range_key       = "created_at"
    projection_type = "ALL"
  }
}

resource "aws_dynamodb_table" "targets" {
  name         = "${local.name}_targets"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "target_id"

  attribute {
    name = "target_id"
    type = "S"
  }
}

resource "aws_dynamodb_table" "findings" {
  name         = "${local.name}_findings"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "project_branch"
  range_key    = "fingerprint"

  attribute {
    name = "project_branch"
    type = "S"
  }
  attribute {
    name = "fingerprint"
    type = "S"
  }
}
