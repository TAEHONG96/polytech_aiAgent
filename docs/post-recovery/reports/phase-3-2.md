# Phase 3-2 구현 및 검증 보고서

기준일 2026-12-08 KST. 작업 브랜치는 feature/post-recovery-simulation, 시작 HEAD는 2148f7353fa3de18ed9914ada42fdcad7008b78e다. 바탕화면의 Project 바로가기가 가리키는 실제 저장소 D:/Project/polytech_aiAgent에서 작업했다. Phase 3-1의 변경과 명세가 시작 시점부터 작업 트리에 있었다. README, 마스터, 관측 계약, SOP 6종, 단계 프롬프트, 인수 계획, Phase 3-1 보고서를 실제 소스 및 Alembic 리비전과 대조했다.

## 기존 엔진 및 DB 구조

| 확인한 기존 계약 | Phase 3-2 적용 |
| --- | --- |
| Scenario.config, ScenarioHost.initial_state, ScenarioTicketTemplate.template_key | 시나리오 키·버전, 원본 메인 티켓 및 연결 호스트를 확인한 뒤 전용 규칙을 적용한다. Phase 3-1 승인과 프로파일을 런타임에서 읽는다. |
| SimulationRunHost의 회차·호스트 복합 키와 state JSONB | 기존 행의 post_recovery 객체에 이번 단계 상태를 저장한다. 시나리오 원본, 기존 회차, 보조 호스트를 일괄 갱신할 필요가 없다. |
| WritableRun의 회차 행 잠금, ticket_by_id의 티켓 행 잠금 | 기존 순서로 잠금을 획득하고 소유권, 회차 활성 상태, 티켓 편집·버전 조건을 거친다. 같은 회차의 전원·물리 조치는 직렬화된다. |
| TicketEvent의 티켓 버전별 유일성, 회차 이벤트 순번 트리거, 회차별 멱등 키와 요청 해시 | 성공과 교육적 거절에 같은 감사 경로를 사용한다. 현재 CHECK 제약은 성공·메모 유형에만 멱등 키를 허용하므로 거절 유형 1개를 추가했다. |
| 기존 가상 조치 카탈로그, readings에 해당하는 응답 observations, 작업 내역 | 기존 URL과 응답을 사용한다. 신규 카탈로그에 목적 그룹과 입력 필드를 선택적으로 추가했다. |

규칙 적용 범위는 비공개 demo-post-recovery v1.0의 INC-BOOT-001과 compute-r03-s12다. 대상 자산은 SIM-SRV-00312다. 승인과 안전 확인은 해당 티켓의 작업 준비이며 보조 티켓에는 이 조치가 나타나지 않는다.

## 구현된 가상 조치

| 논리 코드 | 검증과 결과 |
| --- | --- |
| CHECK_BMC_STATUS | BMC 접근 가능 시 시스템 전원과 PSU A/B 입력을 현재 관측으로 기록한다. 격리 후 신규 조회를 거절하고 기존 관측 영수증을 보존한다. |
| VERIFY_WORK_APPROVAL | 입력 승인 ID와 서버의 APR-POST-001을 비교한다. 원본 티켓 키, 연결 호스트, 자산, 가상 승인 여부, 승인 시각, 승인된 작업 범위가 일치해야 한다. 물리 조치별 범위도 실행 시 재확인한다. |
| VERIFY_TARGET_ASSET | 호스트명과 자산 ID를 함께 대조하고 일치한 대상을 저장한다. |
| VERIFY_SERVICE_IMPACT | 현재 회차 호스트의 OOS 상태와 시나리오의 대체 호스트 운영 전제를 사용해 서비스 영향 확인을 기록한다. |
| POWER_OFF | 승인·대상·서비스 확인 후 시스템을 OFF로 전환한다. PSU 입력과 대기 전원은 유지한다. |
| ISOLATE_POWER | 준비 확인과 시스템 OFF를 검증하고 A/B 입력을 동시에 격리한다. 성공 시 물리 작업 UUID를 생성한다. |
| VERIFY_RESIDUAL_POWER, VERIFY_ESD | 승인·대상·서비스, OFF, A/B 격리와 활성 세션을 확인한다. 확인 결과를 각각 현재 세션 UUID에 연결한다. |
| INSPECT_DIMM | 공통 안전 검증을 통과한 뒤 학습자가 선택한 슬롯이 공개 장비 프로파일에 있는지 확인한다. 성공 영수증에는 해당 슬롯의 CPU·채널·위치와 전기적 상태 미확인을 기록한다. |
| RESTORE_POWER | 승인·대상·서비스 상태와 활성 격리 세션을 검증한다. 원상 복구 대기 작업이 없으면 A/B를 연결하고 세션과 잔류·ESD 확인을 폐기한다. 시스템은 OFF를 유지한다. |
| POWER_ON | 준비 확인, A/B 연결, 종료된 물리 세션, BMC 접근 가능을 확인한다. 시스템을 ON으로 바꾸고 내부 전원 인가 순번을 증가시킨다. 공개 영수증은 BOOT_REQUESTED를 반환한다. |

