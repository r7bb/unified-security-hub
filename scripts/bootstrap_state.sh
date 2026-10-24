#!/usr/bin/env bash
# Create the Terraform state bucket for this AWS account, once (docs/DECISIONS.md D19).
# It lives outside the main stack, so `make destroy` never deletes it. Safe to run again.
# Works with the bash 3.2 that ships with macOS.
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
BUCKET="ush-tfstate-$ACCOUNT"

if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "state bucket $BUCKET already exists"
else
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
  echo "created state bucket $BUCKET"
fi

# Re-applied every run so a bucket made by hand ends up configured the same way.
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket "$BUCKET" \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
echo "state bucket ready: $BUCKET (versioned, encrypted, public access blocked)"
