# Phase 3-1 구현 및 검증 보고서

기준일 2026-12-08 KST. 시작 브랜치 `feature/post-recovery-simulation`, HEAD `2148f7353fa3de18ed9914ada42fdcad7008b78e`. 명세의 분석 기준은 `dev 8c1097d`였다. 작업 디렉터리는 바탕화면 `Project` 바로가기가 가리키는 `D:\Project\polytech_aiAgent`였다. 작업 시작 당시 `docs/post-recovery/`의 명세 6개는 미추적 상태였으며 원문을 보존했다.

## 기존 구현 구조와 명세 매핑

| 확인한 기존 계약 | 이번 구현 |
| --- | --- |
| `Scenario.config`, `ScenarioShiftSlot`, `ScenarioHost.initial_state`, `ScenarioTicketTemplate.initial_ticket` | 동일 모델에 독립 초안 `demo-post-recovery` v1.0을 등록한다. 등록 명령은 이 버전의 결정적 ID와 기대 데이터를 검사한다. |
| 카탈로그와 시작 API의 `is_published` 검사, Alembic 0005의 발행 불변 및 연속 12시간 슬롯 트리거 | 초기값을 `false`로 유지한다. 신규 등록 명령에는 발행 옵션이 없다. 기존 기본·코퍼스 액션 버전 분기와 평가 워커의 `RULE_VERSIONS`는 보존했다. |
| `clone_seed`의 호스트·티켓·이벤트 복제와 수신 인계 스냅샷 | 기존 경로를 그대로 사용한다. QA 테스트가 내부에서 두 회차를 복제하고 학습자 세션을 통해 초기 조회 및 접근 제어를 검증했다. |
| `ScenarioIncident`의 승인·시각·시나리오 필터, `LearningEvent`의 `VIEWED`/`USED` | 과거 이력 4건을 기존 모델로 등록했다. 신규 설정에서 직접 조회·검색·증거 연결에 동일 호스트 조건을 적용한다. `VIEWED` 기록까지 검증했다. |
| `SopDocument`, `IndexJob`, `KnowledgeChunk`, 기존 워커 | 문서 테이블에 nullable 시나리오 FK 하나를 추가했다. 운영과 기존 실습의 공유 문서 계약을 보존하고, 신규 회차에는 지정된 시나리오 문서만 사용한다. |

## 신규 시나리오 및 콘텐츠 등록

- 고정 시작 시각은 **2026-11-20 08:00 KST**다. A 야간 Bot은 전날 20:00부터, B 주간 교육생은 08:00부터, C 야간 Bot은 20:00부터 시작한다. 07:50 A조 인계에 대체 호스트 운영, 증거 보존, 대상 복귀 보류와 후속 확인을 기록했다.
- 호스트 3대와 티켓 3건을 등록했다. `INC-BOOT-001`은 `compute-r03-s12`의 P2 진행 중, `INC-NET-002`는 `compute-r02-s05`의 P3 열림, `INC-MEM-003`은 `compute-r01-s08`의 P3 해결 완료다. 완료 티켓의 검증 결과는 이전 근무조 관측 기록에 남긴다.
- 대상 호스트에 SIM-SERVER-GEN1/SIM-MB-GEN1, CPU 2소켓/48 physical cores/96 logical CPUs, DDR5 ECC RDIMM 16슬롯/256 GiB, 4800 MT/s 정격 및 4000 MT/s 설정, 스토리지·서비스 NIC·BMC·이중 전원 제원을 등록했다. 초기 공개 상태에는 자산, 합성 IP, 전원 및 연결 증상, 예상 구성을 담았다.
- 동일 호스트 이력은 당일 교체 작업 `WO-MEM-081`, 3일 전 반복 ECC, 14일 전 UEFI 업데이트, 30일 전 점검이다. 05:50 승인과 서비스 제외부터 07:50 인계까지의 유지보수 흐름을 작업 이력에서 조회할 수 있다.
- 서버 설정에 가상 승인 `APR-POST-001`의 대상 호스트·자산·티켓, 작업 범위와 조건을 등록했다. 5종 예비 DIMM 후보에는 정상 규격과 용량, 속도·타이밍, Rank, 타이밍 차이가 있는 조합을 정의했다. 캐시 기준과 시작 시 장착된 모듈 구성을 별도로 기록했다.
- 보조 네트워크 티켓은 [기존 코퍼스 네트워크 v1.1](../../../tests/corpus_network.py)의 10분 창 로컬 CRC 증가량과 양단 비교 절차를 재사용했다. 기존 업링크의 플랩 횟수, 손실률, 우회 성공 결과는 서버 NIC에 적용할 관측 근거가 없어 제외했다. 대상은 서비스 NIC이고 상대편 표본과 서비스 영향은 확인 대기 상태로 두었다.

