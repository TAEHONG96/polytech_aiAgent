#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

mode=${1:-}
case "$mode" in smoke|verify|deploy|ops-smoke|qa-smoke|regression) ;; *) echo 'Usage: bash infra/playwright/run.sh {smoke|verify|deploy}; automation uses python -m ops.test_runner' >&2; exit 2;; esac
state=${DCO_TEST_STATE_DIR:-"$HOME/.local/state/dco-playwright"}
mkdir -p "$state"
state=$(realpath "$state")
exec 9>"$state/run.lock"
if [[ $mode == ops-smoke || $mode == qa-smoke || $mode == regression ]]; then
  flock -n 9 || exit 75
  docker_endpoint=${DOCKER_HOST:-}
  if [[ -n ${DOCKER_CONTEXT:-} || -z $docker_endpoint ]]; then
    docker_endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
  fi
  if [[ $docker_endpoint != unix:///* ]]; then
    echo 'Automation requires a local Linux Docker socket.' >&2
    exit 2
  fi
elif [[ $mode == smoke ]]; then
  if ! flock -n 9; then echo 'Smoke skipped because another run holds the lock'; exit 0; fi
else
  flock -w 180 9
fi

find "$state" -maxdepth 1 -type d -name 'run-*' -mmin +20160 -exec rm -rf -- {} +
find "$state" -maxdepth 1 -type f -name 'alert-*' -mmin +20160 -delete
if [[ $mode == ops-smoke || $mode == qa-smoke || $mode == regression ]]; then
  out=${2:?Expected automation run folder}
  [[ $(dirname "$out") == "$state" && $(basename "$out") =~ ^run-[0-9a-f]{32}$ && -d "$out" ]]
else
  out=$(mktemp -d "$state/run-$(date -u +%Y%m%dT%H%M%SZ)-$mode-XXXXXX")
fi
echo "Artifacts $out"
exec 3>&1
exec >>"$out/run.log" 2>&1
start=$SECONDS
runner="dco-browser-${out##*-}"
runner=${runner,,}
image=dco-playwright:1.57.0
qa_project=
qa=()
browser_started=0

cleanup_qa() {
  if (( ${#qa[@]} )); then
    "${qa[@]}" logs --no-color --tail 150 > "$out/$qa_project-services.log" 2>&1 || true
    "${qa[@]}" down --volumes --remove-orphans --rmi local || return 1
    qa=()
    qa_project=
  fi
}

finish() {
  local result=$?
  trap - EXIT
  if (( browser_started )); then docker rm -f "$runner" >/dev/null 2>&1 || true; fi
  if ! cleanup_qa && (( result == 0 )); then result=1; fi
  printf 'type=%s ended=%s duration_seconds=%s exit=%s\n' "$mode" "$(date -u +%FT%TZ)" "$((SECONDS - start))" "$result" \
    | tee "$out/status"
  case "$mode" in smoke|verify|deploy) cat "$out/status" >&3 ;; esac
  exit "$result"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
printf 'type=%s started=%s\n' "$mode" "$(date -u +%FT%TZ)"

browser() {
  local suite=$1 limit=13m
  shift
  if [[ $suite == smoke ]]; then limit=130s; fi
  mkdir -p "$out/$suite"
  browser_started=1
  local config=playwright.ops.config.ts
  if [[ $mode == regression ]]; then config=playwright.regression.config.ts; fi
  timeout --kill-after=10s "$limit" docker run --rm --name "$runner" --network host --shm-size=256m \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -e XDG_CACHE_HOME=/tmp \
    -v "$out/$suite:/artifacts" "$@" "$image" \
    ./node_modules/.bin/playwright test -c "$config" "${browser_specs[@]}"
  browser_started=0
}

smoke_settings() {
  secrets=${DCO_SMOKE_ENV_FILE:-"$HOME/.config/dco-playwright/smoke.env"}
  if [[ ! -f $secrets || $(stat -Lc '%a:%u' "$secrets") != "600:$(id -u)" ]]; then
    echo 'Smoke settings must be owned by the runner and have mode 600.'
    return 2
  fi
}

smoke() {
  local secrets
  smoke_settings
  browser_specs=()
  browser smoke --env-file "$secrets" -e DCO_TEST_MODE=smoke
}

phase5_browser() {
  # Keep the existing QA Docker control in the host test process and use
  # the same Chromium runtime as the other suites, without sharing Docker's socket.
  local path endpoint attempt
  path="/$(cat /proc/sys/kernel/random/uuid)"
  browser_started=1
  docker run --detach --rm --name "$runner" --network host --shm-size=256m \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -e XDG_CACHE_HOME=/tmp "$image" \
    ./node_modules/.bin/playwright run-server --host 127.0.0.1 --port 0 --path "$path" --max-clients 1
  for (( attempt=0; attempt<50; attempt++ )); do
    endpoint=$(docker logs "$runner" | sed -n 's/^Listening on //p')
    if [[ $endpoint =~ ^ws://127[.]0[.]0[.]1:[0-9]+/ && $endpoint == *"$path" ]]; then break; fi
    sleep .2
  done
  if [[ ! $endpoint =~ ^ws://127[.]0[.]0[.]1:[0-9]+/ || $endpoint != *"$path" ]]; then
    echo 'Could not start the loopback Chromium runtime for Phase 5.'
    return 2
  fi
  mkdir -p "$out/phase5"
  (
    cd frontend
    export QA_BASE_URL="$APP_ORIGIN" QA_PHASE5_PROJECT="$qa_project"
    export QA_PHASE5_NETWORKS=${DCO_TEST_QA_NETWORKS:-} DCO_REPORT_DIR="$out/phase5"
    export PW_TEST_CONNECT_WS_ENDPOINT="$endpoint"
    timeout --kill-after=10s 13m ./node_modules/.bin/playwright test -c playwright.regression.config.ts phase5.spec.ts
  )
  docker rm -f "$runner" >/dev/null
  browser_started=0
}

verify() {
  local profile=$1 roster
  qa_project="dco-verify-$profile-${out##*-}"
  qa_project=${qa_project,,}
  if [[ $profile == phase5 ]]; then qa_project="polytech-qa-phase5-${out##*-}"; fi
  export APP_PORT=${DCO_TEST_QA_PORT:-18095}
  if [[ ! $APP_PORT =~ ^[1-9][0-9]{3,4}$ ]] || (( APP_PORT < 1024 || APP_PORT > 65535 || APP_PORT == 8080 )); then
    echo 'QA requires a separate unprivileged loopback port.'
    return 2
  fi
  export APP_ORIGIN="http://127.0.0.1:$APP_PORT"
  export AGENT_PROVIDER=fake GEMINI_API_KEY= APP_TRAINING_REGISTRATION=1
  export APP_PUBLIC_TRAINING_REGISTRATION=0 CORPUS_NGINX_TARGET=training-tunnel
  export APP_AUTH_USERNAME=demo APP_BOOTSTRAP_PASSWORD=local-demo-password
  export POSTGRES_PASSWORD=local-owner-password APP_DB_PASSWORD=local-runtime-password
  export APP_CSRF_SECRET=local-demo-csrf-secret VITE_PUBLIC_DEMO=false
  qa=(docker compose --env-file /dev/null -p "$qa_project" -f compose.yaml -f compose.override.yaml)
  if [[ $profile == corpus ]]; then
    qa+=(-f compose.corpus.yaml)
    if [[ $mode == regression ]]; then export CORPUS_NGINX_TARGET=local; fi
  fi
  if [[ $mode != regression && $mode != qa-smoke ]]; then
    qa+=(-f infra/playwright/compose.verify.yaml)
  fi
  if [[ -n ${DCO_TEST_QA_NETWORKS:-} ]]; then qa+=(-f "$DCO_TEST_QA_NETWORKS"); fi
  "${qa[@]}" up --build --wait --wait-timeout 180 nginx worker
  local nginx
  nginx=$("${qa[@]}" ps -q nginx)
  [[ -n $nginx && $(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$nginx") == "$qa_project" ]]
  [[ $("${qa[@]}" port nginx 80) == "127.0.0.1:$APP_PORT" ]]
  curl --fail --silent --show-error --max-time 10 "$APP_ORIGIN/health"
  if [[ $mode == qa-smoke ]]; then
    "${qa[@]}" exec -T worker python -m app.simulation.learning_materials --operator demo
    "${qa[@]}" build test
    local smoke_run
    smoke_run=$("${qa[@]}" run --rm --no-deps -T -e APP_TRAINING_REGISTRATION=1 test python -m tests.qa_ops_smoke)
    browser_specs=()
    browser smoke -e DCO_TEST_MODE=smoke -e "DCO_SMOKE_ORIGIN=$APP_ORIGIN" \
      -e DCO_SMOKE_USERNAME=synthetic-ops-smoke -e DCO_SMOKE_PASSWORD=synthetic-ops-smoke-password \
      -e "DCO_SMOKE_RUN_ID=${DCO_QA_SMOKE_OVERRIDE:-$smoke_run}"
  elif [[ $profile == phase4 ]]; then
    # The system suite deliberately exhausts the login bucket near its end.
    browser_specs=(phase4.spec.ts)
    browser phase4 -e "QA_BASE_URL=$APP_ORIGIN"
  elif [[ $profile == phase5 ]]; then
    "${qa[@]}" exec -T worker python -m app.simulation.learning_materials --operator demo
    "${qa[@]}" build test
    phase5_browser
  elif [[ $profile == system ]]; then
    "${qa[@]}" exec -T worker python -m app.knowledge.demo
    "${qa[@]}" build test
    roster=$("${qa[@]}" run --rm --no-deps -T test python -m tests.qa_roster --shifts 6)
    mapfile -t shifts < <(python3 -c 'import json,sys; print(*json.load(sys.stdin),sep="\n")' <<< "$roster")
    browser_specs=(system.spec.ts phase4.spec.ts)
    if [[ $mode == regression ]]; then
      browser_specs=(system.spec.ts companion-chat.spec.ts companion-hints.spec.ts companion.spec.ts companion-gemini.spec.ts)
    fi
    browser system -e "QA_BASE_URL=$APP_ORIGIN" -e "QA_SHIFT_ID=${shifts[0]}" \
      -e "QA_APPROVAL_SHIFT_ID=${shifts[2]}" -e "QA_EDIT_SHIFT_ID=${shifts[4]}"
  else
    "${qa[@]}" build test
    "${qa[@]}" run --rm --no-deps -T test python -m tests.qa_seed_corpus --apply --verify
    browser_specs=(companion-actions.spec.ts)
    if [[ $mode == regression ]]; then
      browser_specs+=(companion-tutor.spec.ts companion-workflows.spec.ts companion-workflow-continuity.spec.ts)
    fi
    browser corpus -e "QA_BASE_URL=$APP_ORIGIN" -e QA_ACTION_SMOKE=mock -e QA_TUTOR_SMOKE=mock -e QA_WORKFLOW_SMOKE=mock
  fi
  cleanup_qa
}

if [[ $mode == regression ]] && { ! command -v node >/dev/null || [[ ! -x frontend/node_modules/.bin/playwright ]]; }; then
  echo 'Regression requires host Node.js and npm ci in frontend.'
  exit 2
fi
if [[ $mode != smoke && $mode != ops-smoke ]]; then
  docker build -f frontend/Dockerfile.playwright -t "$image" frontend
fi
if [[ $mode == deploy ]]; then
  smoke_settings
  case "${DCO_DEPLOY_PROFILE:-prod}" in
    prod)
      production=(docker compose --env-file "${DCO_DEPLOY_ENV_FILE:-.env.prod}" -p "${DCO_DEPLOY_PROJECT:-polytech-prod}"
        -f compose.yaml -f compose.prod.yaml)
      ;;
    corpus)
      production=(docker compose --env-file "${DCO_DEPLOY_ENV_FILE:-.env.corpus-public}"
        -p "${DCO_DEPLOY_PROJECT:-polytech-qa-synthetic-corpus}"
        -f compose.yaml -f compose.override.yaml -f compose.corpus.yaml)
      ;;
    *) echo 'Unknown DCO_DEPLOY_PROFILE'; exit 2 ;;
  esac
  if [[ -n ${DCO_DEPLOY_COMPOSE_OVERLAY:-} ]]; then production+=(-f "$DCO_DEPLOY_COMPOSE_OVERLAY"); fi
  "${production[@]}" config --quiet
  deployment_settings=$("${production[@]}" config --format json | python3 -c '
import json, sys
services = json.load(sys.stdin)["services"]
print(services["api"]["environment"]["APP_ORIGIN"], services["worker"].get("environment", {}).get("AGENT_PROVIDER", ""))
')
  read -r deploy_origin build_provider <<< "$deployment_settings"
  smoke_origin=$(sed -n 's/^DCO_SMOKE_ORIGIN=//p' "$secrets" | tail -n 1)
  if [[ -z $smoke_origin || $deploy_origin != "$smoke_origin" ]]; then
    echo 'Smoke origin must match the deployment API origin.'
    exit 2
  fi
  live_worker=$("${production[@]}" ps -q worker)
  if [[ -n $live_worker ]]; then
    live_provider=$("${production[@]}" exec -T worker python -c "import os; print(os.getenv('AGENT_PROVIDER', ''))")
    if [[ $live_provider != "$build_provider" ]]; then
      echo 'Worker provider differs from the running deployment. Check the deployment environment and overlay.'
      exit 2
    fi
  fi
  "${production[@]}" up --build --wait --wait-timeout 180
  "${production[@]}" ps -a
  "${production[@]}" exec -T nginx nginx -t
  "${production[@]}" exec -T api python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=5).close()"
  "${production[@]}" exec -T worker python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8001/health', timeout=5).close()"
  smoke
fi
case "$mode" in
  smoke|ops-smoke) smoke ;;
  qa-smoke) verify smoke ;;
  regression)
    failed=0
    for suite in phase5 system phase4 corpus; do
      # Isolate each suite's errexit and cleanup so later suites can still run.
      set +e
      ( trap finish EXIT; set -e; verify "$suite" )
      code=$?
      set -e
      if [[ $code == 124 || $code == 137 ]]; then failed=124
      elif [[ $code != 0 && $failed == 0 ]]; then failed=1
      fi
    done
    exit "$failed"
    ;;
  *) verify system; verify corpus ;;
esac
