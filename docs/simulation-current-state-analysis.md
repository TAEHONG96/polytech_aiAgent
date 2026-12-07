# DCO 티켓 어시스턴트 시뮬레이션 현행 분석

## 1. Executive Summary

분석 기준은 `dev`의 `8c1097d`다. 소스, ORM·Alembic, 시드, 문서, 테스트를 정적으로 대조했다. 등록 수는 저장소가 정의하는 공급 범위다. 배포 DB의 실제 적재 여부와 브라우저·공급자 실행 결과는 이번 검토에서 확인하지 않았다.

- 마이그레이션 기본 시나리오 2버전·4개 티켓 템플릿과 선택 적재 코퍼스 8종×2버전·80개 템플릿이 있다. 같은 템플릿을 시작할 때마다 개별 실행 티켓이 생성된다. 별도로 운영 RAG용 정적 합성 티켓 시드가 있다.
- 부팅 v1.1은 POST 정지와 부팅 볼륨 자료 부족을 구분하여 인계한다. 메모리 v1.1은 ECC 관측, 교체 조건 확인, 가상 교체, 재진단을 지원한다. 유지보수 직후 POST 실패에서 재장착 실패를 거쳐 예비 DIMM 교체로 복구하는 통합 사례는 없다.
- 서버가 조치 선행 조건과 상태를 저장한다. v1.1의 관측값은 발행 설정에서 읽는 고정 자료이며 최초 설명과 이전 교대 기록에도 일부 중복된다. 특히 키로는 수행 조치와 무관하게 호스트 오류 코드를 읽는다.
- 현재 시연 목표에는 **대안 B**가 적합하다. 새 발행 버전에 증거 공개, 재장착 후 분기, 종료 검증을 제한적으로 추가하고 AI·키로·평가의 공통 증거 경계를 맞춘다.

## 2. 현행 시뮬레이션 아키텍처

| 모델·테이블 | 주요 필드와 제약 |
| --- | --- |
| `Scenario` / `simulation_scenarios` | `scenario_key, version` 유일. `virtual_start_at, timezone, is_published, config`. 설정에 인수 요약, 카탈로그, 규칙 버전과 일부 버전의 관측 정의가 있다. |
| `ScenarioShiftSlot` / `scenario_shift_slots` | 시나리오별 `slot_order` 유일, 0~2. A~D 조, DAY/NIGHT, 시작 < 종료, 1번 교육생 및 양쪽 Bot. `schedule`이 정확히 세 슬롯, 경계 연속성, 현재 슬롯과 시작 시각 일치를 검사한다. |
| `ScenarioHost` / `scenario_hosts` | 시나리오별 `host_key`, 호스트명, 별칭, `initial_state` JSONB. |
| `ScenarioTicketTemplate` / `scenario_ticket_templates` | 시나리오별 `template_key`, 동일 시나리오 호스트를 지정하는 복합 FK, `initial_ticket`, `detected_at`, `origin=INITIAL/CARRYOVER`. |
| `SimulationRun` / `simulation_runs` | `user_id, scenario_id, status, started_at, completed_at, incoming_report_snapshot, last_event_sequence`, 시작 멱등 키, 최종 인계 ID·리비전. 사용자당 ACTIVE 하나의 부분 유일 인덱스. |
| `SimulationRunHost` / `simulation_run_hosts` | 실행·시나리오 호스트 복합 키, 동일 시나리오 FK, 가변 `state` JSONB. |
| `Ticket`, `TicketEvent` / `tickets`, `ticket_events` | 실행·시나리오·호스트·템플릿·출처, 티켓 상태와 버전. 이벤트에 실행 순번, 작업자·시각·유형, 조치·결과 JSON 및 실행 내 요청 멱등 정보. |
| `ScenarioIncident` / `scenario_incidents` | 시나리오·호스트, 발생 시각, 제목, 오류 코드, 과거 해결 내용, 승인, 벡터·프로필. 시나리오별 사건 키 유일. |
| `LearningEvent` / `simulation_learning_events` | 동일 실행·티켓, 순번, HOST_HISTORY/SOP × VIEWED/USED. USED만 조치 이벤트 FK를 가지며 동일 자료·활동 중복을 제한한다. |
| `TicketWork`, `Handover`, `HandoverRevision`, `HandoverItem` | `ticket_work`에 운영 작업 항목, `handovers`에 실행·작성자·버전·상태, `handover_revisions`에 버전 스냅샷, `handover_items`에 인계 티켓 자료. |
| `SimulationEvaluation`, `SimulationTicketEvaluation` | `simulation_evaluations`에 실행당 하나, 최종 리비전 FK, 규칙 버전, 고정 입력·처리 상태. `simulation_ticket_evaluations`에 티켓별 활동·최종 상태·판정·근거·설명. |

근거는 [시뮬레이션 모델](../app/simulation/models.py), [티켓 모델](../app/models.py), [인계 모델](../app/handover/models.py), [Alembic 0005~0011](../migrations/versions)이다.

```mermaid
flowchart LR
    S["발행 Scenario 버전"] --> SL["이전 Bot / 교육생 / 다음 Bot"]
    S --> SH["ScenarioHost · 초기 상태"]
    S --> T["ScenarioTicketTemplate · 초기 티켓·이전 관측·SOP 참조"]
    SH --> T
    SH --> H["SimulationRunHost · 가변 상태"]
    SH --> I["ScenarioIncident · 승인된 과거 이력"]
    S --> R["SimulationRun · 사용자 소유"]
    R --> H
    T --> RT["실행별 Ticket"]
    R --> RT
    RT --> E["TicketEvent · 관측·조치·메모·변경"]
    RT --> W["TicketWork · 후속 작업"]
    RT --> L["LearningEvent · SOP/이력 확인·활용"]
    W --> O["발신 인계와 확정 리비전"]
    E --> O
    O --> G["고정 입력과 티켓별 평가"]
    L --> G
```

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: 발행 버전 선택 및 복제
    ACTIVE --> PAUSED: 다른 실행 시작 또는 재개 시 전환
    PAUSED --> ACTIVE: 소유 회차 재개
    ACTIVE --> COMPLETED: 발신 인계 최종 확정
    COMPLETED --> [*]