## SOP 등록 및 임베딩

- [02_SOP.md](../02_SOP.md)의 `SOP-HW-001`~`SOP-HW-005`, `SOP-SAF-001`을 개별 승인 문서로 등록했다. 제목과 원본에 SOP ID, 버전, SIM-SERVER-GEN1을 표시하고 적용 범위·담당·합성 장비 표기를 유지했다. 파일명은 `demo-post-recovery-1.0-<sop-id>.md`이며 문서마다 SHA-256과 저장 원본을 확인한다.
- 기존 등록 → 원본 저장 → `PENDING` → 추출/청킹 → pgvector 반영 경로에서 **6건 완료, 37개 청크, 768차원**을 확인했다. 프로파일은 `fake:lexical-v1:768:chunks-v1`이다. 같은 문서 6개를 다시 큐에 넣어 기존 문서 ID에서 재처리되는 것도 확인했다.
- `--reindex-sops`는 원본이 보관된 QA 환경에서 기존 큐에 다시 등록한다. 실제 Gemini 검증은 별도 승인 환경에서 기존 워커의 `AGENT_PROVIDER`, `GEMINI_EMBEDDING_MODEL`, 서버 환경변수 `GEMINI_API_KEY`를 사용한다. 기존 설정의 `gemini-embedding-2`와 768차원 계약을 유지했다. 실제 Gemini 호출과 Gemini 색인은 실행하지 않았다.

## 데이터 정합성 및 격리

- 두 번의 시드에 동일 문서 ID가 반환됐다. 시드 전후 기존 발행 시나리오, 슬롯, 호스트, 템플릿과 사전에 생성한 기존 교육생 회차·티켓 스냅샷이 같았다. 신규 등록 후 일반 교육생 카탈로그에는 초안이 표시되지 않았고, 키와 버전을 지정한 시작 요청은 404였다.
- 두 교육생에게 발급된 초기 티켓 ID가 서로 달랐다. 한 회차의 호스트 상태를 변경해도 다른 회차의 상태는 동일했다. 다른 교육생의 회차·티켓·이력 URL과 검색 API는 404였으며 워커 도구는 권한 없는 회차를 거부했다.
- 초기 호스트·티켓 목록/상세·수신 인계·타임라인에는 서버 내부 분류, 관측 전 장애 코드, 현재 장착 부품 ID, 승인 예비품 ID가 없었다. 승인된 동일 호스트 이력에서 과거 교체 작업 정보를 조회할 수 있었고, 같은 회차의 보조 티켓에서 해당 이력의 직접 조회 및 검색은 차단됐다. SOP의 펌웨어 코드 표는 일반 기술 참고 자료로 유지했다.
- 운영 및 기존 실습에서 신규 문서는 목록·검색·상세·원본·커서·학습 근거로 접근할 수 없었다. 신규 시나리오 검색에서는 기존 공유 SOP가 제외됐다. 운영 업로드가 동일한 원본과 충돌해도 신규 문서 ID는 반환하지 않았다.

## 변경 파일

| 파일 | 주요 변경 |
| --- | --- |
| [tests/post_recovery_data.py](../../../tests/post_recovery_data.py) | 서버 프로파일, 공개 티켓·인계·이력, 가상 승인 및 서버 내부 데이터 |
| [tests/qa_seed_post_recovery.py](../../../tests/qa_seed_post_recovery.py) | 전용 QA DB 시드, SOP 등록·검사·재색인 큐 명령 |
| [migrations/versions/0012_scenario_sop_scope.py](../../../migrations/versions/0012_scenario_sop_scope.py), [app/knowledge/models.py](../../../app/knowledge/models.py) | SOP 시나리오 FK와 스코프 보존 다운그레이드 조건 |
| [app/knowledge/documents.py](../../../app/knowledge/documents.py), [app/knowledge/search.py](../../../app/knowledge/search.py), [app/knowledge/routes.py](../../../app/knowledge/routes.py) | 등록 시 범위 부여, 공유 접근 조건, 검색·목록·직접 조회·원본 처리 |
| [app/simulation/routes.py](../../../app/simulation/routes.py), [resources.py](../../../app/simulation/resources.py), [learning.py](../../../app/simulation/learning.py), [evaluations.py](../../../app/simulation/evaluations.py) | 관련 SOP 링크, 원본, 분석 인용, 학습 및 평가 참조에 동일 범위 적용 |
| [tests/test_post_recovery.py](../../../tests/test_post_recovery.py) | 콘텐츠 정합성, 시드 멱등성, 초안 가시성, 교육생 격리, 검색·인덱싱 검증 |

