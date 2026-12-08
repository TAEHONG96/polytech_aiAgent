# Phase 3-4 구현 및 검증 보고서

2026-12-08 KST · feature/post-recovery-simulation · 시작 HEAD `2148f7353fa3de18ed9914ada42fdcad7008b78e`

실제 저장소는 바탕화면의 Project 바로가기가 가리키는 `D:/Project/polytech_aiAgent`다. 작업 시작 시 남아 있던 Phase 3-1~3-3 변경 위에 구현했다. 기존 엔진의 제한적 확장인 대안 B를 적용했다. 명세 패키지와 단계별 보고서를 기준으로 기존 동작을 확인했다. 적용 범위는 비공개 `demo-post-recovery` v1.0의 `INC-BOOT-001`, `compute-r03-s12` 조합이다.

## 상태와 관측 계약

- `SimulationRunHost.state.post_recovery`와 부팅별 `hardware.boots[].evidence`를 재사용했다. 최신 부팅의 구성 revision, 물리 작업 revision, 전원 인가 순번이 현재 호스트와 일치하고 시스템 전원이 ON일 때 현재 부팅으로 인정한다.
- 학습자 증거는 같은 회차와 해당 티켓의 성공 조회 `TicketEvent`에 있는 부팅 ID, `CURRENT` 표시, 실제 조회 결과로 판단한다. 같은 호스트의 부팅 기록으로 구성·작업 revision과 전원 순번을 연결한다. Phase 3-3 조회 영수증도 같은 조건에서 인정한다.
- 전원 종료, 새 부팅, DIMM 재장착·교체, 구성 또는 작업 revision 변경은 현재 증거 자격을 무효화한다. 이전 로그, 영수증과 성공 이벤트는 이력에 남는다. 반복 조회는 같은 부팅의 로그와 로그 ID를 사용하고, 같은 멱등 키의 재전송은 기존 영수증을 반환한다. 교육적 조치 거절은 기존 유효 증거를 유지한다.

| 영역 | 가상 조치와 판정 기준 |
| --- | --- |
| POST · EV-12 | `CHECK_POST_LOG` 또는 API의 `VERIFY_POST`. 현재 부팅, POST 완료, 부팅 장치 선택과 부트로더 진입, 해당 콘솔 초기화 오류 재발 여부를 확인한다. DIMM 작업 뒤 최대 관찰 기준은 300초다. 대표 정상 경로는 178초, 일반 합성 재부팅은 통상 예상 범위 90~120초 안의 108초다. |
| 하드웨어 · EV-13 | `CHECK_HARDWARE_INVENTORY`. 현재 인벤토리에서 2소켓/48코어, DIMM 16개/256 GiB, CPU당 128 GiB, 4000 MT/s, SPD와 트레이닝 정상, 슬롯·장착 ID·탈거 상태와 교체 영수증의 일치를 확인한다. 조회했으나 현재 스냅샷이 없으면 자료 부족이다. |
| 하드웨어 · EV-14 | `CHECK_BMC_SEL`. 현재 부팅의 관련 메모리·시스템 펌웨어 오류 0건과 해당 세션의 조회 결과를 확인한다. 이전 SEL 오류를 보존한다. 개별 인벤토리·SEL 조회와 양쪽을 한 번에 반환하는 API의 `VERIFY_HARDWARE`를 같은 기준으로 인정한다. |
| OS · EV-15 | `VERIFY_OS` 단일 가상 조치. 현재 부트로더 진입 이후 OS 볼륨과 지원 장치, 구성된 접속 조건을 사용해 합성 관측을 생성한다. 정상 영수증에는 compute-r03-s12, OS Boot Completed, SSH Reachable, System State Running, 신규 관련 커널 오류 0건, PASS가 담긴다. 초기 POST 실패, 전원 OFF, 오래된 부팅, OS 볼륨 부재에서 PASS를 차단했다. |
| 집계 · EV-16 | 상세 API의 `post_verification`에서 판정과 항목별 근거 이벤트를 반환한다. 미확인, 검증 대기, 관측된 검증 실패, 정상화 완료를 구분한다. 하드웨어는 인벤토리·SEL 두 항목 모두 정상이어야 한다. 여기에 현재 POST와 OS를 합쳐 기술 정상화를 판정한다. |

UI는 티켓 상세에 정상화 판정, POST·하드웨어·OS, 작업 기록, 서비스 운영 상태를 표시한다. 기존 조회를 사용하고 OS 통합 검증만 새 버튼으로 제공한다. 해결 선택 시 현재 확인 또는 기록이 부족하면 사유를 표시하고 저장을 비활성화한다. 획득한 검증은 기존 구조화 관측/조치 기록에서 볼 수 있다.