마스터의 21개 코드 중 위 11개를 연결했다. RESEAT_DIMM과 REPLACE_DIMM은 아래 공통 안전 계약으로 연결할 수 있다. CHECK_POST_LOG, CHECK_BMC_SEL, CHECK_HARDWARE_INVENTORY, LIST_SPARE_DIMMS, VERIFY_DIMM_COMPATIBILITY는 Phase 3-3에서 다룬다. 이후 정상화 검증에는 VERIFY_POST, VERIFY_HARDWARE, VERIFY_OS가 남아 있다.

## 전원 및 안전 상태 모델

- 초기 회차는 시스템 ON, PSU A/B CONNECTED, 내부 power_generation 0이다. approval, target, service_impact 및 physical_session은 비어 있다. Phase 3-1 QA 회차에 런타임 객체가 없으면 초기 스냅샷에 따른 상태를 읽고 첫 상태 변경에서만 저장한다.
- 초기 OOS와 학습자의 서비스 영향 확인은 각각 저장한다. 승인 확인은 작업 범위가 포함된 승인 기록에 결합하며 대상과 서비스 확인은 이 티켓에서 검증된 호스트·자산에 결합한다.
- 전원 격리 성공 시 physical_session에는 id 및 restoration_pending을 둔다. 잔류 전력과 ESD가 확인되면 residual_verified_session과 esd_verified_session에 현재 id를 기록한다. 공통 검증은 각 값이 현재 id와 일치하는지 확인한다. 두 확인의 실행 순서는 자유다.
- 성공한 복원은 physical_session을 비우므로 두 확인을 즉시 무효화한다. 승인·대상·서비스 확인은 범위가 유효한 동안 유지할 수 있다. OFF를 유지한 채 다시 격리해도 새 세션을 만들며 이전 UUID의 확인을 재사용할 수 없다.
- 전원 OFF 이후 BMC는 입력이 연결되어 있는 동안 조회할 수 있다. 모든 A/B 입력 격리가 BMC 접근을 차단한다. 전원 인가 전후의 현재 공개 상태와 과거 조치 영수증을 구분한다. 재인가 직후 POST·콘솔·OS 결과는 관측 대기로 둔다.
- 서버는 현재 회차 호스트에서 승인 범위, 대상, 서비스 영향, 시스템 OFF, A/B 격리, 물리 세션, 잔류, ESD를 검사한다. 클라이언트 입력에는 카탈로그 조치별 허용 항목과 티켓 버전만 사용한다. 안전 플래그, 물리 세션 ID, 전원 인가 순번은 공개 호스트·티켓·조치·이벤트 응답과 AI 입력에 포함하지 않는다.

## 거절 이벤트 및 트랜잭션

`POST /api/v1/simulation-runs/{run_id}/tickets/{ticket_id}/actions`는 기존 회차·티켓 잠금 안에서 조치를 판단한다. 성공하면 호스트 상태, 티켓 버전, 감사 이벤트, 기존 인덱싱 동기화를 한 트랜잭션에서 처리한다. 같은 키와 요청의 성공 재전송은 원래 영수증을 HTTP 200으로 반환한다. 새 키로 이미 적용된 전이를 반복하면 ACTION_ALREADY_PERFORMED가 반환되고, 같은 기대 버전으로 경쟁한 두 요청 중 늦은 요청은 VERSION_CONFLICT를 받는다.