```

- `routes.start/clone_seed`는 사용자별 트랜잭션 잠금과 멱등 키를 이용해 실행, 가변 호스트, 새 UUID의 티켓, 인수 스냅샷을 만든다. `observed_history`가 있다면 시각순으로 `scenario_observation`을 복제하고 색인 조건을 확인한다. 현재 교대의 관측·조치 이벤트는 실행 순번을 공유한다. 가상 현재 시각은 시작값 고정이며 행위 기록은 실제 시각을 쓴다. Bot 슬롯은 일정과 사전 작성 자료의 역할을 한다.
- `access.find_run`은 실행 ID와 소유자를 함께 확인하고 변경은 ACTIVE에 한정한다. `worker_scope`, 티켓 복합 FK, 운영 경로와 교육 경로의 구분, 검색 필터, 근거 조회 재인가가 같은 경계를 지킨다. 교육생은 회차 간에도 상태를 공유하지 않는다. 승인 SOP와 시나리오 과거 사례는 공통 읽기 자료다.
- 티켓은 `open → in_progress / waiting / resolved`, `in_progress → waiting / resolved`, `waiting → in_progress / resolved`, `resolved → closed / in_progress`, `closed → in_progress`로 전이한다. 해결 요약과 미완료 작업 조건은 `tickets.Transition/transition_ticket`에서 확인한다. 호스트 건강과 사용자가 선택하는 티켓 상태는 별도다.
- 기본 자료는 마이그레이션 `0005.seed`, `0007.publish`가 발행한다. 코퍼스는 `qa_seed_corpus.build_scenarios/ensure_sops/ensure_host_history`의 전용 Fake QA 적재 경로로 공급된다. UUIDv5와 버전·설정 지문, SOP 해시·원본 바이트를 검사한다. 발행 설정·호스트·티켓을 보호하는 트리거가 있으므로 수정은 새 버전 발행 방식이 맞다. 별도 시나리오 편집 UI는 확인되지 않았다. 전용 코퍼스 DB 목록에서는 기본 버전들이 숨겨지지만 시작 API의 조건은 발행 여부다. 코퍼스의 일부 행동은 키·버전 허용 목록에 묶이므로 새 버전 등록만으로 그대로 활성화되지 않는다.
- `Case`는 작성용 dataclass로 제목·증상·로그 요약·이전 작업·다음 조치·영향·steps·선택 오류 코드를 가진다. 런타임은 호스트 UUID별 `config.guided_cases`의 `window, steps`를 쓴다. `step`은 코드·표시·메시지·readings와 순서·변경 설정을 담고, `reading`은 값·단위·대상·이전 값·기준을 담는다. `maximum` 초과 또는 `expected` 불일치가 이상, 기준이 있고 누락·이상이 없으면 정상이다. 값 `None`은 누락이며 다른 항목이 이상이면 누락과 이상이 공존할 수 있다. `validate_data`는 동일 사례 내 코드 중복, 먼저 정의된 단계만 참조, 관측 자료 존재, 선행 조건 차단 메시지를 검증한다. `handoff`는 담당·재확인 항목·시점을 반환하고 메모를 요구한다. `request`는 담당·요청 자료·시점과 `REQUEST_RECORDED`를 기록한다. 둘 다 조치 결과이며 실제 통지·회신·보고서 확정은 일어나지 않는다.

## 3. 시나리오 전수 조사 결과

### 공급 범위와 기본 실습

`routes.create_training_ticket`은 교육생이 현재 실행의 기존 호스트에 임의 제목·증상의 `USER_CREATED` 티켓을 추가할 수 있게 한다. 이는 개별 티켓이며 신규 시나리오나 호스트 정의는 생성하지 않는다. 규칙은 호스트 상태와 발행 설정을 공유하므로 같은 호스트의 티켓은 같은 가변 상태를 본다.

| 시나리오·템플릿 | 최초 티켓·증거 | 조치·순서·결과 및 처리 | SOP·평가 |
| --- | --- | --- | --- |
| dco-basic 1.0 / storage-latency | 스토리지 응답 지연, storage P2 진행, 야간 지연 경보, 이전 교대 인수 | 호스트 degraded, 카탈로그 없음. 상태·문서·인계 기능 이용 | 시드 직접 참조 없음. 기본 규칙 |
| dco-basic 1.0 / memory-alert | 메모리 진단 경보, compute P3 열림, 시작 시 합성 경보 | 호스트 degraded, 카탈로그 없음 | 시드 직접 참조 없음. 기본 규칙 |
| dco-basic 1.1 / storage-latency | 동일 최초 티켓. STORAGE_LATENCY와 승인된 이전 동일 호스트 지연 사례 | BMC→스토리지 점검→재진단. 지연 지속을 기록하고 인계. 서버 상태 확인도 가능 | 템플릿 SOP 연결 없음. BMC·점검·재진단 및 인계 평가 |
| dco-basic 1.1 / memory-alert | 동일 최초 티켓. MEM_ECC_ERROR와 승인 과거 ECC 교체 사례 | BMC→메모리 점검→가상 교체→재진단. 교체 시 verification_pending, 재진단 시 healthy·코드 제거. 교체 전 재진단, 반복 교체 차단 | 별도 승인 메모리 SOP seed. 기본 순서·검증 평가 |

기본 시나리오 이름은 데이터센터 장애 대응 기초다. 1.0 시나리오 UUID는 `d1000000-0000-4000-8000-000000000001`, 1.1은 `d3000000-0000-4000-8000-000000000001`이다. 0007의 동시각·미래·미승인 과거 사례 3건은 경계 검증용이며 해당 메모리 티켓의 승인·발생 전 조건을 통과하지 않는다.

### 코퍼스 버전별 실행 규칙

| 시나리오 키 접미사 | v1.0의 서버 행동과 판정 | v1.1의 두 인수 티켓과 정상·비정상 경로 |
| --- | --- | --- |
| boot | POST 로그: 정지면 ISSUE_FOUND, 부팅 장치 단계까지 진행했으면 POST NO_ISSUE. 부팅 순서 비교와 볼륨 점검. 부품 복구 조치 없음 | 01 POST 180초 >120초 + 첫 항목 OS 볼륨 일치 → 메모를 남겨 서버 관리 인계. 02 POST 완료 + 볼륨 목록 없음 → 배열·볼륨·매핑 요청, 초기화 보류 |
| memory | ECC 비교·BMC→메모리 점검→미교체 ECC 호스트만 교체→재진단. 프로세스 압박은 관측 위주 | 01 ECC 24건 증가 및 A1·승인·이중화 일치 → 교체 → ECC 0·서비스 정상, healthy. 02 94%·OOM 2와 ECC 0 구분 → 배치 자료 요청 |
| storage | 지연·배치 이력·우회 확인을 제공. PATH_DOWN/STORAGE_LATENCY 우회 확인→1회 전환→지연 재측정 건강 회복. 기본 스토리지 재진단 문구는 지연 지속 | 01 1850ms·38건 이상 및 우회 시험 통과 → 전환 → 140ms·4건, 기존 경로 위험을 남겨 인계. 02 활성 1/2, 우회 표본 누락 → 전환 없이 경로 자료 요청 |
| network | 포트 비교·우회 확인→전환→손실 재측정. 오류 코드가 없으면 우회 확인 불충분 | 01 양단 비교·우회 시험 후 전환, 손실 4%→0.2%, 원래 경로 CRC·이중화 인계. 02 반대편·우회 표본 부족으로 전환 차단, 자료 요청·인계 |
| power | 입력 점검, 시설 확인 요청 후 상위 조회에 요청 상태 반영. 시설 원인에 대한 회신 자료 없음 | 01 A 정상/B 없음과 서비스 20/20 → 시설 점검 인계. 02 상위 분기·인접 장비 자료 없음 → 시설 자료 요청 |
| bmc | 관리·서비스·대체 콘솔 별도 관측. BMC 01은 타임아웃·서비스 정상·콘솔 성공, 03은 정상, 다른 BMC 호스트의 해당 표본은 부족 | 01 업무 30/30, BMC 3회 타임아웃, 관리망 비교·대체 콘솔 확인 → 관리 담당 인계. 02 비교 표본·콘솔 자료 누락 확인 → 관리망 자료 요청, 21:00 KST 재확인 |
| major | 서비스 영향·지표 요청·공통 시간선·관찰·재발·잔여 위험. 시간선·잔여 위험 메모 필수 | 01 인증 12%, 파일 8%, 조회 0.5%, 기준 1%와 변경 시각 비교 → 공통 시간선. 02 인증 6%, 파일 0.7%, 조회 없음 → 누락 자료 요청·전체 복구 보류 |
| recovery | 관찰 시작·전후 비교·재발 확인·잔여 위험 기록. 티켓 자산에 따라 스토리지·네트워크 조치도 제공 | 01 관찰 시작→최대 3.2%·재발 2회→위험 인계. 02 응답 지연과 대기열 표본 누락 구분→동일 구간 자료 요청 |

아래 표의 ID는 `synthetic-ops-{분류}@{버전}/ticket-NN`이다. 03~05는 v1.1에서도 최초 자료를 재사용한다. 이들의 조치는 개별 v1.1 Case 없이 해당 자산의 카탈로그와 일반 코퍼스 조치를 적용한다. 01~02는 v1.1 전용 증거와 조건이 아래 버전별 표에 있다. 코퍼스의 QA 판정·기대 처리 열은 `corpus_expectations.py`의 오프라인 기대값이다. 실제 평가 규칙은 §7과 위 표에 설명한 v1.1 특례를 적용한다. 초기 상태 순서는 진행·대기·해결/종료·열림·열림이며, 앞 세 건은 이전 교대 출처다. 시드의 진단 로그가 최초 설명과 이전 관측 이벤트에 들어가므로 자료를 열기 전에도 티켓에서 로그 일부를 볼 수 있다.

#### boot · 부팅 장애


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | POST 초기화 정지 · in_progress · P2 | POST 정지 · 재부팅 후 콘솔이 초기화 화면에서 멈춤 | POST=0x15, console_elapsed=180s | BMC 콘솔 확보 및 마지막 코드 기록 → 마지막 정상 POST 코드와 변경 기록 비교 | POST 초기화 단계 장애, 원인 미확정 / POST 0x15와 콘솔 정지 / 정상 코드와 변경 이력 대조 / handover | post |
| 1.0/ticket-02 | 부팅 볼륨 미인식 · waiting · P2 | 부팅 볼륨 · POST를 통과했으나 OS 시작 실패 | BOOT_DEVICE_MISSING, volume inventory unavailable | 부팅 순서 캡처, 배열 상태 조회 요청 → 스토리지 담당 조직에서 볼륨 상태 확인 | 부팅 볼륨 또는 부팅 항목 문제 / POST 통과와 볼륨 조회 불가 / 배열 상태 확인 전 초기화 금지 / insufficient | boot-device |
| 1.0/1.1/ticket-03 | 콘솔 표시 지연 · resolved · P3 | POST 정지 · 부팅 화면이 잠시 검게 표시됨 | POST=complete, service_probe=pass | 콘솔 재접속과 서비스 응답 확인 완료 → 다음 재부팅 시 콘솔 지연 재발 여부 관찰 | 콘솔 표시 지연 해소 / POST 완료와 서비스 응답 정상 / 재발 시 관찰, 별도 후속 작업 없으면 종료 / resolved | post |
| 1.0/1.1/ticket-04 | 복구 부팅 항목 반복 선택 · open · P3 | 부팅 볼륨 · 정상 장치 대신 복구 항목이 간헐 선택됨 | boot_entry=recovery, selected_twice=true | 초기 콘솔 캡처와 알림 접수 → 정상 장치 상태와 UEFI 순서 대조 | 복구 항목 반복 선택 / 복구 항목 2회 선택 / 정상 장치 상태와 UEFI 비교 / recurrence | boot-device |
| 1.0/1.1/ticket-05 | 부팅 로그 수집 누락 · open · P4 | POST 정지 · 사용자가 부팅 지연을 보고했으나 기록이 없음 | console_capture=missing, BMC clock unverified | 증상 시각 범위만 확보 → 시각 동기화와 콘솔 로그 수집 | 판정 보류 / 콘솔 로그 및 시각 근거 없음 / 시각 동기화와 로그 확보 / insufficient | post |

동일 호스트 이력은 ticket-04에 한 건이다. 정상 볼륨 대신 복구 항목 선택 · UEFI 항목을 비교해 정상 볼륨을 선택했고 재부팅 한 차례를 검증했습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | POST 초기화 정지와 부팅 순서 대조 · in_progress · P2 | 재부팅한 가상 서비스 호스트가 초기화 화면에 머물고 있습니다. / 해당 호스트는 서비스 요청을 처리하지 못하고 대체 호스트가 요청을 처리 중입니다. | 마지막 POST 코드 0x15 · 대기 180초 · 완료 기준 120초 | 이전 교대가 콘솔 화면과 마지막 정상 부팅 설정을 확보했습니다. → POST 로그와 부팅 순서를 비교하고 서버 관리 담당에 초기화 점검을 넘기기 | CHECK_POST_LOG → CHECK_BOOT_ORDER → RECORD_REMAINING_RISK (after CHECK_POST_LOG + CHECK_BOOT_ORDER) | boot-training-v1.1 |
| 1.1/ticket-02 | POST 통과 후 부팅 볼륨 자료 부족 · waiting · P2 | POST는 완료했지만 운영체제를 시작하지 못했습니다. 볼륨 목록이 수집되지 않았습니다. / 운영체제가 올라오지 않은 호스트 한 대가 서비스 대상에서 제외되었습니다. | POST 완료 · 첫 번째 부팅 항목 OS 볼륨 · 논리 볼륨 목록 미수집 | 콘솔 기록과 UEFI 설정을 확보했습니다. 배열과 볼륨 상태는 담당자가 확인해야 합니다. → 논리 볼륨 확인 후 현재 목록과 매핑 자료를 요청하고, 초기화는 보류 | CHECK_POST_LOG → CHECK_BOOT_VOLUME → REQUEST_ADDITIONAL_METRICS (after CHECK_POST_LOG + CHECK_BOOT_VOLUME) | boot-training-v1.1 |

#### memory · 메모리 장애


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | 동일 슬롯 ECC 증가 · in_progress · P2 | 메모리 ECC · 가상 메모리 슬롯 한 곳에 경보가 반복됨 | MEM_ECC_ERROR, DIMM=A1, delta=24 | BMC 이벤트와 호스트 성능 지표 대조 → BMC 메모리 진단 후 슬롯을 점검 | 슬롯 A1 ECC 오류 / A1 오류 증가와 BMC 이벤트 / 슬롯 확인, 승인된 교체 뒤 재진단 / handover | ecc |
| 1.0/ticket-02 | 프로세스 메모리 압박 · waiting · P2 | 메모리 압박 · 작업 프로세스가 반복 재시작함 | OOM=2, rss=94%, ECC_delta=0 | 프로세스 사용량과 ECC 기록 수집 → 배치 작업 메모리 사용량 확인 | 프로세스 메모리 압박 가설 / OOM 2건, RSS 94%, ECC 증가 없음 / 배치 사용량 확인, 부품 교체 보류 / insufficient | memory-capacity |
| 1.0/1.1/ticket-03 | 메모리 경보 복구 확인 · resolved · P3 | 메모리 ECC · 이전 교대에서 슬롯 오류를 처리함 | post_validation=pass, ECC_delta=0 | 교체 뒤 재진단과 서비스 응답 확인 완료 → 다음 관찰 창에서 ECC 증가 여부 확인 | 교체 후 복구 관측 / 재진단 통과와 ECC 증가 없음 / 재발 관찰 기준 남기기 / resolved | ecc |
| 1.0/1.1/ticket-04 | 교체 뒤 동일 슬롯 경보 재발 · open · P2 | 메모리 ECC · 이전 교체 후 같은 위치에서 오류가 다시 발생 | MEM_ECC_ERROR, DIMM=B2, recurrence=2 | 교체 전후 슬롯과 증상 시각 기록 → 모듈 외 슬롯 및 경로를 함께 조사 | 동일 슬롯 재발 / B2에서 교체 뒤 재발 / 슬롯·경로를 추가 조사 / recurrence | ecc |
| 1.0/1.1/ticket-05 | 메모리 알림 원인 미분류 · open · P4 | 메모리 압박 · 메모리 경보만 수신함 | memory_alarm=1, process metrics absent | 경보 발생 시각과 호스트 확인 → 프로세스 지표와 BMC 이벤트 추가 수집 | 경보 원인 판정 보류 / 프로세스 지표 없음 / 사용량과 BMC 시간대 대조 / insufficient | memory-capacity |

동일 호스트 이력은 ticket-04에 한 건이다. B2 슬롯 ECC 최초 경보 · B2 모듈을 가상 교체했습니다. 재진단과 30분 관찰에서 ECC 증가는 없었습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | A1 슬롯 ECC 증가와 교체 후 확인 · in_progress · P2 | 같은 가상 메모리 슬롯에서 정정 오류가 반복됐습니다. / 예비 호스트로 서비스가 유지되며 해당 슬롯은 점검 대상입니다. | A1 · 30분간 ECC 24건 증가 · 모의 교체 승인과 이중화 확인 | 경보 슬롯과 점검 창을 인수했습니다. 가상 교체 전 현재 카운터를 확인해야 합니다. → ECC와 교체 조건을 확인한 뒤 가상 교체하고 같은 슬롯의 재진단을 기록 | COMPARE_ECC_COUNTERS → CHECK_MEMORY → REPLACE_MEMORY (after_issue COMPARE_ECC_COUNTERS, after_normal CHECK_MEMORY) → RERUN_DIAGNOSTICS (after REPLACE_MEMORY) | memory-training-v1.1 |
| 1.1/ticket-02 | 프로세스 메모리 압박과 배치 이력 누락 · waiting · P2 | 배치 처리 중 프로세스가 두 번 재시작했습니다. 배치별 메모리 소비 이력이 없습니다. / 재시작으로 해당 배치 처리가 지연됐으며 다른 서비스의 영향은 확인 중입니다. | 작업 프로세스 최대 94% · OOM 2건 · 같은 구간 ECC 증가 0건 | 프로세스 상태와 하드웨어 경보를 분리했습니다. → OOM 시각의 배치 이력과 메모리 한도를 확인하고 부품 교체는 보류 | CHECK_PROCESS_MEMORY → COMPARE_ECC_COUNTERS → REQUEST_ADDITIONAL_METRICS (after CHECK_PROCESS_MEMORY + COMPARE_ECC_COUNTERS) | memory-training-v1.1 |

#### storage · 스토리지 장애


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | 파일 저장 지연 · in_progress · P2 | 스토리지 지연 · 파일 저장 요청이 느려짐 | STORAGE_LATENCY, p95=3200ms, queue=48 | 읽기와 쓰기 지연 차이 기록 → 배치 시간대와 대기열 변화를 대조 | 대기열 증가와 지연의 상관성 / p95 3200ms와 대기열 48 / 배치와 읽기·쓰기 차이 확인 / handover | storage-latency |
| 1.0/ticket-02 | 스토리지 경로 축소 · waiting · P2 | 스토리지 경로 · 경로 두 개 중 하나가 사용 불가 | PATH_DOWN, active_paths=1 | 정상 경로의 I/O 유지 여부 확인 → 비정상 경로 상태를 담당 조직에 요청 | 스토리지 경로 한 개 손실 / 활성 경로 1개 / 정상 경로 보존 및 나머지 경로 확인 / insufficient | storage-path |
| 1.0/1.1/ticket-03 | 백업 구간 일시 지연 · closed · P3 | 스토리지 지연 · 배치 종료 후 응답이 정상으로 돌아옴 | p95=42ms, queue=2 | 배치 종료 뒤 응답과 대기열 정상 확인 완료 → 다음 배치 때 동일 지표 비교 | 백업 종료 뒤 응답 회복 / 42ms와 대기열 2 / 다음 배치 기준선 비교 / resolved | storage-latency |
| 1.0/1.1/ticket-04 | 복제 경로 오류 재발 · open · P2 | 스토리지 경로 · 복제 경로 경보가 두 번째 발생함 | PATH_DOWN, recurrence=2, replica_lag=18s | 경보와 복제 지연 시각 상관관계 기록 → 경로별 오류 카운터와 동기화 상태 확인 | 복제 경로 재발 / 경보 2회와 복제 지연 18초 / 경로별 오류와 배열 상태 확인 / recurrence | storage-path |
| 1.0/1.1/ticket-05 | 지연 측정 구간 불명 · open · P4 | 스토리지 지연 · 지연 신고가 있으나 클라이언트 측정이 없음 | server_p95=unknown, trace_id=absent | 볼륨 ID 대신 가상 호스트 범위만 확보 → 양단에서 같은 시각의 응답 측정 | 측정 경계 판정 불가 / 서버·클라이언트 측정 부족 / 동시 양단 측정 / insufficient | storage-latency |

동일 호스트 이력은 ticket-04에 한 건이다. 복제 경로 일시 단절 · 우회 경로에서 복제 대기열이 줄고 동기화가 재개됐습니다. 기본 경로는 관찰 대상으로 남겼습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | 파일 응답 지연과 가상 우회 후 재측정 · in_progress · P2 | 파일 쓰기 요청이 지연됩니다. 독립된 우회 경로의 서비스 시험 결과를 확인할 수 있습니다. / 파일 저장 지연이 한 서비스에 집중됐고 데이터 손실 여부는 확인 범위 밖입니다. | 파일 쓰기 p95 1,850ms · 대기열 38건 · 기존 경로는 점검 필요 | 기존 경로와 우회 경로의 대상을 구분했습니다. 가상 전환 전 우회 시험이 필요합니다. → 우회 시험이 정상이면 가상 전환 후 같은 서비스에서 지연을 재측정 | MEASURE_STORAGE_LATENCY → CHECK_REDUNDANT_PATH → SWITCH_REDUNDANT_PATH (after_issue MEASURE_STORAGE_LATENCY, after_normal CHECK_REDUNDANT_PATH) → RERUN_DIAGNOSTICS (after SWITCH_REDUNDANT_PATH) | storage-training-v1.1 |
| 1.1/ticket-02 | 이중 경로 축소와 대체 경로 시험 누락 · waiting · P2 | 스토리지 경로를 하나만 사용할 수 있습니다. 우회 쪽은 시험하지 못했습니다. / 파일 서비스는 응답하지만 이중화가 줄어든 상태입니다. | 활성 경로 1개 · 우회 I/O 시험 미수집 · 기존 경로는 요청 처리 중 | 현재 연결만 확인했습니다. 담당 조직의 경로별 로그가 필요합니다. → 우회 경로 시험 자료를 요청하고 현재 경로를 유지 | CHECK_STORAGE → CHECK_REDUNDANT_PATH → REQUEST_ADDITIONAL_METRICS (after CHECK_STORAGE + CHECK_REDUNDANT_PATH) | storage-training-v1.1 |

#### network · 네트워크 장애


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | 업링크 반복 플랩 · in_progress · P2 | 링크 플랩 · 가상 업링크의 연결이 반복적으로 끊김 | LINK_FLAP, transitions=7, CRC_delta=130 | 양단 포트 기록과 정상 우회 경로 확인 → 오류 증가 구간을 좁히고 단일 경로 점검 | 링크 불안정, 특정 장비 단정 금지 / 플랩 7회와 CRC 증가 / 양단 비교 및 한 경로 단위 점검 / handover | link-flap |
| 1.0/ticket-02 | 특정 구간 패킷 손실 · waiting · P2 | 네트워크 경로 · 서비스 일부 요청에서 손실이 발생함 | PACKET_LOSS=4%, peer sample missing | 게이트웨이와 로컬 드롭 카운터 확보 → 반대편 측정값 수집 뒤 구간 확정 | 손실 위치 미확정 / 손실 4%와 반대편 측정 누락 / 상대 지점 측정 / insufficient | network-path |
| 1.0/1.1/ticket-03 | 포트 오류율 회복 · resolved · P3 | 링크 플랩 · 점검 후 링크가 안정화됨 | CRC_delta=0, link_flaps=0, window=30m | 양단 오류 증가와 서비스 응답 정상 확인 완료 → 다음 근무에서 카운터 한 번 더 확인 | 링크 안정화 확인 / 30분 동안 플랩과 CRC 증가 없음 / 다음 교대에 감시 기준 전달 / resolved | link-flap |
| 1.0/1.1/ticket-04 | 야간 링크 오류 재발 · open · P2 | 링크 플랩 · 전일과 같은 시간대에 포트 경보가 다시 발생 | LINK_FLAP, previous_alert=night-window | 재발 시각과 우회 경로 활성 상태 기록 → 동일 시간대 배치·변경 내역 대조 | 특정 시간대 링크 재발 / 동일 야간 시간대와 우회 경로 / 배치와 구성 변경 대조 / recurrence | link-flap |
| 1.0/1.1/ticket-05 | 단일 지점 통신 지연 · open · P4 | 네트워크 경로 · 한 측정 지점에서만 지연 알림을 수신 | probe_A=180ms, probe_B=not_collected | 첫 측정 지점의 경로와 시각 저장 → 두 번째 지점에서 동일 조건으로 측정 | 단일 지점 지연으로는 경계 불명 / 반대편 측정 없음 / 같은 조건의 두 번째 측정 / insufficient | network-path |

동일 호스트 이력은 ticket-04에 한 건이다. 야간 업링크 불안정 · 배치 시간대에 해당 포트의 CRC가 증가했습니다. 우회 경로에서 30분간 손실률이 기준선으로 복귀했습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | 업링크 반복 플랩 · in_progress · P2 | 서비스 시험 요청에 간헐 손실이 발생합니다. / 서비스 시험 요청 A에서 10분 동안 4.0% 손실. 관리망 응답은 정상. | 19:45–19:55 KST · LINK_FLAP · 플랩 7회 · 로컬 CRC +130건 · 서비스 손실률 4.0% | 로컬 포트 경보와 서비스 영향을 확인했습니다. 양단 비교와 우회 시험은 이번 교대에서 수행해야 합니다. → 양단 카운터와 우회 시험을 확인한 뒤 조치 여부를 결정 | 양단 카운터·우회 시험 → 전환 → 같은 대상 손실 재측정 | network-triage-v1.1 |
| 1.1/ticket-02 | 특정 구간 패킷 손실 · waiting · P2 | 서비스 일부 요청에서 통신이 끊깁니다. / 서비스 시험 요청 B의 로컬 경계에서 10분 동안 4.0% 손실. 전체 영향 범위는 확인 중. | 19:45–19:55 KST · PACKET_LOSS · 로컬 손실률 4.0% · 상대편 표본 미수집 | 로컬 지표를 확보했습니다. 상대편과 우회 경로 시험 결과는 아직 받지 못했습니다. → 누락된 표본과 우회 시험 결과를 확인한 뒤 손실 구간을 좁힐 것 | 양단 비교 → 누락 표본 요청 · 전환 거부 | network-triage-v1.1 |

전용 관측 원자료 (`tests/corpus_network.py`)

```json
{
  "ticket-01": {
    "window": "19:45–19:55 KST (10분)",
    "local_port": "SIM-NETWORK-01/UP1",
    "peer_port": "SIM-PEER-01/P17",
    "flaps": 7,
    "local_crc_delta": 130,
    "peer_crc_delta": 0,
    "alternate_path": "SIM-NETWORK-01/UP2",
    "alternate_link": "연결",
    "alternate_probe": true,
    "probe_target": "서비스 시험 요청 A",
    "loss_pct": 4.0,
    "switched_loss_pct": 0.2,
    "loss_limit_pct": 0.5
  },
  "ticket-02": {
    "window": "19:45–19:55 KST (10분)",
    "local_port": "SIM-NETWORK-02/UP1",
    "peer_port": "SIM-PEER-02/P18",
    "flaps": 0,
    "local_crc_delta": 0,
    "peer_crc_delta": null,
    "alternate_path": "SIM-NETWORK-02/UP2",
    "alternate_link": null,
    "alternate_probe": null,
    "probe_target": "서비스 시험 요청 B",
    "loss_pct": 4.0,
    "peer_owner": "상대편 네트워크 담당"
  }
}
```

#### power · 전원 장애


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | 전원 이중화 상실 · in_progress · P2 | 전원 · 한 전원 입력에서 경보가 발생함 | PSU_REDUNDANCY_LOST, input_B=absent | 정상 입력과 서비스 연속성 확인 → 시설 담당 조직에 분기 이벤트 대조 요청 | 전원 이중화 상실 / 입력 B 부재 및 서비스 지속 / 정상 경로 유지, 시설 확인 / handover | power |
| 1.0/ticket-02 | 상위 전원 분기 상태 대기 · waiting · P2 | 전원 · 서버 전원 경보와 분기 경보가 같은 시간대에 발생 | PSU_B=fail, upstream_event=unknown | BMC 이벤트 내보내기 및 시설 확인 요청 → 분기 확인 전 정상 전원 경로 유지 | 상위 분기와의 인과 미확정 / PSU B 실패와 분기 상태 미확인 / 시설 로그 대조 전 변경 보류 / insufficient | power |
| 1.0/1.1/ticket-03 | 이중 입력 복구 · resolved · P3 | 전원 · 한쪽 입력 경보가 해제됨 | input_A=present, input_B=present, redundancy=ok | 두 입력 및 서비스 지표 정상 확인 완료 → 다음 관찰 창에서 경보가 없는지 확인 | 이중화 복구 확인 / A와 B 입력 모두 정상 / 복구 근거 보존 / resolved | power |
| 1.0/1.1/ticket-04 | 짧은 전원 경보 반복 · open · P2 | 복구 감시 · 정상으로 돌아왔다가 경보가 다시 발생 | redundancy_transitions=3, last_alert=08:00 | 경보 시간선과 영향 장비 수 기록 → 관찰 창을 설정하고 재발 시 시설 인계 | 단기 전원 경보 재발 / 이중화 상태 전환 3회 / 관찰 기준 설정 및 재발 시 인계 / recurrence | incident-recovery |
| 1.0/1.1/ticket-05 | 전원 입력 센서 데이터 누락 · open · P4 | 전원 · 관리 화면에 전원 데이터만 비어 있음 | PSU_sensor=not_available, service_probe=pass | 서비스 정상 확인 및 센서 누락 접수 → 대체 경로에서 전원 상태를 확인 | 실제 입력 장애인지 미확인 / 센서 누락과 서비스 정상 / 대체 경로로 입력 확인 / insufficient | power |

동일 호스트 이력은 ticket-04에 한 건이다. 이중 전원 입력 단기 경보 · 서비스는 계속 응답했고 입력 경보가 해제됐습니다. 시설팀은 분기 원인을 확인하지 못했습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | B 입력 상실과 서비스 지속 확인 · in_progress · P2 | 이중 전원 입력 중 B에서만 입력 상실 경보가 발생했습니다. / 서비스는 응답 중이며 전원 경로가 하나만 남았습니다. | A 정상 · B 입력 없음 · 업무 요청 20건 중 20건 성공 | 업무 영향과 전원 이중화 경보를 분리해 접수했습니다. → A/B 입력과 서비스 응답을 확인해 시설 담당에게 후속 점검을 인계 | CHECK_POWER_INPUTS → CHECK_HOST_SERVICE → RECORD_REMAINING_RISK (after CHECK_POWER_INPUTS + CHECK_HOST_SERVICE) | power-training-v1.1 |
| 1.1/ticket-02 | 전원 경보와 상위 분기 시간선 부족 · waiting · P2 | B 입력 경보와 시설 분기 알림이 비슷한 시간에 발생했지만 두 이벤트의 시각을 대조하지 못했습니다. / 가상 호스트 한 대에서 전원 이중화가 줄었으며 주변 장비 영향은 미확인입니다. | A 정상 · B 입력 없음 · 상위 분기 이벤트 시각 미수집 | BMC와 시설 알림을 분리해 접수했습니다. 영향 범위와 분기 원인은 확인 중입니다. → 시설 담당에게 같은 시간대의 분기와 인접 장비 이벤트 요청 | CHECK_POWER_INPUTS → CHECK_UPSTREAM_POWER → REQUEST_ADDITIONAL_METRICS (after CHECK_POWER_INPUTS + CHECK_UPSTREAM_POWER) | power-training-v1.1 |

#### bmc · 관리 경로 장애


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | BMC 응답 시간 초과 · in_progress · P2 | 관리 경로 · 관리 접속만 실패하고 서비스는 정상 | BMC_TIMEOUT, host_service=pass | 서비스와 관리 경로의 영향 분리 → 관리망과 대체 콘솔 접속 확인 | 관리 경로 영향으로 범위 제한 / BMC 타임아웃과 서비스 정상 / 관리망과 대체 콘솔 확인 / handover | bmc |
| 1.0/ticket-02 | 원격 콘솔 자료 미수집 · waiting · P3 | 관리 경로 · 콘솔 연결이 끊어지고 정확한 경계가 불명 | console=timeout, peer_management=unknown | 상태 보고와 캡처 요청 기록 → 다른 관리 장비와 대체 콘솔 비교 | 관리 연결 경계 미확정 / 콘솔 타임아웃과 동료 장비 자료 없음 / 대체 접속 및 비교 측정 / insufficient | bmc |
| 1.0/1.1/ticket-03 | 관리 연결 회복 · closed · P3 | 관리 경로 · 관리 경로 점검 후 콘솔 연결이 정상화됨 | BMC=reachable, console=pass, service=pass | 관리 접속과 서비스 모두 확인 완료 → 다음 근무에서 지연 재발 여부 확인 | 관리 연결과 서비스 모두 정상 / BMC·콘솔·서비스 정상 관측 / 재발 여부 감시 / resolved | bmc |
| 1.0/1.1/ticket-04 | 관리망 지연 재발 · open · P2 | 네트워크 경로 · 관리망 지연이 점검 뒤 반복 발생 | PACKET_LOSS=8%, business_net=pass | 서비스 경로 정상, 관리망 손실 시간선 기록 → 다른 관리 장비와 경로 경계 대조 | 관리망 손실 재발 / 관리망 손실 8%, 업무망 정상 / 관리 장비와 경로 경계 비교 / recurrence | network-path |
| 1.0/1.1/ticket-05 | 관리 로그 시각 미확인 · open · P4 | 관리 경로 · 장애 전에 수집된 로그의 타임존이 불명 | event_timezone=unknown, collection_gap=1h | 수집 누락 구간 표시 → BMC 시계와 로그 타임존 확인 | 시간선 신뢰 부족 / 타임존 미상과 수집 공백 / 시계·로그 기준 확인 / insufficient | bmc |

동일 호스트 이력은 ticket-04에 한 건이다. 관리망에서만 응답 지연 · 대체 콘솔과 호스트 서비스는 응답했습니다. 관리망 손실은 재측정에서 기준선으로 돌아왔습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | 업무 정상 중 BMC 접속 시간 초과 · in_progress · P2 | 파일 조회는 정상입니다. 야간 점검에서 BMC 관리 화면 접속이 반복 실패했습니다. / 업무 서비스 시험 30건 성공. BMC 관리 접속 불가. 대체 콘솔 가용성은 이번 교대에서 확인. | 19:45–19:55 KST · 업무 서비스 응답 30건 중 30건 성공 · BMC 관리 접속 3회 중 3회 시간 초과 | 서비스 영향과 관리 접속 실패를 분리해 기록했습니다. 관리망 비교와 대체 콘솔 시험은 다음 교대에 넘겼습니다. → 관리망과 대체 콘솔을 확인하고 관리 접속의 후속 점검을 인계 | 서비스·BMC·관리망·대체 콘솔 → 후속 인계 기록 | bmc-triage-v1.1 |
| 1.1/ticket-02 | 원격 콘솔 끊김과 비교 표본 미수집 · waiting · P3 | 원격 콘솔 세션이 끊겼습니다. 업무 서비스는 계속 응답합니다. / 업무 서비스 응답 정상. 원격 콘솔 장애 범위와 대체 접속 여부는 확인 중. | 19:45–19:55 KST · 게이트웨이 18ms · 비교 장비 응답, BMC 재접속 및 대체 콘솔 표본 미수집 | 업무 서비스와 게이트웨이 응답만 확인했습니다. 비교 장비와 대체 콘솔의 기록을 확보해야 합니다. → 관리망 담당에 비교 표본과 콘솔 기록을 요청하고 21:00 KST에 확인 | 관리망·대체 콘솔 → 자료 요청 | bmc-triage-v1.1 |

전용 관측 원자료 (`tests/corpus_bmc.py`)

```json
{
  "ticket-01": {
    "window": "19:45–19:55 KST (10분)",
    "service_replies": 30,
    "service_attempts": 30,
    "bmc_timeouts": 3,
    "bmc_attempts": 3,
    "gateway_ms": 14,
    "peer_ms": 12,
    "management_limit_ms": 50,
    "alternate_console": true,
    "risk_owner": "서버 관리 담당",
    "recheck_at": "20:30 KST"
  },
  "ticket-02": {
    "window": "19:45–19:55 KST (10분)",
    "service_replies": 30,
    "service_attempts": 30,
    "bmc_timeouts": null,
    "bmc_attempts": null,
    "gateway_ms": 18,
    "peer_ms": null,
    "management_limit_ms": 50,
    "alternate_console": null,
    "owner": "관리망 담당",
    "recheck_at": "21:00 KST"
  }
}
```

#### major · 긴급 장애 지휘


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | 복수 서비스 동시 오류 · in_progress · P1 | 장애 지휘 · 같은 시간대에 여러 서비스 오류율이 증가 | MULTI_SERVICE_ALERT, affected_services=3 | 공통 시간선과 영향 서비스 목록 작성 → 대응 창구를 정하고 서비스별 지표를 확인 | 복수 서비스 영향, 공통 원인 미확정 / 같은 시간대의 서비스 3개 영향 / 공통 시간선·조율 창구 운영 / handover | incident-command |
| 1.0/ticket-02 | 서비스 영향 범위 확인 대기 · waiting · P1 | 장애 지휘 · 증상은 지속되나 한 서비스의 영향이 미확인 | errors=high, service_C_metrics=missing | 나머지 두 서비스의 영향과 발생 시각 기록 → 누락 지표를 담당 조직에 요청해 확인 | 전체 영향 범위 미확정 / 한 서비스 지표 없음 / 누락 지표를 확인하고 담당 창구에 공유 / insufficient | incident-command |
| 1.0/1.1/ticket-03 | 일부 서비스 복구 검증 · resolved · P2 | 복구 감시 · 영향 서비스 한 곳에서 응답이 회복됨 | p95=normal, error_rate=baseline, window=30m | 한 서비스의 기준선 회복과 재발 없음 확인 완료 → 다른 서비스의 종료 판단과 분리해 관찰 | 한 서비스만 복구 입증 / 30분간 기준선 회복 / 전체 장애 종료와 분리 / resolved | incident-recovery |
| 1.0/1.1/ticket-04 | 긴급 복구 후 오류 재발 · open · P1 | 복구 감시 · 일시 회복 뒤 같은 오류가 다시 나타남 | error_rate=12%, recovery_interval=9m | 회복 구간과 재발 시각을 공통 시간선에 추가 → 복구 조치 전후 지표를 비교하고 지휘 채널에 갱신 | 긴급 복구 뒤 재발 / 회복 9분 뒤 오류율 12% / 전후 지표 및 재발 시각 보고 / recurrence | incident-recovery |
| 1.0/1.1/ticket-05 | 공통 시간선 누락 · open · P3 | 장애 지휘 · 일부 변경의 실행 시각이 정리되지 않음 | timeline_entries=3, change_timestamp=missing | 현재까지 확인된 사실과 가설 분리 기록 → 변경 담당 조직에 실행 시각과 결과 요청 | 변경 인과 판단 보류 / 변경 실행 시각 누락 / 담당 조직에 원본 실행 시각 요청 / insufficient | incident-command |

동일 호스트 이력은 ticket-04에 한 건이다. 첫 긴급 복구 뒤 오류율 감소 · 서비스별 오류율의 일시 감소를 확인했습니다. 관찰 시간이 짧아 전체 복구 선언은 보류했습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | P1 복수 서비스 오류와 공통 시간선 · in_progress · P1 | 인증과 파일 서비스에서 같은 구간에 오류율이 증가했습니다. / 인증과 파일 서비스에 일부 요청 실패가 있습니다. | 인증 오류율 12% · 파일 오류율 8% · 조회 서비스 0.5% | 서비스별 담당을 연결하고 첫 알림 시각을 확보했습니다. 영향 범위와 변화 이력을 대조해야 합니다. → 서비스 영향을 나눠 확인하고 지휘 담당에게 공통 시간선과 다음 갱신 시각 제공 | CHECK_SERVICE_IMPACT → CHECK_RECURRENCE → RECORD_SHARED_TIMELINE (after CHECK_SERVICE_IMPACT + CHECK_RECURRENCE) | major-training-v1.1 |
| 1.1/ticket-02 | P1 서비스 영향 집계 중 일부 표본 미수집 · waiting · P1 | 인증 오류는 계속되며 조회 서비스의 현재 오류율은 수집되지 않았습니다. / 인증 서비스에는 영향이 있으며 조회 서비스의 영향은 미확인입니다. | 인증 오류율 6% · 파일 오류율 0.7% · 조회 오류율 미수집 | 인증과 파일 서비스 지표를 확보했습니다. 조회 서비스는 영향 판정을 보류했습니다. → 조회 서비스의 동일 구간 표본을 요청하고 전체 복구 발표는 보류 | CHECK_SERVICE_IMPACT → REQUEST_ADDITIONAL_METRICS (after CHECK_SERVICE_IMPACT) | major-training-v1.1 |

#### recovery · 반복 장애와 복구 인계


| 버전/티켓 | 제목·상태·우선순위 | 장애 유형·증상 | 최초 관측 로그 | 이전 관측 작업 → 다음 조치 | QA 원인·근거·판단·처리 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0/ticket-01 | 복구 후 간헐 오류 · in_progress · P2 | 복구 감시 · 서비스가 정상과 오류 상태를 반복함 | INTERMITTENT_ERROR, recovery=8m, recurrence=3 | 최근 조치 전후 오류율 기록 → 관찰 창과 서비스 정상 판정 기준 설정 | 간헐 오류로 복구 판단 보류 / 재발 3회와 회복 8분 / 관찰 창과 기준 정의 / handover | incident-recovery |
| 1.0/ticket-02 | 잔여 스토리지 지연 확인 대기 · waiting · P2 | 스토리지 지연 · 대부분 회복했으나 한 경로에서 지연 지속 | STORAGE_LATENCY, p95=1600ms, queue_sample=missing | 회복 구간과 지연 구간 구분 → 지연 경로의 대기열 및 배치 상태 확인 | 잔여 지연의 원인 미확정 / p95 1600ms와 대기열 자료 누락 / 지연 구간의 지표 수집 / insufficient | storage-latency |
| 1.0/1.1/ticket-03 | 관찰 창 종료 및 안정 확인 · resolved · P3 | 복구 감시 · 기준치를 만족해 재발 감시 종료 | error_rate=baseline, redundancy=ok, window=60m | 상태와 이중화 정상, 관찰 중 재발 없음 확인 완료 → 후속 근무에 종료 근거 보존 | 관찰 창 내 안정 검증 / 60분 기준선과 이중화 정상 / 종료 근거를 다음 근무에 남김 / resolved | incident-recovery |
| 1.0/1.1/ticket-04 | 경로 전환 구간 오류 반복 · open · P2 | 네트워크 경로 · 경로 전환 시점에만 오류율이 증가 | PACKET_LOSS=3%, switchover_overlap=true | 전환과 오류의 시간 상관성을 기록 → 반대쪽 지표와 경로 안정 상태를 비교 | 전환과 오류의 상관성 / 전환 시점 손실 3% / 반대 지점과 전환 직후 상태 확인 / recurrence | network-path |
| 1.0/1.1/ticket-05 | 복구 판정 자료 부족 · open · P4 | 복구 감시 · 정상 샘플 한 건만 수집됨 | sample_count=1, observation_window=unknown | 샘플이 수집된 시각 기록 → 관찰 창을 정해 오류율과 응답 시간을 재수집 | 복구 판정 자료 부족 / 정상 표본 한 건 / 정의한 관찰 창 동안 재측정 / insufficient | incident-recovery |

동일 호스트 이력은 ticket-04에 한 건이다. 이전 경로 전환 중 짧은 손실 · 전환 직후 양단에서 손실을 관측했습니다. 전환을 마치자 손실이 사라졌고 다음 교대에서 재측정하기로 했습니다.

| 버전/티켓 | 제목·상태·우선순위 | 증상·영향 | 최초 로그 | 초기 관측 작업 → 다음 조치 | 가상 조치·조건 | SOP |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1/ticket-01 | 잠정 복구 뒤 30분 관찰과 오류 재발 · in_progress · P2 | 오류율이 한때 기준 이내로 내려갔지만 이후 다시 증가했습니다. / 일부 요청이 간헐적으로 실패하며 서비스 전체 중단은 관측되지 않았습니다. | 복구 직후 오류율 0.8% · 이후 간헐 재발 보고 | 일시 회복을 기록하고 장기 안정 판정을 다음 교대에 넘겼습니다. → 30분 관찰 창의 오류율과 재발 횟수를 확인하고 감시 조건 인계 | START_RECOVERY_OBSERVATION → COMPARE_RECOVERY_METRICS (after START_RECOVERY_OBSERVATION) → CHECK_RECURRENCE (after START_RECOVERY_OBSERVATION) → RECORD_REMAINING_RISK (after COMPARE_RECOVERY_METRICS + CHECK_RECURRENCE) | recovery-training-v1.1 |
| 1.1/ticket-02 | 복구 후 특정 경로 지연과 대기열 자료 누락 · waiting · P2 | 대부분의 요청은 회복했지만 한 스토리지 경로의 응답이 느립니다. / 대부분 응답하지만 한 경로의 파일 저장에 지연이 남아 있습니다. | 잔여 경로 p95 1,600ms · 동일 구간 대기열 미수집 | 남은 지연을 확인했으며 부하나 경로 중 어느 쪽에서 발생하는지는 확인 중입니다. → 같은 경로의 대기열과 경로별 시각 자료를 요청하고 전체 종료를 보류 | MEASURE_STORAGE_LATENCY → REQUEST_ADDITIONAL_METRICS (after MEASURE_STORAGE_LATENCY) | recovery-training-v1.1 |

### Guided v1.1의 조치별 실제 관측값

단계는 카탈로그에 정의된 순서다. 실제 강제 순서는 위 티켓 표의 after 조건을 따른다. ‘미수집’은 JSON null이다.

| 시나리오/티켓 | 조치 코드 | 관측과 기준 | 고정 결과 또는 건강 변경 |
| --- | --- | --- | --- |
| boot/01 | `CHECK_POST_LOG` | 마지막 POST 코드 0x15 · 초기화 대기 180초 (최대 120) · 실습 판정 기준 이하 120초 | POST_STALL |
| boot/01 | `CHECK_BOOT_ORDER` | 첫 번째 부팅 항목 OS 볼륨 (기대 OS 볼륨) · 마지막 정상 설정 OS 볼륨 | 관측 판정 |
| boot/01 | `RECORD_REMAINING_RISK` | 후속 담당 서버 관리 담당 · 재확인 항목 콘솔 코드, 180초 정지와 초기화 단계 · 다음 확인 현재 교대 시작 후 1시간 | FOLLOWUP_RECORDED |
| boot/02 | `CHECK_POST_LOG` | POST 단계 완료 (기대 완료) | 관측 판정 |
| boot/02 | `CHECK_BOOT_VOLUME` | 부팅 볼륨 목록 미수집 | 관측 판정 |
| boot/02 | `REQUEST_ADDITIONAL_METRICS` | 요청 대상 스토리지 담당 · 요청 자료 배열 상태, 부팅 볼륨 목록과 호스트 매핑 · 다음 확인 현재 교대 시작 후 1시간 | REQUEST_RECORDED |
| memory/01 | `COMPARE_ECC_COUNTERS` | ECC 증가 [DIMM A1] 24건 (최대 0) | MEM_ECC_ERROR |
| memory/01 | `CHECK_MEMORY` | 대상 슬롯 A1 (기대 A1) · 가상 교체 승인 확인 (기대 확인) · 서비스 이중화 정상 (기대 정상) | 관측 판정 |
| memory/01 | `REPLACE_MEMORY` | 교체 슬롯 A1 | CHANGE_RECORDED · verification_pending |
| memory/01 | `RERUN_DIAGNOSTICS` | ECC 증가 [DIMM A1] 24 → 0건 (최대 0) · 서비스 시험 정상 (기대 정상) | MEM_ECC_ERROR · healthy |
| memory/02 | `CHECK_PROCESS_MEMORY` | 최대 사용률 94% (최대 85) · 실습 사용률 기준 이하 85% · OOM 2건 (최대 0) | MEMORY_PRESSURE |
| memory/02 | `COMPARE_ECC_COUNTERS` | ECC 증가 0건 (최대 0) | 관측 판정 |
| memory/02 | `REQUEST_ADDITIONAL_METRICS` | 요청 대상 배치 서비스 담당 · 요청 자료 재시작 시각의 배치 목록, 프로세스 사용량과 메모리 한도 · 다음 확인 현재 교대 시작 후 1시간 | REQUEST_RECORDED |
| storage/01 | `MEASURE_STORAGE_LATENCY` | 파일 쓰기 p95 1850ms (최대 250) · 대기열 38건 (최대 8) | STORAGE_LATENCY |
| storage/01 | `CHECK_REDUNDANT_PATH` | 우회 경로 연결 (기대 연결) · 파일 시험 요청 성공 (기대 성공) | 관측 판정 |
| storage/01 | `SWITCH_REDUNDANT_PATH` | 사용 경로 기존 경로 → 우회 경로 | CHANGE_RECORDED · verification_pending |
| storage/01 | `RERUN_DIAGNOSTICS` | 파일 쓰기 p95 1850 → 140ms (최대 250) · 대기열 38 → 4건 (최대 8) | STORAGE_LATENCY · degraded |
| storage/02 | `CHECK_STORAGE` | 활성 경로 1개 (기대 2) | PATH_DOWN |
| storage/02 | `CHECK_REDUNDANT_PATH` | 우회 I/O 시험 미수집 | 관측 판정 |
| storage/02 | `REQUEST_ADDITIONAL_METRICS` | 요청 대상 스토리지 담당 · 요청 자료 우회 경로 I/O 성공 여부와 양쪽 경로 오류 이력 · 다음 확인 현재 교대 시작 후 1시간 | REQUEST_RECORDED |
| power/01 | `CHECK_POWER_INPUTS` | A 입력 정상 (기대 정상) · B 입력 없음 (기대 정상) | PSU_REDUNDANCY_LOST |
| power/01 | `CHECK_HOST_SERVICE` | 업무 요청 성공 20건 (기대 20) · 업무 요청 20건 | 관측 판정 |
| power/01 | `RECORD_REMAINING_RISK` | 후속 담당 시설 담당 · 재확인 항목 B 입력과 상위 분기, 남은 A 입력 상태 · 다음 확인 현재 교대 시작 후 1시간 | FOLLOWUP_RECORDED |
| power/02 | `CHECK_POWER_INPUTS` | A 입력 정상 (기대 정상) · B 입력 없음 (기대 정상) | PSU_REDUNDANCY_LOST |
| power/02 | `CHECK_UPSTREAM_POWER` | 상위 분기 이벤트 시각 미수집 · 인접 장비 경보 미수집 | 관측 판정 |
| power/02 | `REQUEST_ADDITIONAL_METRICS` | 요청 대상 시설 담당 · 요청 자료 같은 구간의 분기 이벤트 시각과 인접 랙 경보 · 다음 확인 현재 교대 시작 후 1시간 | REQUEST_RECORDED |
| major/01 | `CHECK_SERVICE_IMPACT` | 인증 오류율 12% (최대 1) · 파일 오류율 8% (최대 1) · 조회 오류율 0.5% (최대 1) | MULTI_SERVICE_ALERT |
| major/01 | `CHECK_RECURRENCE` | 첫 인증 오류 교대 시작 14분 전 · 첫 파일 오류 교대 시작 12분 전 · 최근 배포 교대 시작 25분 전 | 관측 판정 |
| major/01 | `RECORD_SHARED_TIMELINE` | 지휘 담당 장애 지휘 담당 · 다음 갱신 현재 교대 시작 후 1시간 | FOLLOWUP_RECORDED |
| major/02 | `CHECK_SERVICE_IMPACT` | 인증 오류율 6% (최대 1) · 파일 오류율 0.7% (최대 1) · 조회 오류율 미수집% | 관측 판정 |
| major/02 | `REQUEST_ADDITIONAL_METRICS` | 요청 대상 조회 서비스 담당 · 요청 자료 같은 10분 구간의 요청 건수와 오류 건수 · 다음 확인 현재 교대 시작 후 1시간 | REQUEST_RECORDED |
| recovery/01 | `START_RECOVERY_OBSERVATION` | 관찰 창 30분 | OBSERVATION_STARTED |
| recovery/01 | `COMPARE_RECOVERY_METRICS` | 최대 오류율 0.8 → 3.2% (최대 1) · 실습 오류율 기준 이하 1% | INTERMITTENT_ERROR |
| recovery/01 | `CHECK_RECURRENCE` | 재발 횟수 2건 (최대 0) | 관측 판정 |
| recovery/01 | `RECORD_REMAINING_RISK` | 후속 담당 서비스 운영 담당 · 재확인 항목 오류율, 재발 시각과 다음 30분 관찰 · 다음 확인 현재 교대 시작 후 1시간 | FOLLOWUP_RECORDED |
| recovery/02 | `MEASURE_STORAGE_LATENCY` | 잔여 경로 p95 1600ms (최대 250) · 대기열 미수집건 (최대 8) | STORAGE_LATENCY |
| recovery/02 | `REQUEST_ADDITIONAL_METRICS` | 요청 대상 스토리지 담당 · 요청 자료 같은 10분 구간의 대기열과 경로별 p95 · 다음 확인 현재 교대 시작 후 1시간 | REQUEST_RECORDED |

### 운영 지식 데모 시드

`app/knowledge/demo.py`의 `seed`는 일곱 사례를 P2 합성 운영 티켓으로 만들고 해결 기록까지 남긴다. 동일 키 SOP를 함께 등록할 수 있다. `seed_demo_incidents`는 별개 12건을 적재한다. 아래 자료는 운영 티켓/검색 검증용이며 실행·호스트 상태·가상 조치·훈련 평가가 연결되지 않는다.

| 키 | 제목 | 최종 상태 | 최초 관측 | 다음 확인 | 시드 결과 |
| --- | --- | --- | --- | --- | --- |
| boot | [가상 티켓] 서버 부팅 실패와 메인보드 오류 | P2/resolved | 모의 서버에서 POST 단계 부팅 실패와 시스템 보드 진단 오류 B101이 표시됐다. | 메인보드 오류 코드와 POST 진단 결과를 시각 순으로 기록한다. 같은 증상을 재현한 가상 이력과 비교한다. | 가상 시스템 보드 교체 후 POST 진단과 두 번의 부팅 시험이 정상으로 기록됐다. |
| memory | [가상 티켓] 메모리 DIMM ECC 오류 | P2/resolved | 모의 작업 중 DIMM 슬롯 B2에서 ECC 교정 오류가 연달아 증가했다. | ECC 카운터, DIMM 슬롯, 메모리 진단 결과를 비교하고 같은 슬롯에 집중되는지 확인한다. | 가상 DIMM 교체 후 ECC 오류 카운터가 더 증가하지 않았고 메모리 진단을 통과했다. |
| disk | [가상 티켓] 디스크 SMART 장애와 RAID 성능 저하 | P2/resolved | 가상 스토리지에서 SMART 경고가 발생하고 RAID 배열이 저하 상태로 전환됐다. | SMART 상태, RAID 구성원, 오류 발생 디스크 번호와 백업 상태를 확인한다. | 가상 디스크 교체와 RAID 재구축 완료 뒤 배열 상태와 읽기 검증이 정상으로 돌아왔다. |
| network | [가상 티켓] 네트워크 링크 불량과 패킷 손실 | P2/resolved | 가상 서비스 포트에서 링크가 반복해서 끊기고 패킷 손실 카운터가 증가했다. | 스위치 포트 링크 상태, CRC 오류와 패킷 손실을 기록한 뒤 모의 케이블 교체 기록과 비교한다. | 가상 연결 경로 교체 뒤 네트워크 링크 유지와 패킷 손실 감소를 확인했다. |
| bmc | [가상 티켓] BMC 관리 인터페이스 접근 실패 | P2/resolved | 가상 관리 화면의 BMC 응답 지연이 반복되고 모의 관리 포트의 상태가 비활성으로 표시됐다. | BMC 관리 포트와 가상 관리망 구성값을 대조하고 승인된 점검 기록에서 연결 상태를 비교한다. | 모의 관리망 구성 교정 후 BMC 관리 화면 상태를 정상으로 확인했다. |
| cpu | [가상 티켓] CPU 사용률 급증과 프로세스 과부하 | P2/resolved | 가상 관측 데이터에서 CPU 사용률이 높아지고 배치 프로세스 처리 시간이 증가했다. | CPU 사용률과 상위 프로세스, 대기열 및 배치 시작 시각을 함께 비교한다. | 모의 배치의 동시 실행량을 조정한 뒤 CPU 사용률과 대기열이 안정화됐다. |
| power | [가상 티켓] 전원 공급 장치 PSU 이중화 경고 | P2/resolved | 가상 장비에서 전원 공급 장치 PSU B가 비활성 상태로 표시되고 이중화 경고가 발생했다. | PSU 상태, 전원 입력 이력, 이중화 경고 시각과 영향 범위를 확인한다. | 가상 전원 공급 장치 복구 뒤 양쪽 PSU 정상 상태와 이중화 재개를 기록했다. |
| net-01 | 네트워크 링크 재연결과 CRC 오류 | P2/resolved | 가상 스위치 포트의 CRC 카운터가 증가하고 5분 간격으로 링크가 끊겼다. | 교체 후 포트 카운터와 링크 유지 시간을 확인한다. | 모의 케이블 교체 후 링크가 유지됐고 CRC 카운터 증가가 멈췄다. |
| net-02 | 네트워크 링크 불안정과 패킷 손실 | P1/in_progress | 가상 API 요청 일부가 시간 초과됐고 스위치에서 링크 다운과 CRC 오류가 함께 관측됐다. | 스위치 포트와 연결 경로별 CRC 카운터를 대조한다. | 미기록 |
| net-03 | 업링크 패킷 손실과 큐 드롭 | P3/open | 부하가 높은 시간에 패킷 손실이 발생했다. 링크 다운이나 CRC 오류는 관측되지 않았다. | 피크 시간의 송신 큐 점유율과 드롭 카운터를 수집한다. | 미기록 |
| disk-01 | 디스크 SMART 경고와 RAID 배열 성능 저하 | P2/closed | 모의 백업 작업 중 SMART 경고가 반복되고 RAID 배열이 저하 상태로 전환됐다. | 배열 상태와 백업 읽기 검증 결과를 확인한다. | 가상 디스크 교체와 RAID 재구축을 끝냈고 백업 읽기 검증을 통과했다. |
| disk-02 | RAID 저하와 SMART 불량 섹터 증가 | P2/waiting | 가상 디스크 3번에서 불량 섹터가 늘고 배열 읽기 지연이 증가했다. | 모의 교체 디스크 준비 상태와 검증된 백업 시점을 확인한다. | 미기록 |
| disk-03 | RAID 읽기 지연과 백업 처리량 저하 | P3/in_progress | 가상 백업 구간에 읽기 지연이 늘었으며 SMART 경고와 배열 구성원 이탈은 관측되지 않았다. | 백업 동시 실행 수와 디스크 큐 길이를 비교한다. | 미기록 |
| mem-01 | DIMM 슬롯 B2 ECC 교정 오류 누적 | P2/resolved | 가상 시스템에서 ECC 교정 오류가 같은 DIMM 슬롯에 집중됐다. | 부하 시험 후 슬롯별 카운터를 기록한다. | 모의 DIMM 교체 뒤 메모리 진단을 통과했고 ECC 카운터 증가가 멈췄다. |
| mem-02 | DIMM 슬롯 A1 ECC 오류와 재부팅 | P1/in_progress | 메모리 부하가 높은 동안 가상 호스트가 재부팅됐다. A1 슬롯에 ECC 오류가 기록됐다. | 재부팅 직전 로그와 슬롯별 메모리 진단 결과를 대조한다. | 미기록 |
| mem-03 | 간헐적인 ECC 교정 오류 알림 | P4/waiting | 가상 장비에서 ECC 교정 오류가 한 번 발생했으며 서비스 응답 시간은 정상이다. | 다음 모의 점검 창에 슬롯별 카운터를 다시 측정한다. | 미기록 |
| cpu-01 | CPU 사용률 급증과 배치 대기열 적체 | P3/resolved | 가상 배치를 동시에 실행하자 CPU 사용률과 처리 대기열이 함께 증가했다. | 동시 실행량 변경 후 대기열 해소 시간을 측정한다. | 모의 배치 동시 실행량을 줄인 뒤 CPU 사용률과 대기열이 정상 범위로 돌아왔다. |
| cpu-02 | CPU 포화와 배치 처리 지연 | P2/open | 가상 배치 시작 직후 CPU 사용률이 95%를 넘었고 대기열이 계속 늘었다. | 프로세스별 CPU 사용량과 배치 동시 실행 수를 비교한다. | 미기록 |
| cpu-03 | 배치 처리 지연과 CPU 대기 시간 증가 | P3/open | 처리 시간이 늘었지만 CPU 실행 시간보다 디스크 I/O 대기 시간이 크게 증가했다. | 디스크 지연과 배치 읽기 요청량이 함께 증가하는지 확인한다. | 미기록 |

## 4. POST 관련 티켓 및 SOP 상세 분석

### 현행 POST와 메모리 경계

- v1.0 boot/ticket-01은 `POST=0x15, console_elapsed=180s`를 최초 설명에 제공한다. 이는 초기화 정지 관찰이며 DIMM·메인보드 원인 확정 자료가 아니다. 02는 POST 완료 이후 볼륨 누락, 03은 POST·서비스 정상, 04는 UEFI 복구 항목 재선택, 05는 콘솔·BMC 시각 자료 부족이다.
- v1.1 boot/ticket-01은 `CASES["boot"][0]`에서 `CHECK_POST_LOG`의 `reading("초기화 대기", 180, maximum=120)`과 `error_code="POST_STALL"`로 이상을 반환한다. `CHECK_BOOT_ORDER`는 OS 볼륨 기대값과 비교해 정상이다. 두 완료 플래그를 충족해야 `RECORD_REMAINING_RISK`와 작성 메모를 남길 수 있다. 02는 POST 완료 정상, 볼륨 목록 `None` → `MISSING_DATA/INCONCLUSIVE` → `REQUEST_ADDITIONAL_METRICS`다.
- `build_scenarios`가 최초 티켓에 `diagnostic` 문자열, 이전 관측에 로그와 조치 문구, 호스트에 내부 오류 코드를 넣는다. 조치 자료는 별도 `config.guided_cases[host_id].steps`로 저장된다. 그러므로 조치 실행 전에는 해당 조치 결과가 없지만 정지 코드, 시간, 볼륨 누락 등 핵심 관측이 처음부터 노출된다. 02의 초기 `BOOT_DEVICE_MISSING`은 seed 기본 자산 매핑이 남긴 값이고 볼륨 읽기 결과 자체는 미확인이다.
- 메모리 v1.1의 A1 실습은 ECC 중심이다. `COMPARE_ECC_COUNTERS` 이상과 `CHECK_MEMORY` 정상 확인이 모두 있어야 교체한다. `RERUN_DIAGNOSTICS`가 같은 슬롯의 30분 ECC 0건과 서비스 시험 정상을 반환하고 건강 상태를 복구한다. 유지보수 직후 POST 실패, 별도 SEL, 재장착·실패, POST와 인벤토리·OS 분리 검증은 정의돼 있지 않다. 승인 과거 B2 교체 이력은 별개의 memory/ticket-04 호스트다.
- 운영 RAG 데모의 B101은 모의 보드 진단 사례다. 코퍼스의 `0x15` 및 메모리 ECC 사례와 독립이며 목표 시나리오의 코드 의미를 정의하는 자료로 쓰기 어렵다.

### SOP 목록과 실제 원문

| 키 | 제목 | 공급·유형 |
| --- | --- | --- |
| post | 서버 부팅 실패와 POST 점검 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| boot-device | 부팅 장치 미인식과 부팅 순서 점검 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| ecc | 메모리 ECC 경보와 장애 모듈 확인 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| memory-capacity | 메모리 압박과 하드웨어 경보 구분 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| storage-latency | 스토리지 대기열과 응답 지연 진단 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| storage-path | 이중 스토리지 경로 장애와 배열 보호 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| link-flap | 네트워크 링크 플랩과 오류 카운터 진단 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| network-path | 네트워크 손실과 경로 경계 확인 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| power | 이중 전원 공급 경보 대응 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| bmc | BMC 관리 경로 장애 진단 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| incident-command | 긴급 장애 지휘와 공통 시간선 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| incident-recovery | 긴급 복구 확인과 재발 감시 인계 | 코퍼스 v1.0 적용·진단·조치·검증/인계 |
| boot-training-v1.1 | POST 정지와 부팅 볼륨 점검 v1.1 | 코퍼스 v1.1 관측 기준·보류·검증/인계 |
| memory-training-v1.1 | ECC 교체 전후 비교와 프로세스 메모리 압박 대응 v1.1 | 코퍼스 v1.1 관측 기준·보류·검증/인계 |
| storage-training-v1.1 | 스토리지 응답 지연과 우회 경로 전환 v1.1 | 코퍼스 v1.1 관측 기준·보류·검증/인계 |
| power-training-v1.1 | A/B 전원 이중화 경보와 시설 인계 v1.1 | 코퍼스 v1.1 관측 기준·보류·검증/인계 |
| major-training-v1.1 | P1 서비스 영향과 공통 시간선 운영 v1.1 | 코퍼스 v1.1 관측 기준·보류·검증/인계 |
| recovery-training-v1.1 | 잠정 복구 관찰과 잔여 위험 인계 v1.1 | 코퍼스 v1.1 관측 기준·보류·검증/인계 |
| network-triage-v1.1 | 네트워크 링크 플랩과 패킷 손실 대응 v1.1 | 코퍼스 v1.1 네트워크 |
| bmc-triage-v1.1 | BMC 접속 장애와 서비스 영향 구분 v1.1 | 코퍼스 v1.1 BMC |
| dco-basic-1.1-memory-check | 합성 데이터센터 메모리 진단 · dco-basic 1.1 | 별도 교육 승인 시드 |
| demo-boot | [가상 SOP] 서버 부팅 실패와 메인보드 오류 | 운영 RAG 데모 시드 |
| demo-memory | [가상 SOP] 메모리 DIMM ECC 오류 | 운영 RAG 데모 시드 |
| demo-disk | [가상 SOP] 디스크 SMART 장애와 RAID 성능 저하 | 운영 RAG 데모 시드 |
| demo-network | [가상 SOP] 네트워크 링크 불량과 패킷 손실 | 운영 RAG 데모 시드 |
| demo-bmc | [가상 SOP] BMC 관리 인터페이스 접근 실패 | 운영 RAG 데모 시드 |
| demo-cpu | [가상 SOP] CPU 사용률 급증과 프로세스 과부하 | 운영 RAG 데모 시드 |
| demo-power | [가상 SOP] 전원 공급 장치 PSU 이중화 경고 | 운영 RAG 데모 시드 |

#### post

```markdown
# 서버 부팅 실패와 POST 점검

