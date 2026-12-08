# Phase 3-3 구현 및 검증 보고서

2026-12-08 KST · `feature/post-recovery-simulation` · 시작 HEAD `2148f7353fa3de18ed9914ada42fdcad7008b78e`

바탕화면의 Project 바로가기가 가리키는 `D:/Project/polytech_aiAgent`에서 작업했다. 작업 시작 시 Phase 3-1과 Phase 3-2의 소스, 명세, 마이그레이션이 작업 트리에 있었다. 단계별 프롬프트, 마스터, EV-01~16, SOP 6종, 인수 계획 및 두 단계의 보고서를 실제 구현과 대조했다. 적용 대상은 기존 비공개 `demo-post-recovery` v1.0의 `INC-BOOT-001`과 `compute-r03-s12`다.

## 기존 계약과 구현 범위

| 기존 계약 | 적용 |
| --- | --- |
| `Scenario.config.post_recovery_truth`, `ScenarioHost.initial_state.profile` | Phase 3-1이 등록한 장착·캐시 부품 구성, 예비 DIMM 5종, 서버 프로파일, 가상 승인 기록을 원본으로 사용한다. |
| `SimulationRunHost.state.post_recovery` | 회차·호스트별 JSONB 상태에 `hardware`를 추가했다. 새 회차는 독립 상태로 시작한다. 기존 QA 회차는 이전 전원 순번과 원래 DIMM 구성으로 지연 초기화한다. |
| `WritableRun`, 티켓 행 잠금, 이벤트 순번, 요청 멱등 키 | 부품 변경, 원상 복구 확인, 티켓 버전과 성공 영수증을 기존 트랜잭션에서 커밋한다. 거절 조치는 기존 `action_rejected` 감사 경로로 기록한다. |
| `physical_work_block`, 승인 범위, 물리 세션 UUID, 전원 상태 | 기존 승인·대상·서비스 영향·OFF·A/B 격리·잔류 전력·ESD 검증을 재사용한다. 복원 이후 안전 확인 폐기와 `restoration_pending` 차단도 기존 전원 조치에서 적용한다. |
| `is_published` 및 회차 소유권 검사 | 일반 교육생은 초안을 목록에서 볼 수 없고 직접 지정해 시작할 수 없다. 통합 테스트는 전용 DB에서 QA 회차를 생성한 뒤 실제 API와 권한 검사를 실행했다. |

## 가상 조치

| 코드 | 동작 |
| --- | --- |
| `INSPECT_DIMM` 확장 | 선택한 슬롯의 CPU·채널, 라벨, 장착 상태, 클립, 손상·이물질 및 동일 채널 상대 슬롯을 EV-07로 기록한다. 전기적 상태는 미확인이다. |
| `RESEAT_DIMM` | 현재 구성의 POST와 SEL 진단, 물리 점검, 작업 범위와 안전을 확인한다. 현재 부품 ID를 유지하고 부품별 한 번의 재장착을 기록한다. EV-07 영수증에 작업 완료와 정상화 대기를 표시한다. |
| `LIST_SPARE_DIMMS` | EV-10의 5종 사양과 해당 회차 재고를 표시한다. |
| `VERIFY_DIMM_COMPATIBILITY` | 선택한 예비품의 가용성·승인 여부와 동일 채널의 유형, 용량, 정격 속도, Rank, 타이밍을 비교한다. 부적합 확인도 완료된 조회로 기록한다. |
| `REPLACE_DIMM` | 승인된 슬롯, 안전, 점검, 재장착 이후 새 POST와 SEL의 장애 지속, 호환성 및 예비품 가용성을 재검사한다. 성공 시 원상 복구를 포함한 EV-11 영수증을 반환한다. |
| `CHECK_POST_LOG` | 조회한 부팅의 EV-02·08·12 콘솔 기록과 POST 판정을 반환한다. |
| `CHECK_BMC_SEL` | EV-03·09·14의 누적 기록, 세션별 항목 ID와 현 세션 신규·이전 관련 오류 건수를 반환한다. |
| `CHECK_HARDWARE_INVENTORY` | EV-04·13의 현재 인식과 마지막 정상 인벤토리, CPU·DIMM별 사양, 캐시 시점 또는 부팅 ID를 제공한다. |
| `POWER_ON`, `CHECK_BMC_STATUS` 연계 | `POWER_ON`은 성공할 때마다 새 부팅을 생성한다. EV-01은 BMC와 전원 및 당시 공개할 수 있는 부팅 상태를 기록한다. |

## DIMM 상태와 호환성