## 작업 기록과 Resolve

- 기존 물리 작업 영수증 두 종류와 학습자가 확보한 증상 관측을 사용한다. 최신 성공 물리 작업 이후의 공백이 아닌 자유 메모 또는 메모가 있는 완료 `TicketWork`가 기록 완료 조건이다. Resolve의 기존 해결 요약과 전이 사유도 유지한다. 증상 관측, 재장착·교체 부품과 슬롯, 현재 정상화 근거, 작업 결과·잔여 위험 메모가 이벤트 참조로 이어진다. 서술의 의미 판정은 기존 규칙 기반 범위를 따른다.
- `WritableRun`의 회차 행 잠금과 `transition_ticket`의 티켓 행 잠금 아래 현재 증거·작업 기록을 확인한다. 성공 시 상태, 해결 요약, 버전, 전이 이벤트의 최종 증거 참조와 티켓 색인이 같은 트랜잭션에서 커밋된다. 동일 버전의 중복은 기존 `VERSION_CONFLICT`를 사용한다. 장비 상태를 바꾸는 가상 전원·부품 조치는 해결된 티켓을 진행 중으로 되돌린 뒤 수행한다.
- 요건 누락은 409와 `POST_RESOLVE_PRECONDITION_FAILED`를 반환한다. 기존 `action_rejected` 경로에 `RESOLVE_TICKET`, 세부 사유, `state_changed=false`로 기록한다. 호스트, 티켓 업무 상태·해결 요약·해결 시각은 유지된다. 기존 감사 이벤트 유일성 제약에 따라 감사용 티켓 버전과 갱신 시각은 증가한다.
- 기술 정상화와 서비스 운영 상태는 독립적이다. `OOS`에서 Resolve 성공을 확인했다. 서비스 운영 복귀 승인·실제 트래픽·장시간 모니터링·서비스 시험·별도 조직 승인은 이 단계의 시나리오 범위 밖이다. 기존 Resolved/Closed 절차와 미해결 교대 인계·종료를 유지했다.

## 필수 검증

모든 백엔드 검증은 로컬 소스 읽기 전용 마운트, 외부에 발행한 포트 0개, 임시 내부 Docker 네트워크와 신규 PostgreSQL 17/pgvector QA DB에서 수행했다. 분석·임베딩에는 Fake 공급자를 사용했다.

### 정상 경로

| 번호 | 실제 결과 |
| --- | --- |
| 1 | PASS · DIMM 교체 직후 전체 미확인, 판정 검증 대기. |
| 2 | PASS · 정상 POST와 부트로더 진입 직후, 관측 전 전체 검증 대기 유지. |
| 3 | PASS · 기존 POST 조회의 이벤트가 현재 부팅의 EV-12 증거로 연결됨. |
| 4 | PASS · 현재 인벤토리 EV-13 및 신규 관련 SEL 오류 0건 EV-14 확인. |
| 5 | PASS · EV-15의 호스트명, OS 기동, SSH, 시스템 상태, 커널 오류, PASS 필드 확인. |
| 6 | PASS · 네 조회 조건 충족 시 EV-16 정상화 완료 및 근거 이벤트 확인. |
| 7 | PASS · 검증 완료 뒤 작업 메모 또는 완료 작업의 메모를 저장하면 Resolve 성공. |
| 8 | PASS · 호스트의 서비스 상태가 OOS로 유지된 채 티켓 Resolved. |

### 검증 누락 및 실패

| 번호 | 실제 결과 |
| --- | --- |
| 9 | PASS · 다른 항목이 정상이어도 POST 미확인 시 직접 Resolve 409. |
| 10 | PASS · 다른 항목이 정상이어도 인벤토리 미확인 시 409. |
| 11 | PASS · 다른 항목이 정상이어도 SEL 미확인 시 409. |
| 12 | PASS · 다른 항목이 정상이어도 OS 미확인 시 409. |
| 13 | PASS · 정상화 완료 후 작업 기록 없음 또는 메모 없는 완료 작업은 기록 미완료. 작업 기록 누락 Resolve 409. |
| 14 | PASS · POST 실패 시 EV-15 FAIL 및 미확인 커널 항목. 부트로더가 시작되어도 OS 볼륨이 없으면 OS Incomplete. |
| 15 | PASS · 현재 관련 오류 0건 및 과거 4건에서 SEL 정상. |
| 16 | PASS · 현재 관련 신규 오류, 동작 속도 불일치, 설치 ID 불일치 및 콘솔 초기화 오류 각 주입에서 정상화 차단. |
| 17 | PASS · 현재 인식이 없는 캐시 인벤토리는 자료 부족이며 Resolve를 뒷받침하지 않음. |