가상 데이터센터 교육용 SOP. 모든 식별자와 수치는 합성입니다.

## 적용 조건
전원은 들어오지만 POST가 멈추거나 콘솔에 부팅 화면이 나오지 않을 때 적용한다.

## 관측과 진단
콘솔의 마지막 POST 코드와 BMC 이벤트 시각을 기록한다. 전원 상태와 최근 변경 이력을 대조한다.

## 조치 순서
데이터가 남아 있으면 강제 전원 차단 전에 영향과 승인 여부를 확인한다. 읽기 전용 콘솔로 마지막 단계와 메모리 초기화 여부를 확인한다.

## 검증과 인계
POST 완료와 OS 부팅을 각각 확인한다. 같은 단계에서 다시 멈추면 코드와 변경 이력을 첨부해 인계한다.
```

#### boot-device

```markdown
# 부팅 장치 미인식과 부팅 순서 점검

가상 데이터센터 교육용 SOP. 모든 식별자와 수치는 합성입니다.

## 적용 조건
BOOT_DEVICE_MISSING 또는 정상 POST 뒤 부팅 장치가 검색되지 않을 때 적용한다.

## 관측과 진단
콘솔 부팅 메시지, UEFI 부팅 순서, 스토리지 컨트롤러의 논리 볼륨 상태를 비교한다.