## 실행 환경과 실제 테스트 결과

Docker Desktop의 임시 내부 전용 네트워크에서 PostgreSQL 17/pgvector 0.8.7 및 기존 Python 3.12 테스트 이미지를 사용했다. 테스트 컨테이너에 백엔드 코드와 명세를 읽기 전용으로 마운트했다. 전용 DB 3개는 이 작업에서 생성했으며 외부 포트는 발행하지 않았다. 명령은 아래와 같이 컨테이너 안에서 실행했다.

| 명령 | 실제 결과 |
| --- | --- |
| `alembic upgrade head` 및 `python -m app.bootstrap` | 각 전용 DB에서 성공. 신규 스키마 리비전 `0012_scenario_sop_scope` 적용. |
| `python -m pytest -p no:cacheprovider -q -s tests/test_post_recovery.py` | **4 passed**, 8.12초. 실제 pgvector 쓰기·검색 및 기존 색인 처리 함수 사용. 쿼리 임베딩은 Fake 공급자를 테스트에서 연결했다. |
| `python -m pytest -p no:cacheprovider -q --ignore=tests/test_post_recovery.py` | **163 passed, 9 skipped**, 88.75초. 건너뛴 9개는 선택형 코퍼스 전용이다. |
| `python -m tests.qa_seed_corpus --apply --verify` | 기존 선택형 코퍼스의 시나리오/회차/이력 각각 16개, 티켓 80개, SOP 20종의 상위 5개 검색 적중 20종. 101개 청크, 기존 분석 컨텍스트 검사 60건. 로컬 Fake 워커 HTTP를 사용했다. |
| `python -m pytest -p no:cacheprovider -q tests/test_corpus_actions.py` | **12 passed**, 22.73초. 기본 실행에서 건너뛴 9개를 포함한다. |
| `python -m tests.qa_seed_post_recovery --apply --operator demo` 2회 및 `python -m tests.qa_seed_post_recovery --reindex-sops` | 두 번의 실행 결과가 일치했다. 같은 SOP ID 6건을 재색인 대기 상태로 반환했다. |
| `git diff --check` | 성공. |

초기 테스트에서는 러너의 QA 런타임 DB 암호 환경변수 누락으로 DB 테스트 3건이 준비 단계에서 실패했다. 설정 수정 후에는 도구 성공 상태를 `completed`로 잘못 기대한 단언 1건을 기존 계약 `ok`에 맞춰 수정했다. 위 표는 최종 재실행 결과다.

QA 등록 명령은 `APP_ENV=simulation`, `APP_DB_NAME=polytech_post_recovery_qa`, `APP_DB_USER=postgres`를 요구한다. 전용 DB에 마이그레이션을 적용한 뒤 활성 운영자 계정과 원본 저장 경로를 갖춘 환경에서 `--apply`를 실행한다. API 및 워커에는 기존 런타임 DB 계정과 동일 QA 원본 볼륨을 연결한다.

## 명세와 실제 구현의 차이 및 후속 단계

- 서버 프로파일 등록에 기존 호스트 JSONB를 사용했다. 티켓 예시 ID는 템플릿 키와 설명에 저장하며, 화면의 티켓 번호는 기존 시스템이 회차에서 발급하는 번호를 사용한다. 수신 인계는 기존 요약 및 티켓 링크 형식에 맞췄다.
- 서버 내부 설정에는 결함, 장착/캐시 부품, 예비 후보, 승인 데이터를 보관한다. 향후 단계에서 가변 안전 상태와 재고를 회차 런타임에 연결해야 한다. EV 관측 로그, 전원 안전 조건 및 가상 조치, 부품 소진, 세션 기반 정상화 및 Resolve, 키로, 새 평가 규칙, 운영 복귀와 브라우저 인수는 현재 보류다.
- 신규 평가 버전 표기 `post-recovery-1.0`만 예약했다. 워커 평가 분기와 공개 발행은 이후 단계 게이트다. 실제 운영 DB 마이그레이션·시드 및 배포는 실행하지 않았다.
- **Phase 3-2 진입 가능.** 콘텐츠 등록, 격리 및 기존 백엔드/코퍼스 회귀 검증을 마쳤다. 신규 버전의 공개 발행은 전체 조치와 평가 구현, 이후 인수 검증 및 사용자 결정을 거친다.