### 유효성과 트랜잭션

| 번호 | 실제 결과 |
| --- | --- |
| 18 | PASS · 새 부팅에서 이전 부팅의 증거를 집계에서 제외. |
| 19 | PASS · 실제 물리 작업 이후 대기 및 구성·작업 revision 변경 시 기존 현재 증거 무효화. 정상 증거가 있던 회차의 revision 경계는 합성 DB에서 별도로 주입해 확인. |
| 20 | PASS · OFF에서 기존 증거 자격 제거. OFF 이후 콘솔 조회는 이력이며 OS 검증 FAIL, Resolve 409. |
| 21 | PASS · 재부팅 뒤 새로운 POST, 인벤토리, SEL, OS 관측을 모두 수행한 뒤에만 다시 Resolve 가능. |
| 22 | PASS · 반복 조회의 로그 ID/발생 기록 동일 및 같은 요청 키의 영수증 재사용. |
| 23 | PASS · 거절된 격리 요청 이후 현재 정상화와 부팅 이력 유지. |
| 24 | PASS · Resolve 대 전원 종료에서 동일 버전의 한 요청만 성공. 격리 상태의 실제 교체와 동시 Resolve에서는 교체 성공, Resolve 거절. |
| 25 | PASS · 전이 이벤트를 flush한 뒤 커밋을 실패시켜 티켓·호스트·판정 복원 확인. |
| 26 | PASS · 중복 전이의 현재/이전 버전, 기존 멱등 키 재생 및 다른 본문에 같은 키 재사용 거절 확인. |
| 27 | PASS · 다른 교육생 소유 회차 접근 404. 같은 교육생의 별도 회차 및 다른 교육생 회차의 현재 증거는 독립. |
| 28 | PASS · 전이·조치 본문의 위조 필드 및 외부 증거 ID 제출은 422. 기존 운영 티켓 API 직접 호출과 검증 누락 전이 차단. |

### 기존 기능 및 업무 흐름

| 번호 | 실제 결과 |
| --- | --- |
| 29 | PASS · 메인 티켓을 진행 중으로 남긴 인계 초안 확정 후 회차 COMPLETED. |
| 30 | PASS · 보조 네트워크 티켓은 기존 전이로 Resolve 가능. |
| 31 | PASS · 이전 근무조 완료 티켓의 상세 및 상태 유지. |
| 32 | PASS · 조회 전 EV-12/15·미관측 오류·슬롯 관련 정보 미공개. 기존 공개 API·조치·AI 도구·키로 컨텍스트 경계도 회귀 확인. |
| 33 | PASS · Phase 3-1~3-3 25건과 Phase 3-4 18건을 합쳐 43건. |
| 34 | PASS · 기본 애플리케이션 163건 통과, 선택 코퍼스 전용 9건 건너뜀. |
| 35 | PASS · 합성 코퍼스 12건 통과. 시나리오/회차/호스트 이력 16건씩, 티켓 80건, SOP 20개 색인·검색 상위 5개 적중, 101개 청크, 분석 컨텍스트 60건 확인. |
| 36 | PASS · 운영 도구 포함 175건 통과, 선택 코퍼스 전용 9건 건너뜀. |
| 37 | PASS · Node 24.22.3, TypeScript 및 Vite 8.3.8 빌드. |

### 실행 명령과 회귀 결과

- POST 통합 · `python -m pytest -p no:cacheprovider --tb=short -q tests/test_post_recovery.py tests/test_post_safety.py tests/test_post_hardware.py tests/test_post_verification.py` · 43 passed, 52.57초.
- 기본 앱 · `python -m pytest -p no:cacheprovider --tb=short -q tests --ignore=tests/test_post_recovery.py --ignore=tests/test_post_safety.py --ignore=tests/test_post_hardware.py --ignore=tests/test_post_verification.py` · 163 passed, 9 skipped, 69.92초.
- 코퍼스 · `python -m tests.qa_seed_corpus --apply --verify` 및 `python -m pytest -p no:cacheprovider --tb=short -q tests/test_corpus_actions.py` · 시드 검증 완료, 12 passed, 14.67초.
- 운영 도구 포함 · `python -m pytest -p no:cacheprovider --tb=short -q --ignore=tests/test_post_recovery.py --ignore=tests/test_post_safety.py --ignore=tests/test_post_hardware.py --ignore=tests/test_post_verification.py`에 해당하는 루트 스위트를 실행했다. 기존 이미지의 기본 패키지를 우선하고 임시 경로에서 Discord, MCP 및 python-dotenv를 추가했다. 루트 스위트 175 passed, 9 skipped, 57.71초. Discord 모의 테스트 8 passed, 1.06초. Python 3.12의 audioop 사용 중단 예고 1건.
- 프런트 · `node --version`, `npm ci --no-audit --no-fund`, `npm run build` · Node 24.22.3에서 `tsc --noEmit`과 Vite 빌드 완료.
- 스키마 및 작업 트리 · 임시 DB에 `alembic upgrade head`와 합성 QA 초기화를 적용했다. `git --no-optional-locks diff --check`를 통과했다.