## 조치 순서
마지막 정상 설정과 대조한다. 볼륨이 확인되지 않으면 초기화나 새 배열 생성 전에 스토리지 담당 조직에 인계한다.

## 검증과 인계
예상 논리 볼륨과 부팅 항목을 확인하고, 승인된 복구 후 OS와 서비스 점검을 각각 통과해야 종료한다.
```

#### ecc

```markdown
# 메모리 ECC 경보와 장애 모듈 확인

가상 데이터센터 교육용 SOP. 모든 식별자와 수치는 합성입니다.

## 적용 조건
MEM_ECC_ERROR, 정정 불가 ECC 또는 특정 슬롯의 정정 오류 증가에 적용한다.

## 관측과 진단
BMC 진단으로 오류 종류와 슬롯을 확인하고, 재발 시각과 누적 증가량을 기록한다.

## 조치 순서
영향과 이중화 여유를 확인한다. 실습에서는 메모리 점검 후 가상 교체를 수행하고, 실제 절차에서는 승인된 점검 창을 확보한다.

## 검증과 인계
교체 뒤 재진단과 오류 카운터 관찰을 수행한다. 동일 슬롯에서 재발하면 모듈 외 경로도 조사한다.
```

#### memory-capacity

```markdown
# 메모리 압박과 하드웨어 경보 구분

