# Phase 4-1 통합 QA 및 브라우저 인수 검증

검증일 2026-12-08 KST. 대상은 `demo-post-recovery` v1.0이다.

## 시작 기준점

- 실제 체크아웃 `D:\Project\polytech_aiAgent`. 바탕화면의 `Project.lnk`가 `D:\Project`를 가리킨다. 브랜치 `feature/post-recovery-simulation`, HEAD `2148f7353fa3de18ed9914ada42fdcad7008b78e`.
- 시작 시 추적 파일 수정 34개와 미추적 파일 31개에 Phase 3-1~3-6 변경이 누적되어 있었다. 스테이징된 변경은 없었다. 시작 시 `git diff --check`와 `git diff --cached --check`는 통과했다. Git의 LF/CRLF 변환 안내가 있었다.
- 체크포인트에 HEAD, 파일 목록, Git 추적 변경 패치, 31개 미추적 소스·테스트·문서 tar를 저장하고 tar 항목 수를 검증했다. 디렉터리는 이 채팅의 산출물 폴더 아래 `phase-4-1-baseline`이다. Git 인덱스나 브랜치를 변경하지 않았고 비밀 설정 파일은 체크포인트에서 제외했다.
- 참고 범위는 [패키지 안내](../README.md), [마스터](../00_MASTER.md), [관측 계약](../01_EVIDENCE.md), [SOP](../02_SOP.md), [단계 프롬프트](../03_PHASE_PROMPTS.md), [인수 기준](../04_ACCEPTANCE.md), Phase 3-1~3-6 보고서다. Compose, Playwright, Runner, Scheduler, MCP, Discord의 실행 경로와 테스트를 대조했다.

## 격리 환경과 시나리오 접근

Compose 프로젝트 `polytech-post-phase41`, Nginx는 `127.0.0.1:18241`에 바인딩했다. PostgreSQL 17에 pgvector 0.8.7을 적용했고 Alembic head는 `0013_post_action_rejection`이다. DB명 `polytech_post_recovery_qa`, DB/SOP 전용 볼륨은 해당 Compose 프로젝트에 속한다. 기존 18087 QA와 별도로 실행했다.

| 서비스 | 확인 |
|---|---|
| 프런트엔드·Nginx | Node.js 24 이미지의 TypeScript와 Vite 빌드 성공. 정적 자산을 Nginx에서 제공했고 `nginx -t`, 프록시 `/health` HTTP 200을 확인했다. |
| FastAPI | Compose healthcheck 정상. 컨테이너 내부 `/api/v1/ready` HTTP 200. 프록시의 동일 경로는 기존 설정에 따라 404다. |
| DB·마이그레이션 | DB healthy, 마이그레이션 종료 코드 0. 시드 2회 및 시나리오 `is_published=false`를 확인했다. |
| AI 분석·지식 색인·평가 | 기존 worker 컨테이너에 각각의 큐를 사용했다. Fake 프로파일로 승인 SOP 6개 색인 완료를 확인했다. POST 평가는 기존 계약대로 규칙 평가를 사용한다. |
| Playwright | Playwright 1.57.0으로 Windows의 Edge와 고정 Chromium Headless Shell을 실행했다. |

QA 준비 CLI가 전용 DB 이름, 시뮬레이션 모드, 소유자 연결, Fake 공급자, 시나리오 미발행 상태와 SOP 색인 완료를 검사한다. CLI는 합성 교육생별로 기존 `clone_seed`를 호출한다. 브라우저는 일반 로그인과 ‘진행 중인 실습 계속하기’ 링크를 사용한다. 공개 카탈로그는 비공개 상태를 유지하며 일반 계정의 시작 요청은 404를 반환했다. 운영 배포나 발행, 실제 Gemini 호출, 스케줄 변경, 외부 알림 전송은 수행하지 않았다.

## 결함과 수정

