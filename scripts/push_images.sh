#!/usr/bin/env bash
# Build and push sast, pentest, api, and web images to ECR. Run after terraform apply.
# Usage: scripts/push_images.sh [sast|pentest|api|web|fake ...]   (default: sast pentest api web)
# `fake` builds workers/fake and pushes it as ush/sast, so the SAST task runs it (A4, A7).
# FAKE_MODE=report (default), crash or hang picks its behaviour.
# Works with the bash 3.2 that ships with macOS (no associative arrays).
set -euo pipefail
cd "$(dirname "$0")/.."

dockerfile_for() {
  case "$1" in
    sast) echo workers/sast/Dockerfile ;;
    pentest) echo workers/pentest/Dockerfile ;;
    api) echo services/api/Dockerfile ;;
    web) echo dashboard/Dockerfile ;;
    fake) echo workers/fake/Dockerfile ;;
    juice) echo workers/juice_shop/Dockerfile ;;
    juice-proof) echo workers/juice_shop/proxy.Dockerfile ;;
    *) echo "unknown image '$1', use sast, pentest, api, web, fake, juice or juice-proof" >&2; return 1 ;;
  esac
}

# Build context: the repo root, except the console, which builds from dashboard/.
context_for() {
  case "$1" in
    web) echo dashboard ;;
    *) echo . ;;
  esac
}

# ECR repository: the fake worker stands in for the SAST image.
repo_for() {
  case "$1" in
    fake) echo sast ;;
    *) echo "$1" ;;
  esac
}

IMAGES="${*:-sast pentest api web}"
for n in $IMAGES; do dockerfile_for "$n" >/dev/null; done # fail fast before logging in

REGION="${AWS_REGION:-us-east-1}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
TAG="${IMAGE_TAG:-latest}"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"

for n in $IMAGES; do
  image="$REGISTRY/ush/$(repo_for "$n"):$TAG"
  if [ "$n" = fake ]; then
    docker build --platform linux/amd64 --build-arg "FAKE_MODE=${FAKE_MODE:-report}" -f "$(dockerfile_for "$n")" \
      -t "$image" "$(context_for "$n")"
  else
    docker build --platform linux/amd64 -f "$(dockerfile_for "$n")" -t "$image" "$(context_for "$n")"
  fi
  docker push "$image"
done