- `installed`는 A0/A1~H0/H1의 슬롯과 부품 ID를 연결한다. `parts`는 해당 회차의 사양과 `INSTALLED`, `REMOVED`, `AVAILABLE`, `UNAVAILABLE` 상태를 보관한다. 예비 부품을 장착하면 해당 회차에서 재고로 사용할 수 없고, 탈거한 부품은 제거 상태로 남는다.
- `revision`은 부품 교체 시 증가한다. `work_revision`은 같은 부품을 유지하는 재장착을 포함해 물리 작업마다 증가한다. `inspections`는 슬롯·부품·revision 및 점검 세션을 저장한다. `reseats`는 부품별 작업 슬롯, 작업 당시 전원 순번과 revision을 보관하며 기존 `reseated_module_ids`와 함께 쓴다.
- 호환성은 회차·호스트의 JSONB에 저장한다. 가장 최근 확인을 호스트, 슬롯, 예비 부품 ID, 구성·작업 revision에 연결한다. 다른 조합의 확인은 이전 확인을 대체하고 물리 작업은 확인을 초기화한다. 교체 요청에서 제출한 조합을 해당 확인과 대조하고 가용성·승인·사양을 서버에서 재계산한다. `4800-A`와 `SIM-JEDEC-4800-A`는 프로파일 별칭으로 동일하게 비교한다.
- EV-11에는 탈거·장착 부품, 위치, 승인·호환성·장착·고정·원상 복구 결과, 변경 전후 revision과 `PENDING` 검증 상태가 포함된다. `replacement_history`와 성공 감사 이벤트가 이 영수증을 보존한다. 정상 완료 시 격리는 유지되고, 별도로 수행하는 전원 복원은 원상 복구 대기가 없어야 성공한다.

## 부팅과 공개 관측

- 최초 부팅은 시드의 06:50 KST 기록을 사용한다. 이후 전원 인가 증가분에 부팅 ID를 부여해 구성 revision, 작업 revision, 전원 순번, POST·OS 단계, 관측 근거, 로그와 인벤토리 스냅샷을 저장한다. 현재 장착된 부품의 내부 결함과 재장착 지속 조건으로 POST를 계산한다. 임의의 추가 부팅에서도 동일 구성이면 같은 장애 유형이 관측된다.
- 정상 부품 교체 후 첫 POST 완료는 T+178초로, 구성 변경 없는 후속 정상 부팅은 T+108초로 합성했다. OS 상태는 실패 시 `NOT_STARTED`, 정상 POST 시 `BOOTLOADER_STARTED`까지다. 시간은 이전 교대 절대 시각과 부팅별 상대 초를 사용한다.
- 로그는 부팅 시 한 번 생성한다. 학습자 조회는 기존 조치 기록에 따로 저장하고, 조회의 `status`와 POST/SEL의 `diagnostic_status`를 구분한다. 같은 부팅을 다시 조회해도 항목·ID·발생 기록은 그대로다. BMC 입력 격리 시 세 종류의 새 관측이 차단되고, 기존 영수증과 조치 내역은 열람할 수 있다.
- POST 실패의 현재 인식 수량과 용량은 `null`이다. 이전 스냅샷과 현재 실측을 별도로 표시하고, 당일 이전 교체의 부품 ID와 캐시 부품 ID를 구분한다. 인벤토리에 현재 SPD 관련 SEL을 함께 표시하는 조건은 같은 부팅에서 SEL을 실제로 조회했을 때다.
- 기본 호스트·티켓 응답, 조치 카탈로그, 전원 인가 영수증에는 내부 결함, 미관측 POST 코드·오류 센서, 적합 부품 매핑과 이후 부팅 결과를 담지 않는다. 예비품 ID와 승인 여부는 각각 목록 조회 및 개별 호환성 조회로 얻는다. AI 티켓 이력 도구는 이미 조회한 영수증의 읽기 값과 해당 부팅을 사용한다. 키로의 기존 컨텍스트에서는 원본 호스트 오류 필드가 제외되는 계약을 검증했다. SOP 코드는 일반적인 기술 참고 자료다.

## UI 및 변경 파일

가상 조치 화면에 빈 기본값을 가진 슬롯·예비품 드롭다운, 동일 채널 사양 비교, 재고 가용성, 접을 수 있는 POST·SEL 표 및 인벤토리 표, 물리 작업 영수증을 추가했다. 조치 거절과 상태 갱신은 기존 UI를 재사용한다. 비교 표와 긴 로그는 좁은 화면에서 가로 스크롤을 사용한다. 조치 수가 늘어 목적별 그룹과 상세 펼침을 사용하며, 실제 학습자의 작업 동선과 사용성은 Phase 4 인수에서 확인할 항목이다.

