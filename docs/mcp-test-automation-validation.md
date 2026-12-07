# MCP 테스트 자동화 검증

검증 환경은 Ubuntu 26.04.1, Docker 29.10.0, Codex CLI 0.171.0, MCP Python SDK 1.27.0, Playwright 1.57.0, Phase 5 호스트 Node v24.23.0이다. 2026-12-07에 합성 계정과 전용 PostgreSQL 볼륨으로 실행했다. 실행 ID의 원본 요약과 산출물은 검증 호스트의 비공개 디렉터리에 보관했다.

## 기존 Skill과 제품 회귀

| 항목 | 관찰한 결과 |
| --- | --- |
| 개발 Skill 자동 선택 | Codex 자연어 요청에서 도구명을 지정하지 않고 `dco-testing`과 `get_test_result`를 선택했다. 해당 조회 도구를 이번 검증 호출에만 승인한 실행에서 조회가 성공했다. |
| 이미지 패키징과 로딩 | 새 Ubuntu QA 워커 런타임 이미지에서 서비스 Skill 6개의 `SKILL.md` 존재와 실제 `load_skill` 성공, 개정 지문 6개를 확인했다. 별도 운영 호스트의 배포 이미지와 동작은 확인이 필요하다. |
| 실제 Gemini 인계 | DB 없이 실행한 첫 합성 인계에서 `TOOL_UNAVAILABLE`과 `AI_INVALID_OUTPUT`을 관찰했다. 합성 DB에 연결한 전용 워커에서 재실행해 Gemini 모델 호출 5회, `shift-handover` 로딩, 구조화된 인계 강조점 1개 및 근거가 확인된 후속 작업 1개를 검증했다. |
| Gemini Embedding 및 RAG | 첫 검색 시도는 `EMBEDDING_UNAVAILABLE`에서 종료됐다. 격리 워커 안에서 재실행한 결과 합성 메모리 질문에서 사고 2건과 SOP 1건(0.8283)을 검색했다. 무관한 한국어·영어 질문은 결과 0건이었다. 관련 Gemini 분석은 SOP, 과거 장애, 티켓 상세·이력을 인용했고 무관한 분석은 근거를 주장하지 않았다. |
| 실제 Gemini 키로 | 합성 코퍼스에서 기존 승인 스펙의 대표 두 경로를 실행했다. 사용자 승인 뒤 인수인계 화면 이동과 POST/BMC 일반 안내가 모두 Gemini 실행 모드로 검증됐다. 전체 Gemini 워크플로 및 자율 개입은 별도 검증 범위다. |
| Fake/PostgreSQL | `python -m pytest -p no:cacheprovider -q -rs` 163개 통과, 코퍼스 전용 9개 건너뜀. |
| 자동화 단위 검증 | `python3 -m unittest ops.test_automation -v` 4개 통과. 실제 자식 프로세스의 짧은 타임아웃과 종료, 결과 저장, 비정상 종료 판별, 원시 오류 제거, 알림 전송 실패 후 결과 보존을 검증했다. |

Gemini 재검증은 키를 워커에만 제공한 전용 합성 환경에서 수행한다. [합성 코퍼스 Gemini 절차](synthetic-operations-corpus.md)에 따라 벡터를 재생성하고, `app.handover.smoke`의 구조화 결과와 `companion-actions.spec.ts`의 한 가지 대표 승인 흐름을 확인한다. 실제 SMTP 수신, 공개 HTTPS 운영 대상, Windows WSL2와 데스크톱 실행, 운영 cron 활성화는 이 검증에 포함되지 않았다.

## 기존 Playwright 구조