교육적 거절에는 action_rejected, action_code, reason_code, 티켓·호스트 범위, state_changed=false를 저장한다. 실패 요청이 제출한 불일치 식별자는 감사 본문에 넣지 않는다. 이벤트와 티켓 감사 버전을 커밋한 뒤 HTTP 409 ACTION_PRECONDITION_FAILED를 반환한다. 응답의 reason_code, action_id, ticket_version으로 거절을 확인할 수 있다. 같은 키와 요청을 다시 보내면 같은 이벤트를 가리키는 409가 반환된다. 티켓 버전·수정 시각만 감사 기록에 맞추며 장비 상태와 기존 안전 확인은 보존한다.

인증·소유권·입력 형식 실패, 오래된 티켓 버전, 키 재사용 충돌, 이미 적용된 반복 동작, 서버 오류는 교육적 거절로 저장되지 않는다. 통합 테스트에서 상태와 성공 이벤트를 flush한 직후 commit에 실패하도록 재현했다. 실패 연결이 종료되자 두 변경 모두 롤백됐고 같은 키로 다시 실행할 수 있었다.

## 변경 파일 및 마이그레이션

| 파일 | 변경 |
| --- | --- |
| [app/simulation/post_recovery.py](../../../app/simulation/post_recovery.py) | 전용 상태·공개 투영, 승인·전원·안전 전이, 공통 물리 작업 검증 |
| [app/simulation/actions.py](../../../app/simulation/actions.py) | 카탈로그·실행·이벤트·멱등 응답 연결 |
| [app/simulation/routes.py](../../../app/simulation/routes.py) | 회차 생성 시 런타임 초기화, 호스트 응답의 공개 필드 지정 |
| [app/companion/service.py](../../../app/companion/service.py) | 신규 POST의 호스트 원본 오류 필드를 AI 컨텍스트에 전달하지 않도록 제한 |
| [app/models.py](../../../app/models.py), [0013_post_action_rejection.py](../../../migrations/versions/0013_post_action_rejection.py) | 기존 ticket_events의 ck_training_action_request에 action_rejected 추가. 신규 테이블·열 없음. |
| [frontend/src/training-workspace.tsx](../../../frontend/src/training-workspace.tsx) | 기존 가상 조치 화면에 목적별 그룹과 입력, 차단 안내, 거절 내역·버전 갱신 추가 |
| [tests/test_post_safety.py](../../../tests/test_post_safety.py) | 비공개 POST QA의 실제 API·DB 통합 테스트와 승인 범위 검증 |
| [reports/phase-3-2.md](phase-3-2.md) | 구현·검증 및 다음 단계 계약 |

마이그레이션은 0012_scenario_sop_scope를 선행 리비전으로 사용한다. 격리 QA에서 업그레이드, 거절 데이터가 없는 DB의 다운그레이드 후 재업그레이드, 거절 데이터가 있는 DB의 다운그레이드 보호를 확인했다. 운영 DB에 접속하거나 배포하지 않았다. 신규 시나리오의 is_published=false, Phase 3-1 시드 원본 및 기존 발행 데이터가 모두 유지됐다.

## UI 범위와 간소화 후보

기존 조치 탭에 장애 진단, 작업 준비 및 안전, 전원 제어, 물리 작업 그룹을 표시한다. 승인과 호스트·자산은 이미 알려진 식별자로 확인할 수 있으며 DIMM 슬롯 기본값은 비워 둔다. 조치 버튼의 실행 가능 여부와 차단 사유는 서버가 제공한다. 저장된 거절은 기존 조치·메모 기록에 표시하고 티켓 버전을 맞춘다. 전원 전이의 정답 순서나 목표 슬롯을 추천하지 않는다.

현 UI에서는 준비 확인 및 전원·잔류·ESD에 개별 조치가 있어 반복 조작이 생긴다. 추후 준비 화면(승인·대상·서비스), 종료와 A/B 격리, 잔류와 ESD, 복원과 인가를 목적별로 묶을 수 있다. 통합 시에도 서버의 개별 조건과 감사 순서는 유지하고, 중간 전이가 실패했을 때 실제로 적용된 상태를 화면에 표시해야 한다. 브라우저 사용성 측정과 전체 경로 인수 테스트는 Phase 4에서 남아 있다.

