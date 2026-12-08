# DCO 테스트 자동화 아키텍처

DCO Ticket Assistant의 기존 브라우저 검증을 Codex와 Ubuntu의 정기 작업에서 같은 명령으로 실행한다. 수업에서는 표준 도구 호출, 결과 조회, 이메일 알림, 관리자 요청형 오류 대응을 하나의 실행 ID로 추적한다.

Gemini Function Calling은 서비스 에이전트가 모델에게 보여 준 함수 선언으로 티켓·SOP 등 업무 자료를 조회한다. 서비스가 도구 인자와 접근 범위를 검사하고 AgentRun에 기록한다. MCP는 Codex와 별도의 로컬 테스트 프로세스가 도구 목록, JSON 스키마, 호출 및 결과를 교환하는 프로토콜이다. 테스트 MCP의 세 도구는 테스트 실행과 결과 요약을 처리한다.

```mermaid
flowchart LR
  C[Codex CLI 또는 데스크톱] -->|MCP stdio| M[Python MCP SDK]
  M --> R[공통 Test Runner]
  S[Ubuntu cron] -->|CLI| R
  R --> P[기존 Playwright 실행 스크립트]
  P --> Q[전용 Fake Compose QA]
  P --> O[운영 로그인 및 조회 Smoke]
  R --> F[비공개 결과 및 진단 산출물]
  R --> E[SMTP 또는 Dry Run]
  F --> D[관리자 요청과 dco-testing Skill]
  D --> C
```

Codex가 `python -m ops.mcp_server`를 시작하고 stdin/stdout으로 MCP 메시지를 교환한다. 공식 Python SDK 1.27.0은 기존 클라이언트와 검증한 stdio 및 입출력 스키마 지원 때문에 `ops/requirements.txt`에 별도 고정했다. FastAPI 가동 여부와 별개로 도구를 탐색하거나 QA를 띄울 수 있다. 실행은 분리된 로컬 프로세스가 이어받으며 MCP 응답은 즉시 실행 ID를 반환한다. CLI는 같은 모듈로 실행 후 종료 코드를 반환한다. [공식 SDK 1.27.0](https://pypi.org/project/mcp/1.27.0/)

| 도구 | 입력 | 동작 |
| --- | --- | --- |
| `run_smoke_test` | `environment` 선택, `qa` 기본값 또는 `production` | QA는 600초, 운영은 150초 한도 |
| `run_regression_test` | `environment` 선택, `qa`만 허용 | 격리 Fake QA에서 2,100초 한도 |
| `get_test_result` | `run_id` 필수, `^run-[0-9a-f]{32}$` | 진행 또는 최종 결과 반환 |

도구 입력에서 URL, 파일 경로와 추가 필드를 거부한다. 출력은 상태, 실행 ID, 대상, 테스트 유형, UTC 시각, 소요 시간, 통과·실패·건너뜀·재시도 통과 수, 실패 테스트명과 진단 요약, 보고서 및 산출물의 상대 경로를 포함한다. 발견된 Playwright 스펙만 집계한다. 시작 단계에서 실패하면 테스트 수는 0으로 기록한다. 중복 실행은 자동화 파일 잠금과 배포 스크립트의 공용 잠금으로 차단한다. 타임아웃 시 프로세스 그룹을 종료하고 최대 45초 동안 정리를 기다린다. 결과 기록 전에 워커가 비정상 종료된 경우 다음 조회에서 `interrupted`로 확정한다.

기존 Smoke 스펙은 health, 교육생 로그인, 목록, 티켓 상세, 승인 SOP 목록·원문과 브라우저 오류를 확인한다. 동일 origin에서 GET/HEAD와 로그인 POST만 허용한다. QA Smoke는 이 스펙을 실행하기 전에 격리 DB에 합성 계정·회차·SOP를 준비한다. 운영 Smoke 설정은 운영자가 지정한 합성 전용 계정·회차를 사용한다. 격리 회귀는 기본 업무·키로 UI, Phase 4, 합성 코퍼스, Phase 5로 나뉜다. 로그인 제한을 의도적으로 소진하는 시스템 스펙과 교육 실습 가입은 별도 QA 스택을 사용한다. 각 스위트는 새 Docker Compose 프로젝트와 볼륨을 사용하며 종료 시 해당 자원만 정리한다. Phase 5의 기존 Docker 제어는 호스트 Playwright가 수행한다. Chromium은 일회용 루프백 WebSocket으로 연결된 Playwright 이미지에서 실행하며 브라우저 컨테이너에 Docker 소켓을 전달하지 않는다.

MCP와 알림에는 제한된 요약만 제공한다. 로컬 Playwright 원본과 QA Trace는 운영자 계정의 비공개 디렉터리에 보관한다. QA Trace에는 일회용 합성 세션 정보가 있을 수 있다. 운영 Smoke는 인증 브라우저의 Trace와 스크린샷을 끄고 별도 진단 화면만 캡처한다. SMTP는 STARTTLS 이후 발송하며, 동일 환경·스위트·실패 요약에 대한 성공 발송 또는 Dry Run은 1시간 동안 억제한다. 알림 전에 결과를 저장한다. 복구는 [dco-testing](../.agents/skills/dco-testing/SKILL.md)을 읽은 Codex가 관리자 요청으로 시작한다.

## Discord 원격 운영

Discord Bot은 Gateway에서 Slash Command와 버튼을 받고 Guild·Channel·User를 검사한다. Bot 계정의 MCP SDK 클라이언트는 권한이 설정된 Unix 소켓을 통해 Runner 계정의 기존 stdio 서버에 연결한다. 기존 Codex 프로젝트의 직접 stdio 연결과 Scheduler의 직접 CLI 실행도 유지한다. Relay는 TCP나 HTTP 포트를 열지 않는다. 각 호출은 새 MCP 세션을 사용하고 장기 테스트는 실행 ID로 조회한다.

Runner는 별도 디렉터리에 정제 요약을 원자적으로 게시한다. Bot은 그 요약을 읽어 Discord 발송 상태를 별도로 기록한다. SMTP는 기존 Runner 경로에서 처리한다. Discord 전달 실패 후에도 테스트 결과와 SMTP 처리는 유지된다. 원본 Playwright 로그·Trace는 Runner 계정의 상태 디렉터리에 남는다.

분석은 허용된 요약 필드만 임시 Codex 작업 공간으로 넘긴다. 분석기는 분류, 추정 원인과 권고 작업을 열거형 JSON으로 돌려주며 Bot은 고정 문구로 표시한다. 모델 출력과 QA 상태가 일치할 때만 복구 계획을 만들고, 요청자의 5분 단일 사용 승인으로 처리한다. QA 재실행과 등록된 합성 회차 오류 설정 복원만 허용한다. 재검증 통과를 복구 완료로 기록하고 계획·승인·실행·검증은 로컬 JSONL에 기록한다. [Discord 운영 런북](discord-operations-runbook.md)