| 위치 | 범위 및 실행 |
| --- | --- |
| `frontend/e2e-ops/service.spec.ts`, `playwright.ops.config.ts` | 운영 또는 QA 읽기 Smoke. Docker Playwright 이미지, 직렬 Chromium, JSON 출력. 실패 진단 화면의 스크린샷·Trace를 보존한다. |
| `frontend/e2e/`, `playwright.config.ts` | `npm run test:e2e`로 운영 티켓·SOP·분석·인계, 키로 UI 및 실제 공급자 선택형 스펙을 실행한다. Fake, 합성 코퍼스, Gemini 스위치에 따라 범위가 달라진다. |
| `frontend/e2e-training/`, `playwright.training.config.ts` | 가상 조치, 교대 인계, 가입, 격리, 평가·완료, 오류 시나리오. Phase 5는 테스트 코드에서 고유 QA Compose 프로젝트를 제어한다. |
| `playwright.regression.config.ts` | 기존 스펙을 시스템·Phase 4·코퍼스·Phase 5로 실행하면서 JSON, 실패 Trace 및 스크린샷을 저장한다. Gemini 전용 스펙은 기본 Fake에서 조건부 건너뜀이다. |

시스템 회귀는 `qa_roster`를 사용해 합성 회차를 새로 만든다. 코퍼스 회귀는 `qa_seed_corpus --apply --verify`로 합성 회차와 SOP를 준비한다. Phase 5는 합성 SOP를 준비한 뒤 스펙별 계정과 회차를 사용한다. 각 스위트의 DB 및 SOP 볼륨은 해당 QA 프로젝트 소유이며 그 스위트 종료 시 제거된다.

## MCP와 Scheduler

공식 SDK stdio 클라이언트로 `initialize`가 프로토콜 `2025-11-25`를 반환하는 것을 확인했다. `tools/list`에서 세 도구와 입출력 스키마를 받았다. 회귀의 production 인자, command·URL 추가 인자, 배열 타입 인자, 경로 이동 형식의 ID, 존재하지 않는 ID를 각각 호출해 오류 응답을 확인했다. 실행 직후 두 번째 시작 요청은 활성 실행 잠금에 의해 차단됐다. `get_test_result`는 실행 중과 완료 상태를 조회했다.

Codex 프로젝트 설정을 통해 `codex mcp get dco_playwright --json`에서 활성 stdio 등록을 확인했다. app-server의 `mcpServerStatus/list`가 현재 세션의 도구 세 개를 반환했다. `mcpServer/tool/call`에서 회귀를 실제 시작하고, 진행 상태 및 잘못된 운영 회귀 요청의 오류 응답을 확인했다. 별도의 `codex exec --json` 자연어 실행에서 모델이 도구명을 지정하지 않은 핵심 기능 요청을 받아 `run_smoke_test(environment=qa)`를 선택했다. `run-83c46420f14743978e5b4ce7d3340ecc`를 반환했고, 저장된 보고서에서 Smoke 1개 통과를 확인했다. 별도의 자연어 실행에서 `get_test_result` 자동 선택과 호출 성공을 확인했다.

Scheduler와 같은 직접 CLI 진입점인 `python3 -m ops.test_runner run smoke qa`에서 `run-e2947d6e6aa641adb132204583198993`이 1개 통과했다. 구성 누락으로 시작 실패를 유도한 별도 CLI 검증에서 `--retry-once`가 정확히 한 번 재검증했으며, 두 번째 보고서와 Dry Run에 재검증 사실이 기록됐다.

## 회귀에서 발견한 실행 및 스펙 문제

최종 회귀 `run-afa4f4e2cdd3474ca6e451778119df39`는 **42개 통과, 실패 0개, 건너뜀 1개**로 종료됐다. 시스템 29개, Phase 4 1개, Phase 5 8개, 코퍼스 4개가 통과했고 Fake 실행에서 Gemini 전용 스펙 1개를 건너뛰었다. 전체 소요 시간은 416.75초다. 별도 Codex app-server 세션에서 이 ID를 다시 조회해 저장 보고서와 구조화 결과가 같은지 확인했다.