## 변경 파일

| 파일 | 변경 |
| --- | --- |
| [post_evidence.py](../../../app/simulation/post_evidence.py), [post_recovery.py](../../../app/simulation/post_recovery.py) | 조회 재사용, POST 관찰 범위, 관련 SEL 필터, 현재 부팅 및 EV-15 합성 OS 관측 |
| [post_verification.py](../../../app/simulation/post_verification.py), [routes.py](../../../app/simulation/routes.py) | 현재 증거·기록 집계, EV-16 상세 응답 |
| [actions.py](../../../app/simulation/actions.py), [tickets.py](../../../app/tickets.py) | 가상 검증 연결, 감사 이벤트 재사용, 잠금 기반 Resolve와 전이 이벤트 증거 |
| [training-workspace.tsx](../../../frontend/src/training-workspace.tsx) | 티켓 정상화·운영 상태, 누락 안내와 Resolve 저장 상태 |
| [test_post_verification.py](../../../tests/test_post_verification.py) | Phase 3-4 통합 검증 |
| [phase-3-4.md](phase-3-4.md) | 단계 보고서 |

신규 DB 마이그레이션, 테이블·티켓 상태, 기존 발행 콘텐츠 및 운영 DB 변경, 배포는 0건이다. QA 스키마에는 기존 `0013_post_action_rejection`을 적용했다.

## 명세와 구현의 차이 및 남은 검증

- 세 논리 영역 중 하드웨어는 인벤토리·SEL을 따로 진단한다. `VERIFY_POST`와 `VERIFY_HARDWARE`는 API에서도 처리하되 화면에서 해당 기존 조회만 제공했다. 검증 근거는 별도 테이블 없이 부팅 기록과 영수증을 조합한다.
- 최신 성공 물리 작업 뒤 기존 작업 메모나 자유 메모를 요구하고, 현재 증거와 실제 작업을 Resolve 이벤트로 연결한다. 일반 재부팅에도 새 검증을 요구하며, 해당 작업 결과 기록은 추가 물리 작업 전까지 유지한다.
- 기본 회귀 첫 실행은 QA 가입 설정과 SOP 디렉터리를 바로잡은 뒤 통과했다. 코퍼스 첫 시도는 Fake 워커와 검증 컨테이너가 SOP 원본 볼륨을 공유하도록 구성해 재실행했다. 운영 도구 회귀의 보조 패키지는 QA 임시 볼륨에서 공급했다. 기존 운영 도구의 의존성 파일은 Phase 3-4 변경 범위 밖이다.
- 실제 Gemini 공급자, 전체 브라우저 인수 및 실제 하드웨어·서비스 제어는 후속 인수 또는 시나리오 범위 밖이다. 키로 정책과 평가 규칙 확장은 각 후속 단계에서 진행한다.

## Phase 3-5 인계 및 진입

- EV-16 `post_verification.status`는 `UNCONFIRMED`, `VERIFICATION_PENDING`, `VERIFICATION_FAILED`, `HEALTHY`다. 개별 `checks`는 `UNCONFIRMED`, `INCONCLUSIVE`, `FAIL`, `PASS`를 쓴다. `evidence`의 이벤트 참조, `boot_session_id`, `work_record_complete`, `service_rotation`을 사용할 수 있다. 현재 세션 증거만으로 안내를 판단한다.
- `virtual_action_performed`의 `VERIFY_OS` 결과는 EV-15다. Resolve 성공 `transitioned` 이벤트에는 최종 검증 및 작업 결과 링크를 가진 `post_recovery`를 담는다.
- 교육적 거절은 `action_rejected`의 조치 `RESOLVE_TICKET`과 세부 사유 `POST_VERIFICATION_REQUIRED`, `POST_VERIFICATION_FAILED`, `POST_WORK_RECORD_REQUIRED`를 쓴다. 기존 버전 충돌 및 재전송은 별도의 교육 실수로 기록하지 않는다. 해결 뒤 장비 상태 변경은 `POST_TICKET_REOPEN_REQUIRED`로 안내한다.
- **Phase 3-5 진입 가능.**