## 검증 결과

Python 3.12.16, PostgreSQL 17.12, pgvector 0.8.7로 확인했다. 외부 포트를 열지 않은 임시 Docker 내부 네트워크를 사용했고 저장소는 테스트 컨테이너에 읽기 전용으로 마운트했다. 기본·POST·선택형 코퍼스 DB를 분리했으며 분석·색인에는 Fake 공급자를 사용했다.

| 실행 명령 | Phase 3-1 기준 | Phase 3-2 실제 결과 |
| --- | --- | --- |
| alembic upgrade head, python -m app.bootstrap, alembic current | 0012_scenario_sop_scope | 격리 DB에서 성공. 0013_post_action_rejection (head) 확인. |
| python -m pytest -p no:cacheprovider --tb=short -q -s tests/test_post_recovery.py tests/test_post_safety.py | POST 콘텐츠 4 passed | **18 passed**, 8.19초. Phase 3-1 4개와 신규 14개. Fake 색인 6종 완료, 37개 청크, 768차원. |
| python -m pytest -p no:cacheprovider -q tests --ignore=tests/test_post_recovery.py --ignore=tests/test_post_safety.py | 163 passed, 9 skipped | **163 passed, 9 skipped**, 53.47초. 건너뛴 9개는 선택형 코퍼스 환경 전용. |
| python -m tests.qa_seed_corpus --apply --verify | 시나리오·회차·이력 각 16개, 티켓 80개, SOP 상위 5개 적중 20종, 분석 컨텍스트 60건 | 같은 결과. SOP 101개 청크, 기존 관측 이력 160개, 오프라인 기대값 40건. |
| python -m pytest -p no:cacheprovider -q tests/test_corpus_actions.py | 12 passed | **12 passed**, 최종 재실행 13.42초. 기본 환경에서 건너뛴 9개 포함. |
| python -m pytest -p no:cacheprovider --tb=short -q --ignore=tests/test_post_recovery.py --ignore=tests/test_post_safety.py | 별도 수치 없음 | **175 passed, 9 skipped**. 57.70초. 운영 도구 모의 테스트 포함. Python 3.12의 audioop 사용 중단 예고 경고 1개. |
| npm.cmd run build -- --outDir <임시 디렉터리> | 해당 단계 미실행 | TypeScript 및 Vite 빌드 성공. 로컬 Node.js 22.11.0에 대해 Vite 최소 버전 경고가 출력됨. |
| alembic downgrade 0012_scenario_sop_scope 및 alembic upgrade head | 별도 수치 없음 | 빈 거절 이력에서 다운그레이드·재업그레이드 성공. 거절 이력이 있는 경우 보호가 작동해 0013 유지. |
| git --no-optional-locks diff --check | 성공 | 성공. |

초기 POST 통합 시도에서는 두 테스트 모듈이 Phase 3-1 공용 SOP 픽스처를 중복 등록해 SHA-256 유일성에 걸렸다. 신규 테스트는 이미 시드된 초안을 재사용하고, 독립 실행에서만 초안을 시드하도록 수정했다. 선택형 코퍼스의 첫 기동에서는 기존 시드 보호가 요구하는 프로젝트·루프백 식별자가 누락되어 시드가 실행되지 않았다. 실제 분리된 QA 환경에 해당 값을 설정한 뒤 검증을 마쳤다. 저장소 루트의 첫 추가 검사에서는 테스트 이미지에 별도 고정 Discord 의존성이 없어 모의 테스트 1개가 실패했다. 단일 Discord 패키지만 설치한 재시도에서는 dotenv가 누락됐다. 기존 ops/requirements-discord.txt 전체와 애플리케이션 버전 제약을 임시 검사 경로에 적용한 뒤 모두 통과했다.

