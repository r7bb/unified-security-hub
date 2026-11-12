#!/usr/bin/env bash
# Create the two buckets that live outside the main stack, once per AWS account. Safe to run again.
#   ush-tfstate-<account>    Terraform state (docs/DECISIONS.md D19)
#   ush-artifacts-<account>  uploads and raw reports (D24). Learner Lab denies
#                            s3:GetBucketObjectLockConfiguration, which the aws_s3_bucket
#                            resource always reads, so Terraform looks this bucket up and
#                            manages only its settings.
# `make destroy` deletes neither bucket and runs this again to restore their settings. Works with the bash 3.2 that ships with macOS.
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"

ensure_bucket() {
  local bucket="$1" out
  # --expected-bucket-owner makes every call fail on a bucket another account owns (a squatted name).
  if out="$(aws s3api head-bucket --bucket "$bucket" --expected-bucket-owner "$ACCOUNT" 2>&1)"; then
    echo "bucket $bucket already exists"
  elif echo "$out" | grep -q "404\|Not Found"; then
    aws s3api create-bucket --bucket "$bucket" --region "$REGION" --object-ownership BucketOwnerEnforced \
      $([ "$REGION" = us-east-1 ] || echo "--create-bucket-configuration LocationConstraint=$REGION") >/dev/null
    echo "created bucket $bucket"
  else
    echo "bucket $bucket exists but this account ($ACCOUNT) does not own it or cannot reach it: $out" >&2
    exit 1
  fi
  # Public access first, then the rest. Re-applied every run, so a bucket made by hand, or one whose
  # settings `make destroy` removed, ends up configured the same way.
  aws s3api put-public-access-block --bucket "$bucket" --expected-bucket-owner "$ACCOUNT" \
    --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  aws s3api put-bucket-versioning --bucket "$bucket" --expected-bucket-owner "$ACCOUNT" \
    --versioning-configuration Status=Enabled
  aws s3api put-bucket-encryption --bucket "$bucket" --expected-bucket-owner "$ACCOUNT" \
    --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
  echo "bucket ready: $bucket (public access blocked, versioned, encrypted)"
}

ensure_bucket "ush-tfstate-$ACCOUNT"
ensure_bucket "ush-artifacts-$ACCOUNT"