- 호스트 Chromium으로 Phase 5를 직접 실행했을 때 브라우저 프로세스가 충돌했다. 호스트는 기존 QA 제어 명령을 유지하고, 브라우저는 고정 Playwright 이미지의 일회용 루프백 연결로 옮겼다.
- 시스템 Nginx 테스트 직후 Phase 4 로그인에서 HTTP 429를 확인했다. Phase 4를 자체 Compose 프로젝트로 분리한 뒤 1개가 통과했다. 기본 시스템 스위트와 로그인 제한 검증도 실행했다.
- 키로 인계 대기 테스트에서 React 개발 모드가 같은 발신 인계 요청을 두 번 발생시키는 것을 Trace로 확인했다. 준비 여부를 확인할 때 해당 요청을 모두 지연시킨 뒤 해제하도록 변경했고, 코퍼스 스위트 4개가 통과했다.
- Phase 5 승인 철회 스펙이 티켓 안의 예전 SOP 링크 위치에서 시간 초과됐다. 현재 승인 SOP 목록에서 합성 파일의 ID와 링크 주소를 대조하도록 갱신했다. 모바일 스펙은 실습 화면이 렌더링된 뒤 첫 Tab을 보내도록 수정했다. 직접 주소·검색·평가 근거의 철회 조건과 첫 Tab으로 본문 이동 링크에 접근하는 조건을 유지했다.
- 재개 당시 작업 트리에 추가된 소개 화면에서 키로 버튼이 아래의 링크에 포인터를 전달하는 동작을 확인했다. 두 드래그 스펙이 키로 버튼이 실제로 입력을 받을 수 있는 지점을 사용하도록 수정하고, 키로 미리보기 영역과 교육 사이드바를 구분했다. 두 스펙을 각각 재실행해 통과했다.

## 격리 장애 시연

| 실행 | 실제 결과 |
| --- | --- |
| `run-4403b82fa4634b2b9436984eee6260f2` | QA 루프백을 향한 읽기 Smoke. 존재하지 않는 합성 회차 UUID로 티켓 목록 단계 1개 실패. 진단 Trace와 PNG가 보존됐고 이메일 Dry Run이 생성됐다. |
| `run-80ee58de189a4739b7d268d675a42656` | 동일 조건에서 다시 1개 실패. 알림은 `suppressed`로 기록됐다. |
| `run-e473dcf08c35457d9afec7a96b879079` | 올바른 합성 회차 UUID를 복원한 뒤 같은 MCP Smoke 1개 통과. |

Codex 자연어 실패 조사에서 `dco-testing`을 적용해 첫 번째 실행을 조회하고 티켓 목록 단계 실패를 확인했다. 장애 원인은 시연에서 바꾼 합성 회차 환경값으로 확인했으며 복원 뒤 스펙의 검증 조건을 유지한 채 다시 실행했다. 공개 환경은 변경하지 않았다.

## 교수 대상 시연 순서

1. Codex에서 도구 목록과 입력 스키마를 연다. 자연어로 QA Smoke를 요청하고 반환된 ID를 조회한다.
2. [런북](mcp-test-automation-runbook.md)의 전용 루프백 회차 오류를 재현한다. 실패 결과, 진단 화면과 Dry Run을 보여 준다.
3. 관리자 요청으로 `dco-testing`을 적용해 첫 실패 근거를 확인한다. 올바른 회차를 복원해 새 실행 ID가 통과하는 것을 보여 준다.
4. CLI 예약 경로와 Codex 관리자 대응 경로를 각각 실행한다. 실제 Gemini·SMTP·운영 환경 검증 범위는 위 표와 구분해 설명한다.

## Discord 원격 운영 검증

Ubuntu에서 `discord.py 2.7.1`, MCP SDK 1.27.0과 Codex CLI 0.171.0을 사용했다. Discord Gateway에서 설정 채널을 확인하고 길드 명령 7개를 등록했다. 운영자가 실제 채널에서 `/status`를 실행하고 응답을 확인했다. 최초 표시된 실패는 2026-12-07의 의도된 격리 QA 장애다.

