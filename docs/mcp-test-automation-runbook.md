# MCP 테스트 자동화 런북

## 설치와 등록

Ubuntu 또는 Windows의 WSL2에서 저장소 루트를 사용한다. Linux Docker Engine 또는 Docker Desktop의 WSL 통합, Compose v2, Bash, flock, curl, GNU timeout, Python 3.11 이상을 준비한다. 전체 회귀의 Phase 5는 호스트 Node와 설치된 프런트엔드 npm 의존성을 사용하며 Chromium은 Docker 이미지에서 실행한다. Windows 네이티브에서는 [기존 PowerShell 절차](TEST_PLAN.md)로 Playwright를 실행할 수 있고, MCP와 Scheduler는 WSL2 또는 Ubuntu 작업 호스트에서 실행한다.

```bash
python3 -m venv .venv-ops
.venv-ops/bin/python -m pip install -r ops/requirements.txt
docker build -f frontend/Dockerfile.playwright -t dco-playwright:1.57.0 frontend
(cd frontend && npm ci)
codex mcp get dco_playwright
```

WSL에서 Docker host networking 지원을 확인하고, Windows PowerShell에서 `wsl --distribution Ubuntu-24.04`로 진입해 동일 설치와 실행 명령을 사용한다.

신뢰한 프로젝트의 [.codex/config.toml](../.codex/config.toml)이 로컬 서버를 등록한다. Codex를 저장소 루트에서 다시 시작해 `/mcp`에 도구 3개가 표시되는지 확인한다. 데스크톱에서도 같은 로컬 프로젝트를 열고 MCP 설정과 실행 환경을 확인한다. Windows 데스크톱에서 사용자 설정에 수동 등록해야 하는 경우 로컬 경로가 올바른지 확인하고, WSL2 내부에서 CLI를 실행하는 구성을 우선 사용한다. 도구 승인은 대화형 클라이언트에서 표시될 때 처리한다. [Codex MCP 설정](https://developers.openai.com/codex/mcp)

## 실행

```bash
.venv-ops/bin/python -m ops.test_runner run smoke qa
.venv-ops/bin/python -m ops.test_runner run regression qa
.venv-ops/bin/python -m ops.test_runner get run-REPLACE_WITH_32_HEX_DIGITS
python3 -m unittest ops.test_automation -v
```

Codex에서 “DCO Ticket Assistant의 핵심 기능을 QA에서 테스트해 줘”라고 요청하고 `run_smoke_test`의 실행 ID를 확인한다. “QA에서 전체 회귀를 실행하고 실패 항목을 정리해 줘”는 `run_regression_test`를 사용한다. “실행 ID의 결과와 오류 원인을 확인해 줘”는 `get_test_result`와 [dco-testing](../.agents/skills/dco-testing/SKILL.md) 절차를 사용한다. 새 실행이 진행 중이면 같은 실행 ID를 조회한다.

결과는 기본적으로 `~/.local/state/dco-playwright`에 저장된다. 다른 위치는 `DCO_TEST_STATE_DIR`로 설정하고 디렉터리 권한을 0700으로 유지한다. 배포·수동·예약 실행은 동일 상태 디렉터리를 사용한다. 다음 실행에서 14일이 지난 결과와 알림 억제 기록을 정리한다. 기본 QA 포트 18095가 사용 중이면 `DCO_TEST_QA_PORT`에 빈 루프백 포트를 지정한다. 주소 풀이 부족한 환경은 [기존 QA 네트워크 설정](playwright-operations.md)의 `DCO_TEST_QA_NETWORKS`를 사용한다. 비정상 종료 후 남은 Compose 자원은 해당 실행의 고유 프로젝트명과 Docker 라벨을 확인한 후 QA 자원만 수동 정리한다.

운영 Smoke는 전용 합성 교육 계정과 기존 회차를 [기존 Smoke 환경 파일](playwright-operations.md)에 설정한 후 `python3 -m ops.test_runner run smoke production`으로 확인한다. 운영 브라우저는 로그인 세션 생성과 조회만 수행한다.

## Scheduler와 SMTP

cron 작업은 해당 작업 계정으로 실행한다. 운영 타이머를 활성화하기 전에 같은 계정과 환경으로 수동 실행하여 결과와 알림을 확인한다. 기존 `dco-playwright.timer`가 활성화되어 있으면 같은 Smoke를 두 스케줄에서 실행하지 않도록 등록 상태를 확인한다. `crontab -e`에서 시간표와 저장소 경로를 배포 환경에 맞춰 등록한다. 해제할 때는 해당 줄을 삭제하고 `crontab -l`로 확인한다.

```cron
*/15 * * * * cd /absolute/path/my-service && /usr/bin/bash -c 'set -a; source "$HOME/.config/dco-playwright/runner.env"; set +a; exec .venv-ops/bin/python -m ops.test_runner run smoke production --retry-once'
```

`runner.env`는 실행 계정이 소유한 0600 파일로 관리한다. `ALERT_ENABLED=true`, `SMTP_HOST`, `SMTP_PORT`(기본 587), 필요시 `SMTP_USERNAME`과 `SMTP_PASSWORD`, `ALERT_FROM`, `ALERT_TO`를 설정한다. 주소는 관리자가 지정한다. `ALERT_ENABLED=dry-run`은 이메일 대신 `alert-preview.txt`를 남긴다. `--retry-once`는 실패·시간 초과·실행 오류 뒤 최대 한 번 다시 실행하며, 결과의 `recheck_of`가 최초 실행을 가리킨다. 전체 회귀는 배포 후 또는 관리자 요청 시 QA에서 수동 실행한다.

## 오류 대응과 데모 복원

`result.json`과 실패 테스트를 조회하고 해당 실행의 `run.log`, Playwright JSON, Trace 및 스크린샷을 비교한다. QA Trace는 로컬에서 `npx playwright show-trace <trace.zip>`으로 연다. 환경, 테스트, 서비스 원인을 분리하고 수정 권한과 영향 범위를 확인한다. 승인된 개발 환경에서 수정한 다음 원래 검증 조건으로 다시 실행한다.

발표에서는 전용 루프백 QA의 합성 교육 계정과 회차로 읽기 Smoke를 한 번 통과시킨다. 별도 0600 Smoke 파일에서 `DCO_SMOKE_RUN_ID`만 존재하지 않는 정상 형식의 UUID로 바꾸고, `ALERT_ENABLED=dry-run` 상태로 동일 스펙을 호출한다. 이 시연에서 `production` 별칭은 기존 배포용 읽기 프로필을 뜻하며 출처는 전용 루프백 QA다. 실패 상세와 알림 초안을 확인하고 다시 실행해 중복 억제를 확인한다. 원래 합성 UUID를 복원한 뒤 같은 MCP 도구를 호출해 통과를 확인한다. 시연이 끝나면 격리 프로젝트와 전용 볼륨을 정리한다.

시연용 전용 회차를 CLI로 준비할 때는 저장소 루트에서 아래 명령을 실행한다. 포트는 비어 있는 루프백 포트를 사용한다. 이전과 같은 경로를 사용하면 시연 계정과 보고서를 혼동할 수 있으므로 새 상태 디렉터리를 사용한다.

```bash
umask 077
export APP_PORT=18115 APP_ORIGIN=http://127.0.0.1:18115
export APP_TRAINING_REGISTRATION=1 AGENT_PROVIDER=fake GEMINI_API_KEY=
demo_project="dco-mcp-demo-$(date +%s)"
demo() {
  docker compose --env-file /dev/null -p "$demo_project" -f compose.yaml -f compose.override.yaml "$@"
}
demo up --build --wait nginx worker
demo exec -T worker python -m app.simulation.learning_materials --operator demo
demo build test
demo_run=$(demo run --rm --no-deps -T -e APP_TRAINING_REGISTRATION=1 test python -m tests.qa_ops_smoke)
export DCO_TEST_STATE_DIR=$(mktemp -d)
export DCO_SMOKE_ENV_FILE="$DCO_TEST_STATE_DIR/smoke.env" ALERT_ENABLED=dry-run
write_demo_settings() {
  printf '%s\n' "DCO_SMOKE_ORIGIN=$APP_ORIGIN" DCO_SMOKE_USERNAME=synthetic-ops-smoke \
    DCO_SMOKE_PASSWORD=synthetic-ops-smoke-password "DCO_SMOKE_RUN_ID=$1" > "$DCO_SMOKE_ENV_FILE"
}
write_demo_settings "$demo_run"
```

이 환경을 상속받은 Codex에서 `run_smoke_test(environment="production")`의 통과를 확인하고, `write_demo_settings 00000000-0000-4000-8000-000000000001`로 장애를 유도한다. 복원은 `write_demo_settings "$demo_run"`을 실행한 뒤 같은 MCP 도구로 확인한다. 시연 종료 시 `demo down --volumes --remove-orphans`로 해당 시연 자원을 정리한다.

## Discord의 원격 테스트

같은 Runner 상태 디렉터리에 연결할 때 권한이 설정된 로컬 Relay를 사용한다. Bot과 같은 상태 디렉터리를 공유하는 대신 Runner가 게시한 정제 결과를 읽게 한다. Windows 네이티브 브라우저 절차와 기존 Codex 프로젝트 등록은 그대로 사용할 수 있다. [Discord 설정, systemd 및 시연](discord-operations-runbook.md)
