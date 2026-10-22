#!/usr/bin/env bash
# Build and push sast, pentest and api images to ECR. Run after terraform apply.
# Usage: scripts/push_images.sh [sast|pentest|api ...]   (default: all)
set -euo pipefail
cd "$(dirname "$0")/.."
REGION="${AWS_REGION:-us-east-1}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
TAG="${IMAGE_TAG:-latest}"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"

declare -A FILES=([sast]=workers/sast/Dockerfile [pentest]=workers/pentest/Dockerfile [api]=services/api/Dockerfile)
for name in "${@:-sast pentest api}"; do
  for n in $name; do
    docker build --platform linux/amd64 -f "${FILES[$n]}" -t "$REGISTRY/ush/$n:$TAG" .
    docker push "$REGISTRY/ush/$n:$TAG"
  done
done
