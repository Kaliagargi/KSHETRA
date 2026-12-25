#!/usr/bin/env bash
# Builds the three program images and sends them to the image stores.
# Usage: infra/push-images.sh <image store address> <tag>
set -euo pipefail
cd "$(dirname "$0")/.."
store=$1 tag=$2

# Lambda does not accept images with extra build records, so provenance is off.
build() { docker buildx build --platform linux/arm64 --provenance=false --push "$@"; }

build -t "$store/kshetra/web:$tag" --target lambda web
build -t "$store/kshetra/api:$tag" --target api -f backend/Dockerfile .
build -t "$store/kshetra/worker:$tag" --target worker -f backend/Dockerfile .