| 파일 | 변경 |
| --- | --- |
| [app/simulation/post_recovery.py](../../../app/simulation/post_recovery.py) | 회차별 부품 상태, 물리 조치 조건, 부품 작업, BMC 및 관측 전이 |
| [app/simulation/post_evidence.py](../../../app/simulation/post_evidence.py) | 합성 POST·SEL·인벤토리 생성과 공개 관측 변환 |
| [app/simulation/actions.py](../../../app/simulation/actions.py) | 기존 조치 카탈로그에 슬롯 선택값과 새 조치 연결 |
| [app/agent/tools.py](../../../app/agent/tools.py) | 확보된 관측 영수증의 부팅 세션 및 조회 당시 시점 표시 |
| [frontend/src/training-workspace.tsx](../../../frontend/src/training-workspace.tsx), [training-post-evidence.tsx](../../../frontend/src/training-post-evidence.tsx), [training.css](../../../frontend/src/training.css) | 선택 입력, 조치 결과·상세 표·영수증 표시 |
| [tests/test_post_hardware.py](../../../tests/test_post_hardware.py), [tests/test_post_safety.py](../../../tests/test_post_safety.py) | Phase 3-3 명세 검증 및 기존 안전 테스트의 확장 결과 확인 |

스키마 변경은 0건이다. 기존 0013 리비전이 임시 QA DB들에서 head로 적용된 것을 확인했다. 작업과 검증은 격리된 테스트 환경에서 수행했다. 기존 발행 콘텐츠 및 교육생 데이터의 보존은 콘텐츠·권한 회귀에 포함했다.

## 필수 검증

### 정상 경로 1–14

최초 POST·SEL, 미확인 현재 인벤토리와 이전 캐시, 안전 조건에 맞춘 점검, 같은 부품 ID 재장착, 새 세션의 동일 오류, 예비품 5종과 호환 확인, 안전 재확인과 교체를 실제 API로 수행했다. 정상 POST 이후 DIMM 16개, 256 GiB, CPU별 128 GiB, SPD·트레이닝 및 4000 MT/s, 새 SEL 관련 오류 0건을 확인했다. 교체 및 전원 인가 영수증은 검증 대기 상태이며 티켓은 진행 중이다.

### 안전 및 예외 15–24

시스템 ON 및 OFF 단독, 작업 범위 미충족, 미승인 슬롯, 동일 부품 재장착 재시도, 재장착 이후 POST·SEL 근거 누락, 용량·속도·Rank·타이밍 불일치, 오래된 조합, 미등록 및 소진 예비품, 다른 교육생 회차 직접 접근, 전원 복원 후 이전 안전 UUID, 격리 중 BMC 조회, 복원 대기 플래그를 검증했다.

### 데이터 및 상태 25–32

추가 실패 부팅 후 정상 부품으로 교체해 BOOT-004에서 정상 결과를 확인했다. 반복 로그 조회의 ID 불변, POST/SEL 및 부품 작업 이력 보존, flush 이후 커밋 실패 시 교체와 이벤트 롤백, 거절 요청의 상태·재고 보존, 동시 요청의 단일 성공과 멱등 재전송을 검증했다. 다른 교육생 및 같은 교육생의 새 회차에서 독립 재고를 확인했다. 공개 API·타임라인·AI 도구·키로 컨텍스트에서 내부 정답과 관측 전 정보가 없는 것을 단계별로 확인했다.

### Phase 3-1 콘텐츠 33

콘텐츠 4개가 통과했다. 비공개 가시성, 시드 및 기존 데이터 보존, SOP 접근과 Fake 색인을 검증했다.

### Phase 3-2 안전 및 전원 34

안전·전원 14개가 통과했다. 승인·대상·서비스, 잔류·ESD, 전원 복원과 거절 감사를 검증했다.

### POST 통합 실행

`python -m pytest -p no:cacheprovider --tb=short -q tests/test_post_recovery.py tests/test_post_safety.py tests/test_post_hardware.py` 결과 **25 passed**, 16.49초. Phase 3-1 4개, Phase 3-2 14개, Phase 3-3 7개다.

### 기본 애플리케이션 회귀 35

`python -m pytest -p no:cacheprovider --tb=short -q tests --ignore=tests/test_post_recovery.py --ignore=tests/test_post_safety.py --ignore=tests/test_post_hardware.py` 결과 **163 passed, 9 skipped**, 64.53초. 건너뛴 9개는 선택형 코퍼스 전용이다.

### 선택형 코퍼스 회귀 36

