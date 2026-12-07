# Discord 운영 런북

## Discord 애플리케이션

1. Developer Portal에서 애플리케이션과 Bot을 만들고 토큰을 발급한다. Public Bot, Message Content, Server Members, Presence는 끈다. Interactions Endpoint URL은 비워 Gateway에서 상호작용을 받는다.
2. Guild Install에 `bot`과 `applications.commands` 범위를 사용한다. 대상 서버의 전용 운영 채널에서 View Channels, Send Messages, Embed Links, Read Message History만 허용한다. 초대 후 채널 접근이 필요한 운영자로 범위를 제한한다.
3. Discord 개발자 모드를 켜고 서버·채널·운영자 ID를 복사한다. `DISCORD_ALLOWED_USER_IDS`에는 쉼표로 구분한 숫자 ID를 설정한다. 토큰과 실제 ID는 설정 파일에만 기록한다. [Discord 개발자 문서](https://docs.discord.com/developers/interactions/application-commands)

로컬은 `.env.discord.example`을 `.env.discord`로 복사하고 권한을 0600으로 둔다. 운영은 Bot 계정의 `~/.config/dco-playwright/discord.env`를 같은 권한으로 사용한다. 서비스의 `.env`와 Runner의 `runner.env`는 별도다. `DISCORD_ALERT_ENABLED=true`로 Discord 알림을 켠다. `DISCORD_RECOVERY_ENABLED`는 기본값이 false이며, 승인과 권한 테스트를 통과한 QA의 운영자가 별도로 켠다. 토큰을 회전할 때는 Portal에서 재발급하고 파일만 갱신한 뒤 Bot을 재시작한다.

## 로컬 Ubuntu 테스트

```bash
.venv-ops/bin/python -m pip install -r ops/requirements-discord.txt
.venv-ops/bin/python -m unittest ops.test_automation ops.test_discord_operations -v
umask 077
session_dir=$(mktemp -d)
mkdir "$session_dir"/{outbox,runner,bot,demo}
touch "$session_dir/demo/lock"
DCO_TEST_STATE_DIR="$session_dir/runner" DCO_DISCORD_OUTBOX="$session_dir/outbox" \
  DCO_QA_DEMO_DIR="$session_dir/demo" \
  .venv-ops/bin/python -m ops.mcp_bridge serve "$session_dir/mcp.sock"
```

별도 터미널에서 같은 `session_dir`로 Bot을 실행한다. `--gateway-check`는 길드 명령 등록과 채널 확인 후 종료한다. 실제 상호작용을 확인할 때는 이 옵션을 생략한다. 전체 회귀의 Node 및 Docker 준비와 QA 서브넷 설정은 [기존 런북](mcp-test-automation-runbook.md)을 따른다.

```bash
.venv-ops/bin/python -m ops.discord_bot --socket "$session_dir/mcp.sock" \
  --outbox "$session_dir/outbox" --state "$session_dir/bot" --demo-dir "$session_dir/demo"
```

## Ubuntu 서비스 구성

`infra/discord`의 두 systemd 예제를 설치 경로에 맞춘다. 서비스들은 같은 코드와 venv를 읽지만 실행 계정 권한은 다음과 같이 설정한다.

| 대상 | 소유권 및 접근 |
| --- | --- |
| 테스트 계정 `dco-runner` | 그룹 `dco-mcp`, 필요한 Docker 권한. `/var/lib/dco-runner`는 계정 전용 0700. |
| Bot 계정 `dco-discord` | 보조 그룹 `dco-mcp`, Docker 그룹 권한 없음. Bot 토큰과 Codex 인증은 Bot 계정 홈에 보관한다. |
| `/run/dco-mcp/playwright.sock` | Relay가 생성한다. 디렉터리 0750, 소켓 0660. |
| `/var/lib/dco-ops-shared/outbox` | `dco-runner:dco-mcp`, 2750. Runner가 그룹 읽기용 요약을 원자적으로 게시하고 Bot은 읽기만 한다. |
| 선택적인 QA 시연 디렉터리 | `dco-runner:dco-mcp`, 2770. `lock`은 그룹 읽기 가능하게 준비한다. Bot 서비스의 `ReadWritePaths`에 이 디렉터리만 추가하고 `ExecStart`에 `--demo-dir`를 지정한다. Runner의 `DCO_QA_DEMO_DIR`에 같은 경로를 지정한다. |

Runner 환경은 `/etc/dco-playwright/runner.env`에 보관한다. SMTP 보조 알림이 필요하면 기존 SMTP 설정을 여기에 둔다. Scheduler를 같은 Runner 계정으로 실행하고 `DCO_TEST_STATE_DIR`, `DCO_DISCORD_OUTBOX`를 Relay와 일치시킨다. 기존 cron과 timer 중 활성화할 주기를 하나로 정한다. Bot과 Relay는 Gateway 및 로컬 소켓을 사용하므로 인바운드 포트 설정이 필요 없다. [SMTP와 cron 설정](mcp-test-automation-runbook.md)

Bot 호스트에 Codex CLI를 설치하고 Bot 계정의 Codex 인증을 구성한다. 분석은 `OPENAI_API_KEY` 환경 설정 또는 해당 계정이 소유한 파일 기반 Codex 로그인 `auth.json`을 지원한다. 분석 자식은 임시 Codex 홈에 필요한 인증만 넣고 읽기 전용 옵션, 셸·앱·플러그인 비활성화, 제한된 출력 스키마로 실행한다. 운영 보안 정책에 맞게 파일 기반 로그인을 설정한다. [Codex CLI](https://developers.openai.com/codex/cli/reference)

구성을 준비한 뒤 `systemd-analyze verify`로 두 유닛을 검증한다. QA 승인 후 `systemctl enable --now dco-mcp-relay.service dco-discord.service`로 기동하고 `journalctl -u dco-discord.service -u dco-mcp-relay.service`에서 연결 결과를 본다. 긴급 중지 시 `systemctl disable --now dco-discord.service`를 실행한다. 원격 복구만 정지할 때는 `DISCORD_RECOVERY_ENABLED=false`로 바꾸고 Bot을 다시 시작한다. 재시작하면 미완료 승인 버튼은 무효화된다.

## 명령과 시연

| 명령 | 동작 |
| --- | --- |
| `/status` | 최근 저장 결과와 Discord 알림 상태 확인 |
| `/smoke` | QA 또는 운영자가 준비한 읽기 전용 운영 Smoke 시작 |
| `/regression` | 격리 QA 회귀 시작 |
| `/result` | 실행 ID의 진행·완료 상태 조회 |
| `/analyze` | 실패 실행을 읽기 전용 Codex로 분석 |
| `/recover` | 같은 운영자가 만든 QA 분석으로 5분 승인 요청 |
| `/help` | 명령 목록 |

1. 지정 채널에서 `/smoke environment:qa`로 정상 결과를 확인한다.
2. 전용 QA Relay가 시연 디렉터리를 사용 중일 때 다음 명령으로 등록된 합성 회차 오류를 만든다. 운영자가 제공한 임의 UUID를 쓰는 대신 Runner가 지정된 실패 UUID를 적용한다.

   ```bash
   .venv-ops/bin/python -c 'from pathlib import Path; from ops.qa_fault import inject; import sys; inject(Path(sys.argv[1]))' "$session_dir/demo"
   ```

3. QA Smoke를 실행해 실패 알림을 받고 **오류 분석** 버튼을 누른다. `/recover <실패 ID>`에서 분석 근거와 변경 대상을 확인한다.
4. 한 번 거절하면 오류 설정이 유지된다. 다시 `/recover`를 호출해 **승인**하면 지정된 QA 오류 설정만 복원하고 기존 MCP Smoke를 호출한다.
5. 최초 실행 ID, 계획 ID, 재검증 ID와 최종 결과를 대조한다. 재검증 실패 시 수동으로 원인을 조사한다. 운영에 영향을 주지 않는 시연 환경에서만 수행한다.

Bot은 Discord 대신 로컬에서 원본 로그와 Trace를 보관한다. 알림 수신이 확인되지 않으면 Bot 상태의 `.alert-error`와 Runner 결과를 확인한다. SMTP 설정이 켜져 있으면 별도 채널로 알림을 처리하며 Discord 장애가 Runner 상태 저장을 막지 않는다.