가상 데이터센터 교육용 SOP. 모든 식별자와 수치는 합성입니다.

## 적용 조건
메모리 사용량 급증, OOM 또는 애플리케이션 재시작이 관측될 때 적용한다.

## 관측과 진단
호스트와 프로세스의 사용량 추이, OOM 이벤트, BMC ECC 이벤트 유무를 비교한다.

## 조치 순서
메모리 압박이 확인되면 적용 범위와 승인 조건을 확인해 부하를 줄인다. 하드웨어 증거가 부족하면 부품 교체를 보류한다.

## 검증과 인계
사용량과 재시작률이 기준선으로 돌아왔는지 관찰한다. 시간대가 빠진 로그는 추가 요청한다.
```

#### boot-training-v1.1

```markdown
# POST 정지와 부팅 볼륨 점검 v1.1

가상 데이터센터 교육용 SOP입니다. 수치와 판정 기준은 이 실습에 적용합니다.

## 적용 범위

호스트가 초기화 화면에서 멈추거나 POST 완료 뒤에도 운영체제가 시작되지 않을 때 적용합니다. 콘솔 대상과 서비스 영향을 먼저 기록합니다.

## 점검과 판단 기준

1. ‘POST 로그 확인’에서 마지막 코드와 대기 시간을 기록합니다. 120초를 넘겨 같은 코드에 머무르면 POST 정지로 분류합니다. 코드 0x15만으로 부품을 특정할 수 없습니다.
2. ‘부팅 순서 확인’에서 첫 항목과 마지막 정상 설정을 대조합니다. 두 값이 같으면 설정 차이를 원인으로 볼 근거가 부족합니다. POST 정지가 계속되면 ‘POST 후속 점검 기록’에 서버 관리 담당과 재확인 조건을 입력합니다.