`python -m tests.qa_seed_corpus --apply --verify` 결과 시나리오·회차·호스트 이력 각 16건, 티켓 80건, SOP 20종의 상위 5개 검색 적중 20건, 101개 청크, 분석 컨텍스트 60건을 확인했다. `python -m pytest -p no:cacheprovider --tb=short -q tests/test_corpus_actions.py` 결과 **12 passed**, 16.26초.

### 운영 도구 포함 기존 회귀 37

`python -m pytest -p no:cacheprovider --tb=short -q --ignore=tests/test_post_recovery.py --ignore=tests/test_post_safety.py --ignore=tests/test_post_hardware.py`와 동일한 인자로 루트 스위트를 실행했다. 기존 `ops/requirements-discord.txt` 의존성을 임시 경로에 설치하고 기본 이미지의 라이브러리 뒤에 그 경로를 추가했다. 결과 **175 passed, 9 skipped**, 85.82초. Python 3.12의 `audioop` 사용 중단 예고 1건이 출력됐다.

### 프런트엔드 TypeScript와 Vite 38

`npm ci --no-audit --no-fund` 및 `npm run build`를 Node.js 24.22.3 임시 컨테이너에서 실행했다. `tsc --noEmit`과 Vite 8.3.8 빌드가 모두 통과했다. Windows의 Node.js 22.11.0으로도 빌드에 성공했으며 그 실행에서는 Vite 최소 Node 버전 경고가 표시됐다.

테스트 컨테이너에서 저장소를 읽기 전용으로 마운트하고 외부 포트 없는 임시 내부 네트워크를 사용했다. 분석과 임베딩은 Fake 공급자로 실행했다. 최초 실행에서 원본 디렉터리와 코퍼스 조회용 Fake 워커 URL 설정을 빠뜨려 테스트 환경을 재구성했다. 공개 경계 테스트는 조회마다 독립 Toolbox 세션을 구성해 기존 중복 호출 제한의 영향을 제거했다. 최종 결과는 위 각 검증에 기록했다. `git --no-optional-locks diff --check`를 통과했다.

## 명세와 구현의 차이

- 명세의 예시 `readings`는 기존 `observations` 배열로 표현했다. 구조화 관측에는 선택적 `evidence_id`, `source`, `boot_session_id`, `freshness`, `logs`와 조치별 세부 객체를 반환한다. 초기 콘솔·SEL 항목에는 절대 시각, 이후 부팅에는 상대 초를 넣는다.
- Phase 3-1의 승인 원본은 작업 유형만 열거한다. 해당 버전의 물리 변경 대상은 서버 내부의 시나리오 대상 슬롯을 사용하며, 물리 점검은 승인 범위 내의 전체 슬롯에서 가능하다. 서버 확인은 실제 제출된 슬롯·예비 부품 조합에 적용된다.
- 기존 QA 회차의 Phase 3-2 전원 순번은 원래 DIMM으로 수행한 부팅 기록으로 복원한다. 이 재구성에 학습자 관측 기록은 부여하지 않는다.
- 예비품 번호는 교육용 라벨이라 여러 회차에서 동일하다. 모든 조치는 인증된 회차의 자기 재고만 조회·검증·소비한다. 같은 라벨의 다른 회차 재고나 호환성 확인은 사용할 수 없다.

## Phase 3-4 인계와 진입 판단

- 판정 시 서버의 현재 전원 ON 상태와 최신 부팅의 구성 revision·작업 revision·전원 순번을 함께 확인한다. 이전 부팅의 관측은 감사 이력이고, 시스템 OFF 동안 얻은 보존 자료는 당시 열람한 자료로 구분한다.
- `boot.evidence`의 조치별 EV 키와 이벤트 영수증의 `boot_session_id`를 사용해 같은 세션에서 확보한 POST 통과, 인벤토리 일치, SEL의 신규 관련 오류 0건을 확인할 수 있다. `BOOTLOADER_STARTED`는 OS 부팅 단계다. EV-15의 부팅 완료·SSH·시스템·커널 통합 확인과 EV-16 정상화·작업 기록을 Phase 3-4에서 연결해야 한다.
- 신규 기술 관측과 회차의 서비스 OOS, 티켓 상태, 최종 Resolve 판정은 서로 다른 계약이다. Phase 3-5의 키로 정책, 이후 평가·브라우저 인수 및 실제 Gemini 검증은 후속 범위다.
- **Phase 3-4 진입 가능.** Phase 3-3의 필수 구현·검증에 남은 차단 사항이 없다. 실제 Gemini와 학습자 브라우저 인수는 후속 단계에서 검증한다.
