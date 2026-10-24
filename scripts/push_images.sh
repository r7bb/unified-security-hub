#!/usr/bin/env bash
# Build and push sast, pentest and api images to ECR. Run after terraform apply.
# Usage: scripts/push_images.sh [sast|pentest|api ...]   (default: all)
# Works with the bash 3.2 that ships with macOS (no associative arrays).
set -euo pipefail
cd "$(dirname "$0")/.."

dockerfile_for() {
  case "$1" in
    sast) echo workers/sast/Dockerfile ;;
    pentest) echo workers/pentest/Dockerfile ;;
    api) echo services/api/Dockerfile ;;
    *) echo "unknown image '$1', use sast, pentest or api" >&2; return 1 ;;
  esac
}

IMAGES="${*:-sast pentest api}"
for n in $IMAGES; do dockerfile_for "$n" >/dev/null; done # fail fast before logging in

REGION="${AWS_REGION:-us-east-1}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
TAG="${IMAGE_TAG:-latest}"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"

for n in $IMAGES; do
  docker build --platform linux/amd64 -f "$(dockerfile_for "$n")" -t "$REGISTRY/ush/$n:$TAG" .
  docker push "$REGISTRY/ush/$n:$TAG"
done