| 우선순위 | 재현 및 수정 |
|---|---|
| P0 · 내부 감사 정보 노출 | 정상 Resolve 이후 평가 타임라인에 전원 순번과 내부 revision을 담은 `boot_context`가 포함됐다. 공통 이벤트 직렬화가 승인된 관측과 기록만 내보내게 수정했다. DB 감사 기록은 유지하도록 백엔드 단언을 추가했다. |
| P1 · 가상 조치 버전 충돌 | 동일 회차를 두 탭에서 열고 한 탭에서 조치하면 다른 탭은 409를 받은 뒤에도 이전 버전을 계속 사용했다. 서버 응답의 최신 버전으로 티켓·호스트·조치 목록을 갱신한다. |
| P1 · 보류 인계 입력 | POST 실습의 보류 티켓에 재확인 시각 편집 UI가 없었다. 기존 PATCH 계약으로 KST 재확인 시각을 저장하도록 연결했다. |
| P1 · 업무 정보 입력 초기화 | 가상 조치 직후 담당자·승인 정보를 편집하는 동안 앞선 버전 조회가 폼을 갱신해 값을 초기화했다. 업무 정보 폼의 버전이 티켓 버전에 맞을 때 편집하도록 했다. |
| P1 · 평가 목록 상태 | 평가 요약은 준비됨인데 티켓 목록은 평가 대기에 머물렀다. 규칙 상태가 바뀌면 티켓 목록을 다시 가져오도록 수정했다. |

이번 수정은 위 애플리케이션 파일, 공개 응답 회귀 단언, 신규 QA Compose 설정·준비 CLI·Playwright 설정과 스펙에 해당한다. Phase 3 변경은 초기 패치와 파일 목록으로 구분했다.

## 재현 명령

PowerShell에서 저장소 루트 기준으로 실행한다. 테스트용 빈 env 파일을 사용한다. 명령의 자격 증명은 저장소 Compose가 제공하는 합성 로컬 기본값이며, 브라우저용 비밀번호는 실행 시 메모리에서 생성한다.

```powershell
$env:WINDOWS_QA_PROJECT = 'polytech-post-phase41'
$env:APP_PORT = '18241'
$env:APP_ORIGIN = 'http://127.0.0.1:18241'
$env:AGENT_PROVIDER = 'fake'
$env:GEMINI_API_KEY = ''
$phase41Env = New-TemporaryFile
$qa = @('--context','desktop-linux','compose','--env-file',$phase41Env.FullName,
  '-p',$env:WINDOWS_QA_PROJECT,'-f','compose.yaml','-f','compose.windows-qa.yaml',
  '-f','compose.post-recovery-qa.yaml')
docker @qa build api nginx test
docker @qa up -d --no-build --wait --wait-timeout 90 nginx worker
docker @qa run --rm -T --no-deps -e APP_DB_USER=postgres -e APP_DB_PASSWORD=local-owner-password test python -m tests.qa_seed_post_recovery --apply
$env:PHASE41_PREFIX = 'phase41-' + [guid]::NewGuid().ToString('N').Substring(0,12)
$env:PHASE41_PASSWORD = [guid]::NewGuid().ToString('N')
docker @qa run --rm -T --no-deps -e APP_DB_USER=postgres -e APP_DB_PASSWORD=local-owner-password -e PHASE41_PASSWORD test python -m tests.qa_provision_post_runs $env:PHASE41_PREFIX
$env:QA_BASE_URL = $env:APP_ORIGIN
$env:PHASE41_BROWSER_CHANNEL = 'msedge'
Push-Location frontend
npm ci
node node_modules/@playwright/test/cli.js test -c playwright.post.config.ts --list
node node_modules/@playwright/test/cli.js test -c playwright.post.config.ts
Pop-Location
```

준비 CLI는 색인 중이면 실패한다. 색인이 끝난 뒤 같은 명령을 다시 실행한다. PostgreSQL 백엔드 회귀는 브라우저 DB와 별도 Compose 프로젝트에서 실행했다.