## 부팅 볼륨 자료가 없을 때 요청과 보류

POST가 완료됐으면 ‘논리 볼륨 확인’에서 OS 볼륨이 조회되는지 확인합니다. 볼륨 자료가 없을 때는 초기화와 설정 변경을 보류합니다. ‘부팅 볼륨 정보 요청’으로 배열 상태, 볼륨 목록과 호스트 매핑을 요청합니다.

## 복구 확인과 발신 인계

조치 후 POST 완료, OS 기동, 업무 서비스 응답을 각각 확인합니다. 미해결이면 콘솔 코드·시간, 확인한 부팅 항목 또는 누락된 볼륨 자료, 담당자와 다음 확인 시각을 인계합니다.
```

#### memory-training-v1.1

```markdown
# ECC 교체 전후 비교와 프로세스 메모리 압박 대응 v1.1

가상 데이터센터 교육용 SOP입니다. 수치와 판정 기준은 이 실습에 적용합니다.

## 적용 범위

같은 메모리 슬롯에서 ECC 경보가 반복되거나, 작업 프로세스가 메모리 부족으로 재시작할 때 적용합니다. 슬롯 오류와 프로세스 지표를 각각 기록합니다.

## 점검과 판단 기준

1. ‘ECC 카운터 비교’에서 같은 슬롯과 30분 구간의 증가량을 기록합니다. 이 실습의 정상 기준은 증가 0건입니다.
2. A1 증가가 확인되면 ‘메모리 교체 조건 확인’에서 대상 슬롯, 가상 교체 승인과 서비스 이중화를 확인합니다. 세 조건을 확인한 뒤 ‘가상 메모리 교체’를 실행합니다.
3. ‘프로세스 메모리 확인’에서 최대 사용률 85% 초과 또는 OOM 1건 이상이면 프로세스 압박을 조사합니다. 같은 구간의 ECC 증가량도 확인합니다.

## 배치 메모리 자료가 없을 때 요청과 보류