| 필수 인수 항목 번호 | 실증 방식 |
| --- | --- |
| 1, 2, 3 | 신규 회차 초기 상태, Phase 3-1 회차의 런타임 누락 호환, 승인 ID·티켓·호스트·자산·범위·시각, 현재 OOS 및 작업 대상 불일치를 검증했다. |
| 4, 5, 6, 7 | ON 및 OFF만으로 물리 작업 차단, 이중 격리 후 세션 발급, BMC 차단 및 이전 영수증 재조회·재전송을 검증했다. |
| 8, 9 | 잔류·ESD 각각 누락 시 차단, 필수 조건 충족 시 공통 허용과 선택 슬롯 영수증을 검증했다. |
| 10, 11, 12, 13 | 복원 세션 종료, 새 격리 UUID, 이전 UUID를 강제로 주입해도 확인 재사용 차단, 전원 인가·원상 복구 조건 실패 시 상태 보존을 검증했다. |
| 14, 15 | 거절 커밋 이후 409와 동일 키 재전송, 인증·교차 접근·잘못된 입력·버전 충돌 제외, 동시 격리 및 커밋 실패 롤백을 검증했다. |
| 16, 17 | 서로 다른 교육생, 동일 교육생의 새 회차, 보조 호스트, API·타임라인·AI 도구와 컨텍스트의 비공개 범위를 검증했다. |
| 18 | 기본 시나리오와 Fake 선택형 코퍼스에서 기존 조치 및 관련 흐름을 재실행했다. |

## 명세와 실제 구현의 차이

- Phase 3-1의 서비스 대체 상태는 인계 본문에 기록되어 있다. 이번 단계의 서비스 확인은 신규 승인 레코드나 별도 서비스 스위치를 생성하지 않고 그 시나리오 전제와 현재 회차의 OOS 상태를 사용한다.
- BMC 조회는 EV-01의 접근 가능 여부와 전원 관측을 제공한다. DIMM 점검은 EV-07의 안전 및 위치 확인에 한정한다. 상세 외관 관측, 모듈 라벨, 동일 채널 데이터, 기존 결함 및 부팅 로그를 런타임에 연결하는 단계가 남아 있다.
- 격리 구간의 장비·안전 상태는 현재 세션 객체에만 둔다. 완료된 세션의 조치 영수증은 기존 이벤트 스트림에서 조회한다. HTTP 409로 전달되는 교육적 거절도 감사 모델의 유일성 제약 때문에 티켓 버전을 증가시킨다.

## Phase 3-3에 전달할 계약과 진입 판단

- 기존 POST 조치 핸들러의 회차·티켓 잠금 안에서 현재 PostRecovery 상태를 구성하고 physical_work_block(scope, installed_part_id=...)를 사용한다. RESEAT_SCOPE의 부품 ID는 서버가 현재 슬롯 구성에서 조회해야 한다. 안전 조건과 해당 승인 범위가 유효해도 서버가 동일 ID를 reseated_module_ids에 기록했다면 재장착을 차단한다. Phase 3-3은 실제 재장착 성공과 이 목록 갱신을 함께 커밋하고, 슬롯 점검 및 증거 조건을 별도로 확인한다.
- 교체 핸들러는 REPLACEMENT_SCOPE에 공통 안전 검증을 적용하고 승인된 슬롯, 현재 구성, 진단 증거, 호환성 및 회차별 예비품 가용성을 추가 검증한다. restoration_pending은 후속 물리 작업에서 사용할 내부 복원 차단 값이다. 작업 종료·원상 복구 확인을 영수증과 같이 저장할 수 있다.
- 신규 BMC 기반 관측은 bmc_available(host, runtime)을 공유한다. POWER_ON 성공은 ON과 전원 인가 순번을 제공한다. 이후 단계가 이 전이에 부팅 세션 및 현재 구성 revision을 연결하고 전원·부품 상태와 관측 세션을 대조해야 한다. 과거 이벤트는 현재 검증으로 재사용하지 않는다.
- 현재 필수 검증에 미해결 차단 이슈가 없어 **Phase 3-3 진입 가능**으로 판단한다. 세부 부품 조치, POST/SEL·인벤토리 로그, 정상화 및 Resolve, 키로 정책, 평가, 실사용 브라우저 인수와 실제 Gemini 검증은 후속 단계에서 수행한다. 신규 시나리오는 비공개로 유지한다.