```powershell
$backend = @($qa)
$backend[6] = 'polytech-post-phase41-tests'
docker @backend build migrate test
docker @backend run --rm -T test python -m pytest -p no:cacheprovider --tb=short -q tests/test_post_recovery.py tests/test_post_safety.py tests/test_post_hardware.py tests/test_post_verification.py tests/test_post_support.py tests/test_post_evaluation.py
```

기본 앱 및 운영 도구는 별도 `compose.yaml` 프로젝트에서 위 6개 POST 파일을 제외하고 `python -m pytest -p no:cacheprovider --tb=short -q`로 실행했다. 운영 도구는 고정된 `ops/requirements.txt`, `ops/requirements-discord.txt`를 설치한 테스트 이미지에서 실행했다. 코퍼스는 새 `compose.yaml + compose.corpus.yaml` 프로젝트에서 `python -m tests.qa_seed_corpus --apply --verify` 및 `python -m pytest -p no:cacheprovider --tb=short -q tests/test_corpus_actions.py`를 실행했다. 코퍼스 시드는 별도 루프백 origin을 요구한다.

## 브라우저 경로 및 결과

[POST 인수 스펙](../../../frontend/e2e-post/post-recovery.spec.ts)을 Microsoft Edge에서 7개 모두 실행했다. 7 passed, 0 skipped, 2.8분.

| 경로 | 실제 결과 |
|---|---|
| A · 정상 복구 | 통과. Bot 인수, BMC·POST·SEL 관측, 동일 호스트 이력 및 승인 SOP 검색·열람·조치 연결, 안전 확인과 재장착, 새 부팅의 장애 지속, 예비 DIMM 호환성, 교체 및 POST·인벤토리·SEL·OS 정상화, OOS 상태, 작업 메모와 Resolve, 보조·이전 완료 티켓, 인계 확정과 직접 해결 평가를 확인했다. 새로고침 뒤 평가를 다시 조회했다. |
| B · 적절한 미해결 인계 | 통과. SEL을 먼저 조회하는 진단 순서, 안전한 재장착, 장애 지속, 담당자와 승인 기록, 보류 사유와 재확인 시각, 인계 확정 및 미해결 인계 판정을 확인했다. 장애 이해·조치 영역은 충족, 복구 영역은 보완 필요였다. |
| C · 차단과 수정 | 통과. 장비 전원 ON, 격리 누락, ESD 누락, 이전 세션 확인의 재사용을 차단했다. 조건 수정 후 조치, 평가 이력의 수정 근거, 두 탭의 VERSION_CONFLICT 409와 새로고침 없이 재시도 성공을 확인했다. |
| D · 호환성과 격리 | 통과. 부적합 용량·속도·Rank·Timing 비교는 성공한 학습 조치로 반환됐다. UI에서 잘못된 부품의 교체가 교육적 409로 차단됐고, 적합 부품도 다시 호환성을 확인한 뒤 교체할 수 있었다. 성공한 회차에서만 재고가 소진됐다. 별도 교육생의 회차·호스트·티켓·부품 및 자료·인계·평가 접근 요청은 404였다. 로그아웃 후 독립 회차로 다시 로그인했다. |
| E · 키로와 SOP | 통과. Fake 검색에서 연속 미적중, 상황 힌트 세 단계, 직접 정답 요청에 대한 관측 중심 안내, 승인 SOP 비교·선택·문서 이동, 작업 취소 후 워크플로 종료를 확인했다. 정상 진전 및 정상화 후 개입 억제와 교육 거절 중복 기록은 POST 백엔드 회귀에서 확인했다. |
| F · 검증·기록 누락 | 통과. 버튼과 서버가 검증 누락, 작업 메모 누락을 각각 차단했다. 기술 복구 증거가 없는 보조 티켓의 Resolve는 기존 상태 전이로 저장되며 평가가 기술 복구 근거 미확인으로 분류했다. |
| F2 · 근거 부족과 보조 티켓 누락 | 통과. 진단 근거를 확보하지 않은 실습을 확정했고 보조 미해결 티켓을 QA 세션의 인계 선택에서 제외했다. 미포함 경고와 보완 필요, 진단 미관측을 검증했다. |