ECC 증가가 0건이고 프로세스 압박이 관측되면 부품 교체를 보류합니다. 배치 메모리 자료가 없을 때 ‘배치 메모리 자료 요청’으로 재시작 시각의 배치 목록, 사용량, 메모리 한도를 요청합니다.

## 복구 확인과 발신 인계

‘교체 후 ECC 재진단’에서 동일 슬롯의 30분 ECC 증가 0건과 서비스 시험 정상을 각각 확인합니다. 재발 또는 미수집 자료가 남으면 슬롯·관찰 구간 또는 OOM 시각, 담당자와 다음 확인 시각을 인계합니다.
```

#### dco-basic-1.1-memory-check

```markdown
# 가상 메모리 ECC 경보

## 증상과 점검
실습 서버에서 MEM_ECC_ERROR 표시와 가상 BMC 진단 결과를 확인한다. 메모리
점검에서 오류가 확인되면 실습 카탈로그의 가상 메모리 교체를 고려한다.

## 결과 검증
가상 교체 후 재진단으로 상태와 오류 코드를 다시 확인한다. 미해결이면
관찰한 결과와 다음 조치를 티켓 작업 또는 인계 초안에 기록한다.
```

#### demo-boot

```markdown
# [가상 SOP] 서버 부팅 실패와 메인보드 오류

가상 데이터. 운영 훈련 자료입니다.

## 증상
모의 서버에서 POST 단계 부팅 실패와 시스템 보드 진단 오류 B101이 표시됐다.

## 진단
메인보드 오류 코드와 POST 진단 결과를 시각 순으로 기록한다. 같은 증상을 재현한 가상 이력과 비교한다.

## 완료 확인
가상 시스템 보드 교체 후 POST 진단과 두 번의 부팅 시험이 정상으로 기록됐다.
```

#### demo-memory

```markdown
# [가상 SOP] 메모리 DIMM ECC 오류

가상 데이터. 운영 훈련 자료입니다.

## 증상
모의 작업 중 DIMM 슬롯 B2에서 ECC 교정 오류가 연달아 증가했다.

## 진단
ECC 카운터, DIMM 슬롯, 메모리 진단 결과를 비교하고 같은 슬롯에 집중되는지 확인한다.

