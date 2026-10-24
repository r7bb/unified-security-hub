#!/usr/bin/env bash
# Package each Lambda with a copy of ush_core. Terraform zips build/<name>/.
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf build && mkdir -p build
for fn in dispatcher processor reaper webhook; do
  mkdir -p "build/$fn"
  cp services/$fn/*.py "build/$fn/"
  cp -r core/ush_core "build/$fn/ush_core"
done
find build -name "__pycache__" -prune -exec rm -rf {} +
echo "built: $(ls build)"