| 경로 | 확인 결과 |
| --- | --- |
| Discord 전송과 권한 | Runner의 실패 요약을 실제 Discord API가 수락했다. 모의 상호작용에선 지정 사용자만 처리하고 다른 서버·채널·계정 및 DM을 거부했다. |
| Bot과 MCP | Bot과 동일한 클라이언트에서 Unix Relay를 통과해 stdio `initialize`, `tools/list`, `tools/call`을 실행했다. 운영 회귀, 잘못된 ID와 동시 시작을 차단했다. 로컬 Relay 종료 뒤 다시 기동하여 재연결을 확인했다. |
| 정상 Smoke | `run-7c885c56c5db489bb9eefb7c186858d7` 1개 통과. |
| 의도된 오류 | 등록된 합성 회차 설정으로 `run-2c2953b4f3864afbbc24a38440e3cd03` 1개 실패. 티켓 목록 오류가 정제 요약으로 게시됐고 실제 Discord 발송 기록이 남았다. |
| 실제 Codex | 임시 작업 공간과 읽기 전용 옵션의 실제 `codex exec`에서 `dco-testing` 내용을 사용해 `configuration_error`, `invalid_qa_round`, `restore_qa_smoke_config`의 구조화 결과를 확인했다. 정책에서 다른 작업, 다른 실행 ID, 임의 명령 필드를 거부했다. |
| 관리자 승인 흐름 | 모의 Discord 승인에서 첫 계획을 거절해 QA 설정을 유지했다. 새 계획 `586934c42afe47f584ec87f784b52357`을 승인하고 실제 QA 설정 복원과 MCP 재검증을 수행했다. `run-53940bfb309f4d2cb35106403890f796`은 1개 통과했다. |
| 자동화 단위 검증 | 기존 Runner 4개와 새 Discord 운영 8개가 통과했다. 승인 만료·재사용·대상 변경, 중복 복구, 거절·재검증 실패, 알림 장애·중복 억제, 정제 필드와 Slash Command 등록을 확인했다. |
| Ubuntu 구성 | 실행 경로를 검증 호스트 경로로 바꾼 두 systemd 예제가 `systemd-analyze verify`를 통과했다. 운영 유닛 설치·활성화와 공개 Smoke 및 SMTP 실발송은 별도 확인이 필요하다. |

실제 Discord `/analyze`의 첫 시도는 오류 응답으로 종료됐다. 명령 처리기에 실제 Codex·MCP를 연결한 재현을 통과한 뒤, 운영자가 실제 Discord에서 같은 요청을 다시 실행해 QA 설정 오류, 확인된 티켓 목록 실패, 격리 QA 설정 복원 제안을 확인했다. 신규 실제 Discord `/smoke`는 `run-a0f3788e03be400a9e3c3b446a57ee82`를 반환해 합성 회차 오류를 다시 재현했다.

실제 Discord 승인 시연에서 `/analyze`, `/recover`, 승인 버튼을 사용했다. 계획 `c4746cd666284dfc9a4f9f0ee0c2eab7`의 원본 장애 ID는 `run-a0f3788e03be400a9e3c3b446a57ee82`다. 동일 원인의 알림은 `suppressed`로 기록됐다. 승인 뒤 합성 QA 스위치를 복원했고, 운영자가 Discord에서 재검증 ID `run-0d582211d19d4b21bd2716865957a4fb`를 확인했다. MCP 결과 1개 통과와 감사 기록 `verified: passed`를 대조했다. 이미 확인된 합성 회차 오류는 검증된 분류만 받도록 출력 스키마를 좁히고 Codex 출력 검증 실패 시 한 번 재시도한다.

첫 전체 회귀 `run-dba08913dd874f778b95d5e4ff6f654f`는 41개 통과·1개 실패·1개 건너뜀이었다. 실패 Trace에서 규칙 평가가 아직 대기 중인 상태를 확인했다. 승인 철회 스펙에 규칙 평가 준비 상태 확인을 추가하고 기존 사고 근거 URL과 철회 조건은 유지했다. Scheduler CLI에서는 동일 실패의 Discord 게시 기록과 SMTP Dry Run, 1회 재검증을 함께 확인했다.

최종 Discord MCP Client 회귀 `run-369f9a7c460c4443af63739a6d0d4ed3`는 **42개 통과, 실패 0개, 건너뜀 1개**로 종료됐다. 별도 기존 Codex stdio Client에서 실제 Discord 복구 실행을 조회해 1개 통과를 확인했다.