## 완료 확인
가상 DIMM 교체 후 ECC 오류 카운터가 더 증가하지 않았고 메모리 진단을 통과했다.
```

### SOP 저장·색인·학습 연결

- 코퍼스는 12개 v1.0 SOP와 네트워크·BMC·guided 6종의 v1.1 SOP 총 20개다. v1.0은 적용 조건·관측과 진단·조치 순서·검증과 인계, v1.1은 점검 기준·보류/요청·복구와 인계를 담는다. 일반 운영 데모의 7개는 증상·진단·완료 확인이고 일반 시드에서 교육 승인으로 전환하지 않는다. 기본 승인 SOP는 별도 1개다. 운영 업로드 문서는 배포 DB 확인 대상이다.
- `initial_ticket.sop_refs` UUID는 실행 티켓 복제 시 제거되고 `ticket_detail`이 템플릿에서 읽어 승인 SOP 링크를 보여 준다. `learning.py`의 VIEWED/USED는 승인 근거 확인과 실제 조치 이벤트 연결을 기록한다. GET이나 검색 응답만으로 채점용 열람이 기록되지 않으며 학습 근거 등록이 필요하다. SOP 존재나 열람은 조치 선행 조건이 아니다. 해당 시나리오 SOP 참조도 교육 RAG의 필수 필터가 아니다.
- `documents.register_sop`는 원본을 별도 저장하고 해시로 중복을 확인한다. Markdown 제목/절, 텍스트, PDF 페이지에서 텍스트를 추출해 청크를 만든다. `indexing.process_next/_publish`는 `index_jobs`와 `knowledge_chunks`에 결과를 저장한다. `embedding.py`의 Fake 결정적 벡터 또는 Gemini 문서/질의 임베딩, pgvector 768차원을 사용한다. `search_index`는 완료·프로필 일치, 코사인 거리와 문서별 최적 청크를 적용한다. 교육 환경의 일부 경로는 Gemini 임베딩 불가일 때 키워드 대체를 사용한다. 그 경우에도 프로필과 권한을 검사한다.
- 운영 RAG는 운영 SOP와 유효한 해결/종료 운영 티켓을 검색한다. 교육은 전체 교육 승인 SOP, 같은 실행의 유효한 해결/종료 티켓, 대상이 있는 유사 사례 검색의 승인·동일 시나리오·발생 전 과거 사건을 대상으로 한다. 동일 호스트 이력 화면만 호스트까지 일치시킨다. 티켓 색인은 제목·서비스·설명·영향·다음 조치·해결과 전이 사유를 쓰며 개별 조치 관측은 분석의 티켓 이력 도구로 읽는다.
- 본문 변경은 새 원본 등록/색인과 참조 교체가 필요하다. 동일 파일명을 다른 본문으로 시드에 덮으면 해시 검사가 충돌한다. 프로필 변경도 해당 자료 벡터 재생성이 필요하다. 참조·승인 메타데이터 변경만으로 본문 벡터를 다시 만들 필요는 없다. 자동 색인이 완료되기 전에도 승인 SOP 링크·원본 조회와 RAG 검색 가능 여부는 다를 수 있다.
- 부팅 v1.1 SOP의 120초 기준·코드 해석·볼륨 보류·인계는 조치와 맞는다. SOP의 복구 후 POST/OS/업무 응답은 현행 부팅 사례의 실행·평가 단계에 없다. 메모리 v1.1 SOP의 ECC·OOM 수치와 교체 검증은 조치와 일치한다. 승인과 이중화는 미리 기록된 실습 관측을 확인하는 버튼이고, 독립 승인자나 ESD·전원 차단 검증은 없다. v1.0 SOP의 안전 안내 일부도 실제 카탈로그 조건으로 강제되지 않는다.

## 5. 가상 조치 엔진 지원 기능 매트릭스

`actions.rules/perform`가 카탈로그 조회, 동일 매개변수, 메모 요구, `requires`, 1회 실행, 버전, 멱등 처리를 검사한다. 잠근 회차와 티켓에서 `set`을 호스트 JSON에 병합하고 결과를 `ticket_events`에 저장한다. UI는 서버가 준 가능 여부·결과를 표시한다. `repeatable` 표식과 실제 `once`/상태 검사는 별개다.

| 기능 | 분류 | 서버 동작과 한계 |
| --- | --- | --- |
| 1. 호스트 상태 변경 | 구현 완료 | `SimulationRunHost.state` 변경. 예시 memory 교체 후 verification_pending, 재진단 후 healthy. |
| 2. 조치 전후 로그·측정 | 부분 구현 | 관측 결과를 이벤트에 기록하고 `before`나 현재 플래그 기반 출력 가능. 가상 로그 스트림, 공통 시계·측정 생성기 없음. |
| 3. 새 정보 공개 | 부분 구현 | 조치 결과는 실행 시 생성되고 선행 조건으로 단계 접근 제한. 초기 텍스트·이력·키로에 중복 또는 선노출 가능. 자료 전역 공개 정책 없음. |
| 4. 복수 선행 조건 | 구현 완료 | `requires` 전체 등식 AND, guided `after/after_normal/after_issue`. 임의 OR는 별도 구성 필요. |
| 5. 결과에 따른 조건 분기 | 부분 구현 | v1.1 정상/이상 플래그에 따라 후속 접근, Network/BMC 자료 상태별 결과. guided 읽기는 발행 시 고정, `on_normal`만 제공. |
| 6. 조치 실패 및 재시도 | 부분 구현 | 지속 장애·표본 부족·서비스 미회복 표현, 관측 재실행, 멱등 재전송. 실패한 변경의 시도 횟수, 실패 후 변경 재시도 정책 없음. |
| 7. 잘못된 조치 경고·페널티 | 부분 구현 | 서버 409/422와 차단 사유, 평가 미충족. 거절한 시도의 교육 이벤트·감점은 없음. |
| 8. 반복 실행 제한 | 구현 완료 | `once` 티켓 단위와 상태 조건, 멱등 재요청은 기존 영수증 반환. 조회는 반복 가능. |
| 9. 복수 유효 복구 경로 | 미구현 | 일부 점검 순서는 자유, 요청/인계와 복구는 사례별. 동등한 복구 경로 선언과 통합 채점은 없음. |
| 10. 안전·승인 | 부분 구현 | 메모리 v1.1은 가상 승인·이중화 확인 정상 플래그를 강제. 승인 요청·승인 주체·안전 체크 상태 없음. |
| 11. 교체 후 검증 | 구현 완료 | 기본과 guided ECC가 교체 뒤 서버 재진단을 요구하며 결과를 저장. 목표의 POST·인벤토리·OS 검증은 없음. |
| 12. 해결과 이관 구분 | 부분 구현 | 티켓 resolved/closed와 미해결 인계 구분, guided 평가도 일부 구분. 상태 전이 API에 호스트 검증 조건이나 담당 배정·수락 없음. |

## 6. AI 및 키로 연계 구조

### AI 장애분석

- `resources.analyze → queue_analysis → queue.execute → investigate`. 요청은 교육생 입력과 티켓 ID다. 워커 `Toolbox`가 현재 제목·설명·서비스·상태·우선순위·시각·영향·다음 조치·해결 요약과 최근 8개 티켓 이벤트를 읽을 수 있다. `_event_text`는 시작 전 관측과 가상 조치의 관측값·판정·미확인 항목 및 교육생 메모를 구분한다. 재분석하면 새 이벤트를 읽을 수 있다. 요청 시점에 고정된 전체 로그 스냅샷이나 진행 중 답변 자동 갱신은 없다.
- 도구는 SOP·유사 해결 티켓 검색, 티켓 상세·이력 조회, 열린 티켓 목록의 읽기 전용 집합이다. 과거 사건은 유사 사례 검색을 통해 승인·시간 경계 내에서 접근한다. 동일 호스트 DIMM 작업 이력 전용 도구는 없고 교육 화면에 별도 목록이 있다. 출처를 찾으면 증거 키, URL, 제목, 관련도·절/페이지 등의 메타데이터를 부여하고 사용자가 열 때 다시 인가한다.
- `analysis.POLICY/FINAL_POLICY`는 한국어, 사실·가설·과거 해결·SOP 구분, 자료 안 지시 무시, 실제 장비 조치·명령·티켓 변경과 자격증명 공개 금지, 구조화 응답을 요구한다. `schemas.validate_draft`는 직접 티켓 출처의 확인 사실, 유효 인용, 형식·길이를 검사한다. API는 결과와 도구 호출 요약을 제공한다. 시스템 지시 원문과 모델 내부 추론은 사용자 응답 필드에 없다. 모델·도구·시간 예산과 오류 처리가 있다.
- 일반 분석 도구에 `guided_cases` 원본 또는 QA 정답 파일을 직접 읽는 경로는 없다. 초기 설명·이전 관측·다음 조치·승인 SOP·유사 해결 자료로부터 교육생보다 먼저 절차나 후보를 제시할 수 있다. 결과 검증은 출처 종류와 키에 적용되므로 시나리오별 공개 단계나 정답 표현의 의미 검증은 없다.

### 키로

| 조사 항목 | 현행 |
| --- | --- |
| 행동 신호 | `frontend/src/companion/companion-tutor.ts`와 `tutor.verified_events`가 티켓 보기, 검색 완료·결과 수, SOP 열기, 분석 완료·실패, 워크플로 단계 완료·취소, 티켓 진행, 활성 시간을 사용한다. 검색 영수증과 서버 분석·진행 이벤트를 확인한다. SOP 열기 신호는 승인 문서 확인을 거친다. |
| 자동 제안 점수 | 최근 5분 마지막 두 검색이 모두 빈 결과 +3, 최근 10분 분석 2회 이상 +2, 근거 SOP 미열람 +2, 활성 90초 및 최근 90초 무진행 +1. 패턴별 한 번 합산. low/normal/high 임계치 7/5/3, 쿨다운 420/180/90초. 중복 지문, 활성 작업, 15분 내 두 번 닫기, 탭·티켓 변경 등으로 억제한다. 10초 제안, 클릭 후에만 생성한다. |
| 상황 인식 | `service.scoped_context`의 실행·티켓 ID, 상태, 제목·설명·영향·다음 조치, 작업 요약, 호스트 `asset_kind`와 `error_code`를 사용. `tutor_worker.answer_tutor`는 신호·이전 힌트·검색 SOP까지 사용한다. 시나리오별 단계 그래프를 직접 해석하지 않는다. |
| 가상 조치 및 오조치 | 성공한 조치 이벤트는 일반 진행 신호, 바뀐 오류 코드는 다음 힌트에 반영 가능. 세부 선행 조건·단계별 측정·거절 원인을 튜터가 읽는 경로는 없다. 오조치 기반 제안 규칙도 없다. |
| 단계별 힌트·승인 | 1단계 사고 유도 질문, 2단계 확인 위치, 3단계 초기 확인 절차. 버전별 힌트 설정은 없다. `tutor_routes.linked_offer/linked_workflow`와 `actions/workflows`를 통해 채팅·SOP·분석·화면 이동/강조 등을 제안하고 사용자 승인 후 진행한다. 가상 재장착·교체나 승인 행위를 직접 실행하지 않는다. |
| 정답 경계 | 1단계 정답·전체 절차 공개 금지는 프롬프트 지시다. 백엔드가 관측 전이라도 `host.state.error_code`를 전달하며, 코드가 있으면 1단계 답에 포함하도록 검증한다. 승인 SOP는 전체 교육 검색 범위다. 목표에서는 최초 미확인 코드를 전달하지 않도록 조치 근거의 공개 상태를 적용해야 한다. |

## 7. 인수인계 및 평가 구조

- 이전 근무는 `incoming_report_snapshot`의 요약과 이월 티켓 링크, `scenario_observation.details.crew`와 가상 시각으로 표현한다. 복제된 이전 이벤트도 DB actor는 실행 소유자이므로 이전 근무자 구분은 이벤트 종류·crew에 근거한다. 현재 작업은 `actions.perform`의 조치/자유 메모 이벤트와 `handover.ticket_routes`를 재사용하는 `TicketWork` 생성·수정 및 티켓 상태 이력이다.
- `simulation.handover.save_draft/generate_draft`는 후보 스냅샷 수집, 선택, 요약과 티켓별 다음 조치 편집, 버전 관리, 선택적 AI 초안을 제공한다. `finalize_training`은 최신 소스·리비전을 대조하고 누락 경고, 최종 확정 리비전, 실행 완료, 평가 예약을 한 트랜잭션에 저장한다. 미해결 티켓이 있어도 확정 가능하다. 저장 상태는 `CONFIRMED`이고 교육 API는 `FINALIZED`로 반환한다. 작업 승인과 인계 확정은 다른 동작이다.
- `evaluation_input.frozen_input`은 마지막 순번까지의 이벤트·학습 근거, 작업, 최종 상태, 인계 포함/다음 조치/작성 메모, 경고, guided 단계 코드를 고정한다. 초기/이월만 채점하며 수동 생성 티켓은 평가 대상에서 제외된다. 기존 해결 티켓과 무조치 티켓도 대상이다. 해결 수는 최종 `resolved/closed` 수이며 기술 복구 증명의 수와 다르다.
- `evaluation_rules.grade` 항목은 장애 이해, 동일 호스트 이력 확인·활용, 승인 SOP 확인·활용, 가상 조치 타당성, 조치 후 재검증, 검증 가능한 업무 기록, 미해결 업무 인계다. 항목별 `PASS / NOT_MET / NOT_OBSERVED / NOT_APPLICABLE`과 근거를 제공한다. **배점과 총점은 없다.** `evaluation_worker.publish`는 결과별 개수를 합산하고 별도 자연어 설명을 예약한다. 설명은 규칙 판정을 변경하지 않는다.
- `USED`는 열람→수행→연결 순번을 비교한다. 기본 규칙은 특정 조치 코드·재진단 순서를, 네트워크·BMC 버전은 관측 결과 및 작성 인계를, guided는 지정 단계의 앞선 관측과 마지막 재검증을 확인한다. 일부 선행 작업끼리의 순서는 자유다. `POST_REPAIR_VALIDATION`은 guided `MEASURED`가 있으면 지속 장애 관측도 검증 수행으로 인정하고, 복구·인계 판단은 별도 조건을 본다. 문서 정확성은 작업 내용·인계 텍스트의 존재와 근거 포함을 검사하며 기술적 문장 정확성까지 판독하지 않는다. 안전 승인 감사와 여러 유효 복구 경로별 평가는 미구현이다. `rule_version`으로 코드 내 동작을 선택할 수 있고 범용 케이스별 평가 DSL은 없다.

## 8. 목표 시나리오 Gap Analysis

Level 0은 그대로 사용, Level 1은 콘텐츠 변경, Level 2는 기존 엔진·API·UI의 제한 확장, Level 3은 공통 상태·권한·평가 모델의 구조 변경이다. 아래는 시연을 위한 최소 구현 추정이다.

| 요구사항 | 현행 지원 | 코드·DB 근거 및 구현 방법 | 범위 | 기존 영향·난이도 | 주요 위험/제약 |
| --- | --- | --- | --- | --- | --- |
| 초기 티켓은 POST 실패·BMC 접속·OS 불가·영향만 | 부분 | `initial_ticket`에 제한된 설명을 쓰고 `observed_history/next_action`도 동일 경계로 검토 | 1 | 신버전 시드, 낮음 | AI와 키로의 별도 정보 경로 |
| 1 이전 인수 확인 | 완료 | `clone_seed`, `incoming_report_snapshot`에 이전 교대 기록 | 0 | 기존 화면, 낮음 | 인수 열람을 평가·게이트하려면 이벤트 추가 필요 |
| 2 POST 로그 | 부분 | guided 읽기에서 가상 하드웨어·펌웨어·시각·코드·경과 시간과 해석 한계를 공개 | 1 | 새 자료, 낮음 | 새 버전 활성화는 별도 엔진 경로 필요. 코드 하나로 DIMM 확정 금지 |
| 3 BMC SEL | 부분 | 별도 guided 읽기/표시 코드와 시간순 관측, BIOS/SEL 상관관계 | 2 | 결과 표시와 코드 등록, 중간 | 기존 BMC 연결 진단은 SEL 아님 |
| 4 동일 호스트 DIMM 교체 이력 | 완료 | `ScenarioIncident`, `host_incidents`에 발생 전 승인 이력 추가 | 1 | 시드·검색, 낮음 | 현재 장애 해결 방법을 미리 쓰지 않음 |
| 5 SOP·AI 검색 | 완료 | `sop_refs`, 승인 검색·`Toolbox` 및 맞춤 SOP | 1 | 문서·색인, 낮음 | 일반 승인 SOP 검색 범위와 평가용 자료 분리 |
| 5 AI·키로가 획득 증거만 활용 | 부분 | `_event_text/scoped_context/tutor_worker` 공통 공개 근거를 성공한 이벤트에서 구성. 최초 호스트 오류코드 직접 전달 차단 | 2 | 두 AI 경로와 응답 재인가, 중간~높음 | 같은 회차의 다른 자료와 초기 텍스트도 검수. 문장 수준 보장에는 별도 검증 필요 |
| 6 가상 작업 승인·안전 | 부분 | guided 확인 읽기와 조건 플래그에 승인·전원 격리·ESD 실습 체크 적용 | 2 | 신규 사례 한정, 중간 | 실제 분리 승인자·감사·불승인 워크플로는 Level 3 |
| 7 DIMM 재장착 | 미구현 | `perform`의 가상 변경으로 전용 코드와 대상 슬롯, 결과·상태 저장 | 2 | 조치 집계·UI, 중간 | 기존 카탈로그 코드와 충돌 방지 |
| 8 재장착 후 장애 지속 | 부분 | 재장착 이후 별도 읽기, 지속 `ISSUE_FOUND` 기록을 예비 DIMM 교체 조건으로 | 2 | guided 플래그 확장 또는 기존 `after_issue` 활용, 중간 | 재장착 실행 성공과 복구 실패 구분 |
| 9 정상 예비 DIMM 교체 | 부분 | `REPLACE_MEMORY`에 예비 부품·슬롯·승인 조건, verification_pending 설정 | 2 | 신버전 전용 규칙, 중간 | 기존 ECC 실습과 조건 공유로 인한 회귀 |
| 10 POST 완료 검증 | 부분 | 교체 뒤 별도 POST 정상 관측 | 2 | 결과·평가 코드, 중간 | 사전 POST와 분리하거나 상태에 따라 같은 보기 전환 |
| 11 메모리 인식 검증 | 미구현 | 인식 슬롯과 총 용량의 예상치·측정치 비교 | 2 | 새 관측과 UI, 중간 | 측정 누락과 실제 불일치 구분 |
| 12 OS 부팅·연결 검증 | 미구현 | OS 기동과 연결/서비스 확인을 분리하고 세 검증 모두 충족 후 healthy·해결 허용 | 2 | 회차별 티켓 전이 검사, 중간~높음 | 전이 API 우회, 서비스와 관리 접속 의미 혼동 |
| 13 작업 기록 | 완료 | `TicketEvent`, `TicketWork` 및 고장 전후 근거 링크 사용 | 0 | 기존 화면, 낮음 | 자유 메모가 조치 사실처럼 취급되지 않도록 근거 인용 |
| 14 인계 보고서 | 완료 | `save_draft/finalize_training` 사용. 실패 지속·승인 누락은 보류/인계 | 0 | 기존 화면, 낮음 | 해결과 회차 종료가 별개 |
| 14 시나리오 전용 평가 | 부분 | 신버전 규칙으로 승인→재장착→지속 확인→교체→POST·인식·OS 검증, 기록·이관 증거를 평가 | 2 | 기존 결과 API 유지, 중간~높음 | 현재 guided 단일 마지막 코드로 세 검증을 대체하면 누락을 놓침. 범용 경로/배점은 Level 3 |

## 9. 개선 대안 비교 및 추천

| 대안 | 교육 경험 | 한계 | 개발 비용·회귀 | 유지보수·확장 |
| --- | --- | --- | --- | --- |
| A 콘텐츠 중심 | 기존 boot·memory에서 더 좋은 인수·SOP·관측·과거 이력과 정해진 판단 제공. 기존 guided 동작 안에서 정적 조치 시연 가능 | 새로운 조치 유형과 실습 승인 상태, 검증 강제, AI 공개 경계를 안정적으로 보장하기 어렵다 | 낮음. 기존 발행 버전을 보존하며 새 데이터 공급 경로 검토 필요 | 각 사례 작성은 쉽고 코드 허용 목록·고정 채점 제약이 남는다 |
| B 제한적 확장 | 하나의 통합 POST 실습에서 증거 획득→가상 안전/승인→재장착 후 지속→교체→세 검증→기록·인계·평가. 대안 보류/이관도 표시 | 고정 시연 조건과 제한된 분기. 범용 교육 저작/임의 복구 조합은 별도 과제 | 중간. 새 버전 한정 상태·공개 정책·평가로 기존 회귀를 제한 | JSON과 기존 이벤트 재사용. 버전 예외 누적을 막기 위해 사례 정의와 평가 계약을 함께 관리 |
| C 구조 개선 | 선언형 상태·행동·분기·공개 조건, 장비/펌웨어 프로파일, 복수 복구 경로와 평가, 역할별 승인 | 스키마·사양·저작/검증 절차 및 기존 회차 호환성 설계 필요 | 높음. 마이그레이션·평가·AI·UI 회귀 범위가 넓음 | 다수 시나리오와 변형을 운영할 때 확장성이 높음 |

추천은 **B**다. 내부 결함과 공개된 관측을 분리하고, 신규 시나리오만 현재와 다른 흐름을 선택하게 한다. 동일 점검을 여러 관측 코드로 표현할지 상태별 측정으로 표현할지는 데모 화면을 기준으로 결정하되, AI와 평가가 읽는 증거 ID는 같은 실제 조치 이벤트를 가리켜야 한다. 세 복구 검증 증거 없이 해결 처리되는 경로와 조치 전 정답 노출을 우선 검증하는 범위가 적절하다.

## 10. 추가 확인이 필요한 사항

| 확인 대상 | 이번 검토 결과와 남은 확인 |
| --- | --- |
| 실제 설치 목록 | 저장소 기준 기본 2버전 및 선택 코퍼스 16버전. 운영/시연 DB의 활성 버전·승인 SOP·색인 프로필·원본 유무는 읽기 전용 확인이 별도로 필요하다. |
| 문서 차이 — 승인 SOP와 템플릿 수 | `synthetic-operations-corpus.md`의 20개/80개는 해당 선택 코퍼스만 해당한다. 기본 시나리오와 별도 SOP 및 RAG 데모 시드까지 포함하는 전체 설치 수가 아니다. |
| 문서 차이 — 관측 공개 | 문서에서 조치 결과에 값이 표시된다고 설명하지만 seed가 같은 관측을 최초 설명과 이전 이력에 넣는다. 키로도 호스트 내부 오류 코드를 직접 읽는다. 적용할 공개 규칙을 합의해야 한다. |
| 문서 차이 — SOP 검증·평가 | 부팅 SOP의 복구 후 POST·OS·업무 응답 단계는 현재 engine 흐름에서 수행할 수 없다. 코퍼스 QA 기대값은 실제 채점에 넣지 않는다. `PRD-merged-draft.md`의 확장 통계·자유 분기·대화형 Bot은 향후 항목이며 현재 판정별 건수와 정적 Bot 일정을 제공한다. |
| POST 및 가상 하드웨어 | 프로파일명/펌웨어와 코드 분류, SEL 시각 의미, 메모리 인식 기준, OS 및 접속 정상 조건을 합의할 필요가 있다. 코드는 단서이며 단독 부품 판정으로 쓰지 않는다. |
| 승인·종료 정책 | 가상 승인 기록 조회와 독립 승인자의 승인 사이 범위, 작업 중 전원/ESD·서비스 안전 확인 항목, 기술 검증 미충족 상태에서 해결을 차단할지, 미해결 이관의 필수 문구를 정해야 한다. |
| 정적 검증 근거 | `test_simulation_workflows`는 고정 시각·선행 조건·멱등 처리, `test_training_isolation`은 직접 ID·검색·worker 격리, `test_corpus_actions`는 guided/BMC/network의 근거와 판정, `test_training_evaluation`은 확정과 조치의 잠금·고정 평가, `test_companion_tutor`와 브라우저 스펙은 제안·클릭·승인·만료를 검증하도록 작성됐다. 이번에는 테스트 코드만 검토했다. |
| 환경 및 작업 범위 | DB 조회/쓰기, 초기화, 마이그레이션, 외부 AI 호출은 수행하지 않았다. 분석 보고서만 작성했다. |