- 초기 티켓과 조치 카탈로그, 성공·교육 거절 조치 응답, 이벤트 목록, 티켓 업무 이력, 평가 상세 응답에서 내부 시나리오 필드와 미관측 결과의 노출을 검사했다. 공개 관측 ID, 확인 이후의 부품 정보, 평가 근거 링크는 유지했다. POST 작업 이력에 표시되는 이전 부팅의 관측과 현재 정상화 판정을 구분했다.
- 브라우저 컨텍스트는 학습자 소유권, 비공개 시작 거절 및 독립 재고를 확인했다. 범위가 다른 학습 근거 연결, 분석 도구와 키로 컨텍스트, 승인 SOP 범위는 POST 백엔드 통합 테스트에서 추가 확인했다.
- 최종 기본 탭의 콘솔 런타임 오류와 HTTP 5xx는 0건이었다. 로그인 페이지의 사전 세션 조회 401, 회차 경계의 404, 교육적 거절 및 버전 충돌 409는 예상된 응답이었다. 두 번째 탭과 직접 API 호출은 각 테스트에서 상태 코드와 오류 코드를 단언했다.

## 회귀와 Runner

| 검증 | 실제 결과 |
|---|---|
| POST 백엔드 통합 | 초기 새 DB 56 passed. 공개 응답 수정 후 새 DB 56 passed(201.25초). 중간에 이전 DB를 재사용하자 합성 SOP 본문 해시 중복과 테스트 데이터 의존 실패가 발생해 전용 DB를 새로 만들었다. |
| 기본 앱 및 기존 평가 | 163 passed, 9 skipped(165.08초) |
| 선택형 코퍼스 | 12 passed. 16개 회차와 시나리오, 80개 티켓, 20개 SOP, 101개 청크, 상위 5개 적중 20개, 분석 컨텍스트 60건. 첫 실행의 origin 검사를 새 루프백 주소로 충족한 뒤 재실행했다. |
| 운영 도구 포함 회귀 | 초기 175 passed, 9 skipped. 공개 응답 수정 후 175 passed, 9 skipped(228.59초). Python 3.12 Discord 의존성의 `audioop` 사용 중단 경고 1건. |
| 기존 Smoke | 서비스·교육 로그인·티켓·승인 SOP 읽기 1 passed. |
| 기존 Playwright 회귀 | 개별 스펙 직접 실행으로 40 passed, 3 skipped. 시스템 27 passed·3 skipped, 기존 교육 Phase 4 1 passed, Phase 5 8 passed, 코퍼스의 키로 스펙 4 passed. 정적 서비스에서 시간 초과했던 지연 회차 테스트는 개발 빌드의 두 번의 요청을 전제로 한다. Vite QA에서 해당 테스트와 Nginx 제한 테스트를 각각 재실행해 2 passed를 확인했다. |
| Node.js 24 | QA 컨테이너의 TypeScript 및 Vite 빌드 성공. |

Runner의 `qa-smoke`와 `regression`을 Git Bash에서 직접 실행하자 `flock` 부재로 둘 다 종료 코드 75였다. Ubuntu WSL 명령도 이 호스트에서 시작하지 못했다. Linux 격리 컨테이너에서 Runner CLI를 실제 실행했을 때 두 모드는 로컬 Docker CLI가 없는 준비 단계에서 종료 코드 1, `status=failed`, `total=0`을 저장했다. `run.log`가 있었고 Playwright의 `results.json`은 없었다. Runner 단위 테스트와 스펙의 직접 브라우저 실행 결과를 위 표에 반영했다. Linux 서비스가 기동부터 정리까지 실행하는 전체 경로는 이 호스트에서 미검증이다.

