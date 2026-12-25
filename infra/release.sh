#!/usr/bin/env bash
# Puts one version live: database first, then files, then programs. The new programs are
# tried before anyone uses them, and the old ones come back if errors start.
# Usage: infra/release.sh <tag>. Needs the settings from `terraform output github_variables`.
# shellcheck disable=SC2016,SC2034 # AWS queries hold ` and $; go_live reads `old` by name
set -euo pipefail
tag=$1
: "${APP_URL:?}" "${AWS_REGION:?}" "${IMAGE_STORE:?}" "${STATIC_BUCKET:?}" "${DATABASE_HOST:?}"
WATCH_MINUTES=${WATCH_MINUTES:-10}
programs=(web api worker planner)
work=$(mktemp -d)
declare -A old new
trap 'rm -rf "$work"' EXIT

image() { [[ $1 == planner ]] && echo "$IMAGE_STORE/kshetra/worker:$tag" || echo "$IMAGE_STORE/kshetra/$1:$tag"; }

refuse_critical_flaws() {
  local name count
  for name in web api worker; do
    aws ecr wait image-scan-complete --repository-name "kshetra/$name" --image-id "imageTag=$tag"
    count=$(aws ecr describe-image-scan-findings --repository-name "kshetra/$name" \
      --image-id "imageTag=$tag" --query 'imageScanFindings.findingSeverityCounts.CRITICAL || `0`')
    if [[ $count != 0 ]]; then
      echo "The $name image has $count critical flaws. Nothing was changed." >&2
      exit 1
    fi
  done
}

# The new tables must also work with the old programs, which are still live at this moment.
update_database() {
  local token
  token=$(aws rds generate-db-auth-token --hostname "$DATABASE_HOST" --port 5432 --username postgres)
  PGPASSWORD=$token docker run --rm --entrypoint alembic \
    -e PGPASSWORD -e PGSSLMODE=verify-full -e PGSSLROOTCERT=/etc/ssl/kshetra-ca.pem \
    -e PGCONNECT_TIMEOUT=40 \
    -e "MIGRATION_DATABASE_URL=postgresql+psycopg://postgres@$DATABASE_HOST:5432/postgres" \
    "$(image api)" -c backend/alembic.ini upgrade head
}

# Old files stay, because pages that are already open still ask for them.
upload_static_files() {
  local container
  container=$(docker create "$(image web)")
  docker cp "$container:/app/.next/static" "$work/static"
  docker cp "$container:/app/public/maplibre" "$work/maplibre"
  docker rm "$container" > /dev/null
  aws s3 sync "$work/static" "s3://$STATIC_BUCKET/_next/static" \
    --cache-control "public,max-age=31536000,immutable" --only-show-errors
  aws s3 sync "$work/maplibre" "s3://$STATIC_BUCKET/maplibre" \
    --cache-control "public,max-age=86400" --only-show-errors
}

publish() {
  local name=$1 function="kshetra-$1"
  aws lambda update-function-code --function-name "$function" --image-uri "$(image "$name")" > /dev/null
  aws lambda wait function-updated-v2 --function-name "$function"
  new[$name]=$(aws lambda publish-version --function-name "$function" --query Version --output text)
  aws lambda wait published-version-active --function-name "$function" --qualifier "${new[$name]}"
  old[$name]=$(aws lambda get-alias --function-name "$function" --name live \
    --query FunctionVersion --output text)
}

# Asks the new version one question directly, while users are still on the old one.
try_program() {
  local name=$1 event=$2 answer="$work/$1.json" error
  error=$(aws lambda invoke --function-name "kshetra-$name" --qualifier "${new[$name]}" \
    --cli-binary-format raw-in-base64-out --payload "$event" \
    --query FunctionError --output text "$answer")
  if [[ $error != None ]] || { [[ $name =~ ^(web|api)$ ]] && ! grep -q '"statusCode": *200' "$answer"; }; then
    echo "The new $name does not work. Users are still on the old version." >&2
    head -c 2000 "$answer" >&2
    exit 1
  fi
}

page() {
  printf '{"version":"2.0","routeKey":"$default","rawPath":"%s","rawQueryString":"","headers":{"host":"check"},"requestContext":{"http":{"method":"GET","path":"%s","protocol":"HTTP/1.1","sourceIp":"127.0.0.1","userAgent":"release"},"stage":"$default","timeEpoch":0},"isBase64Encoded":false}' "$1" "$1"
}

go_live() { # $1: the name of a list of versions, `new` or `old`
  local -n versions=$1
  local name
  for name in "${programs[@]}"; do
    aws lambda update-alias --function-name "kshetra-$name" --name live \
      --function-version "${versions[$name]}" > /dev/null
  done
}

watch_errors() {
  local minute state
  for ((minute = 0; minute < WATCH_MINUTES; minute++)); do
    sleep 60
    state=$(aws cloudwatch describe-alarms --alarm-names kshetra-api-errors \
      --query 'MetricAlarms[0].StateValue' --output text)
    if [[ $state == ALARM ]]; then
      go_live old
      echo "Errors started, so the old version is back." >&2
      exit 1
    fi
  done
}

refuse_critical_flaws
update_database
upload_static_files
for name in "${programs[@]}"; do publish "$name"; done
try_program web "$(page /login)"
try_program api "$(page /health)"
try_program worker '{"Records":[]}'
go_live new
if ! curl --fail --silent --show-error --max-time 40 --output /dev/null "$APP_URL/login"; then
  go_live old
  echo "The link does not open, so the old version is back." >&2
  exit 1
fi
echo "Version $tag is live at $APP_URL. Watching for errors for $WATCH_MINUTES minutes."
watch_errors