## 사용성 기준값

| 기준 | A 정상 복구 | B 미해결 인계 |
|---|---:|---:|
| 실행된 가상 조치·메모 | 31 | 16 |
| 포인터 클릭 중 버튼 클릭 | 45 | 24 |
| 전체 포인터 클릭 | 55 | 29 |
| 경로 이동·새로고침·앵커 이동 포함 | 15 | 7 |
| 경로 변경, 연속 같은 경로 제외 | 11 | 5 |
| 변경된 텍스트 입력 | 7 | 6 |
| 동일 텍스트 재입력 | 2 | 0 |
| POST·SEL 관측 | POST 3 · SEL 3 | POST 2 · SEL 2 |
| 준비·안전 조치 | 7 | 5 |
| 전원 관련 조치 | 8 | 4 |
| 키로 맞춤 제안·실제 요청 | 0 · 0 | 0 · 0 |
| Playwright 실행 시간 | 36.7초 | 17.2초 |

A에서는 조치를 저장한 뒤 재조회하는 티켓·조치 요청이 최대 828ms와 825ms였다. B에서는 가상 조치 조회 또는 실행이 최대 491ms, 티켓 조회가 475ms였다. A에서 SOP를 원문 화면에서 읽고 돌아온 뒤 동일 검색어로 다시 검색했다. 같은 관측을 중복 실행한 기록은 A·B 대표 경로에서 없었다.

브라우저에서 기록한 포인터 클릭만 집계했다. 키보드 선택, `fill`, 자동 네비게이션과 백엔드 전용 거절 확인은 클릭 집계에서 제외했다. 이전 부팅과 현재 부팅의 POST·SEL은 서로 다른 관측이다. Playwright 시간에는 브라우저 대기와 단언이 포함된다. 입력 문구가 동일하게 바뀐 횟수만 계측해, 작업 메모와 인계 요약의 의미상 중복은 별도로 검토했다. 장비의 OOS 유지·잔여 위험은 메모와 인계 모두에서 다시 입력했다. 준비·안전 화면과 복원·재인가 연계, 관측 이력의 탐색 밀도를 P2 후보로 기록했다.

## 증거와 진입 판단

- 브라우저 안전·권한 및 인계·평가의 완료 조건을 충족했다. 확인된 P0/P1은 수정하고 재검증했다. 최종 백엔드 회귀 결과와 남은 확인 사항을 함께 기준으로 **Phase 4-2의 격리 Gemini 검증 진입 가능**.
- 실제 Gemini 검증, TLS 스테이징, 외부 Discord/MCP 서비스와 스케줄의 실연결, Linux Runner 전체 경로, 사람의 실제 실습 시간은 이번 실행에 포함되지 않았다. 키로 안전 메시지와 화면 오류의 시각적 중복을 정량으로 따로 측정하지 않았다. 이미 확보한 POST 백엔드 결과는 정상 진전 이후 개입 억제, 동일 요청의 중복 위반 방지, 정상화 후 진단 개입 종료를 확인했다.
- 채팅 산출물 폴더의 `phase41-browser-final/results.json`, `phase41-browser-metrics.json`, `phase41-services.txt`, `phase41-post-pytest-fresh.log`, `phase41-basic-pytest.log`, `phase41-baseline-pytest-final.log`, `phase41-corpus-pytest.log`, `phase41-runner-results.log`에 증거를 저장했다.

주요 QA 서비스는 18241에 유지했다. 단계별 회귀 전용 컨테이너는 검증 후 중지했고 볼륨을 보존했다. 신규 POST 브라우저 설정의 trace·스크린샷·동영상은 비활성화했다. 합성 계정 정보와 인증 데이터가 포함될 수 있는 원본 실패 캡처는 공유용 증거에서 제외했다. 공개 가능한 실행 기록은 실행별 상태, 마스킹한 HTTP 기록 및 계측 집계다.
