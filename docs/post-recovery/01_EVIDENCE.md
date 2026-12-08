# 합성 관측 데이터 계약 — POST v1.0

모든 데이터는 가상 장비용. 00_MASTER.md의 공개 규칙을 따른다. 아래는 대표 정상 경로의 fixture이며 부팅 ID/이벤트 번호를 실제 런타임 순번으로 생성한다. 동일 상태의 반복 부팅은 동일 유형의 결과를 새 세션으로 제공한다. 이전 로그를 덮어쓰지 않는다. 로그 목록은 주요 이벤트 발췌이며 전체 실제 제조사 출력이 아니다. BMC 신규 조회는 접근 가능 상태에서만 허용한다.

## EV-01 BMC 및 전원 상태
compute-r03-s12 / SIM-SRV-00312 / SRV-R03 / SIM-SERVER-GEN1 / SIM-MB-GEN1 / UEFI 1.4.2 / BMC 2.8.0 / 10.20.3.12. 최초 system ON, PSU A/B present OK, redundancy available, BMC OK, boot failed, OS unreachable. 이후 조회 시 현재 공개 가능 상태를 반영. 내부 오류 코드 포함 금지.

## EV-02 최초 POST
BOOT-001, 이전 교대 06:50 KST. 아래 elapsed와 절대 시각 일치.

| elapsed sec | code | severity | message |
|---:|---|---|---|
|0|—|INFO|System power on|
|1|0x10|INFO|PEI Core started|
|3|0x11|INFO|Pre-memory CPU initialization|
|5|0x15|INFO|Pre-memory chipset initialization|
|8|0x2B|INFO|Reading memory SPD data|
|12|0x51|ERROR|Memory SPD read failure|
|300|0x51|ERROR|No further POST progress observed|

Last code unchanged 288s, window 300s, POST failed, BDS not reached, OS not started. 마지막 행은 관측자의 기록으로 구분 가능. 슬롯/근본 원인 미표시.

## EV-03 최초 SEL
| ID | time | sensor | severity | message |
|---|---|---|---|---|
|003E|3일 전|Memory/A1|WARN|Correctable ECC threshold exceeded|
|003F|06:10:00|System Power|INFO|System power off|
|0040|06:10:12|Power Supply|WARN|PSU A input lost|
|0041|06:50:00|System Power|INFO|System power on|
|0042|06:50:12|Memory/A1|CRITICAL|SPD communication failure|
|0043|06:50:13|System Firmware|CRITICAL|Memory initialization failed|

003E는 이전 모듈, 0040은 이전 승인된 격리 과정의 이벤트. 전체 전원 이벤트 기록이 아님. 현재 PSU는 정상. 0042/43만 현재 부팅 관련 신규 오류 두 건.

## EV-04 인벤토리
Last successful POST(06:40 교체 전의 캐시, 수집 시점 명시), stale. Expected 256 GiB/16 DIMMs, current detected capacity/count null. 전체 16슬롯의 마지막 정상 사양. A0 MEM-00080, A1 MEM-00081(캐시). 현재 부품 ID MEM-00421은 별도 이력 열람/물리 확인 후 공개. SPD 읽기 실패는 SEL 등 해당 근거를 확보했을 때만 함께 표시; 캐시 자체에서 미확인 오류를 누출하지 않는다. A0 현재 SPD 미확인. 슬롯별 캐시 용량은 16 GiB이고 현재 감지 용량이 아니다.

## EV-05 동일 호스트 이력
00_MASTER.md §2 네 건. WO-MEM-081: 06:40 A1 MEM-00081 → MEM-00421, 반복 ECC, 승인 사양 SIM-MEM-D5-16G-4800-R1, 안전 및 물리 교체 완료, POST failed, OS not performed. 라벨/승인 목록 대조 완료, 후속 진단 인계. 나머지 이력은 3일/14일/30일 전으로 분리. 해당 이력은 현행 VIEWED/USED 연결 활용.

## EV-06 작업 승인/안전
가상 승인 기록 존재, 호스트 대상, DIMM 점검·재장착·조건부 승인 부품 교체 범위. 초기 운영 제외는 사실이지만 학습자 확인은 false. 승인/대상/서비스/전원 OFF/격리/잔류/ESD 확인 미수행. 안전 작업 세션에서 approval verified, target matched, service isolation confirmed, system OFF, PSU A/B disconnected, residual passed, ESD confirmed. 물리 작업 허용 여부는 서버 계산. 전원 격리 시 BMC 불가, 잔류/ESD는 가상 물리 조치 결과(센서 측정 아님).

## EV-07 물리 점검 및 재장착
안전 충족 후 대상 슬롯과 같은 채널 표시. 대표 A0 MEM-00080, A1 MEM-00421, 16GiB DDR5 ECC RDIMM 4800 MT/s 1Rx8 4800-A. 장착/클립 정상, 외관 손상/이물질 없음, 라벨 일치, 내부 전기 상태 미확인. 다른 슬롯은 허용된 점검 범위에 한해 실제 슬롯 자료 반환; A1 정보를 대신 반환하지 않는다.
RESEAT_DIMM 영수증: target CPU0/A/A1, component MEM-00421, safety passed, removed/reinstalled yes, retention and restoration check passed, execution success, recovery not verified. 부품 ID 변경 없음.

## EV-08 재장착 후 POST
BOOT-002 대표, 상대 시간. 0 power on, 1 0x10 PEI, 3 0x11 CPU, 5 0x15 chipset, 9 0x2B SPD, 14 0x51 SPD read failure(ERROR), 300 0x51 no further progress(ERROR). Last code unchanged 286s, window 300s, POST failed, OS not started. 조회 후 이전 관측과 비교 가능. 재장착 자체가 성공했어도 장애 지속.

## EV-09 재장착 후 SEL
누적 기록에 추가(대표 번호): 0044 BOOT-002 T+0 System Power power on INFO; 0045 T+14 Memory/A1 SPD communication failure CRITICAL; 0046 T+15 System Firmware Memory initialization failed CRITICAL. 신규 관련 오류 2건. 과거 오류 보존.

## EV-10 예비 부품
00_MASTER.md §4 후보 5종. 모든 후보의 사양과 사용 가능 여부 표시. 정답 표시/자동 선택 없음. 호환성 검사 결과만 불일치 항목 및 승인/가용 상태 반환. Timing 표기 4800-A는 SIM-JEDEC-4800-A와 동일하게 정규화.

## EV-11 교체 영수증
REPLACE_DIMM, target CPU0/A/A1, removed MEM-00421, installed MEM-00501, 16 GiB DDR5 ECC RDIMM 4800 MT/s 1Rx8 4800-A. compatibility/approved/safety passed, physical installation completed, retention/restoration completed, execution success, verification pending, fault resolution not verified. 전원 격리 유지, POST 미실행, BMC 불가, OS 종료. 내부 결함 제거는 공개 응답에 직접 포함하지 않는다.

## EV-12 정상 POST
BOOT-003 대표, 상대 초. 모든 행 INFO. 코드 없는 행은 null.
| elapsed | code | message |
|---:|---|---|
|0|—|System power on|
|1|0x10|PEI Core started|
|3|0x11|Pre-memory CPU initialization|
|5|0x15|Pre-memory chipset initialization|
|9|0x2B|Reading memory SPD data|
|12|0x2C|Memory presence detection|
|15|0x2D|Memory timing configuration|
|18|0x2E|Memory configuration|
|20|—|Memory training started|
|151|0x31|Memory installed|
|154|—|Detected memory: 256 GiB|
|158|0x60|DXE Core started|
|172|0x90|Boot Device Selection started|
|175|—|Boot volume detected|
|178|—|POST completed|
|181|—|OS bootloader started|

178초 정상(메모리 변경 후 300초 기준). 일반 재부팅 예상 90~120초와 혼동 금지. 반복 일반 부팅의 합성 소요 시간은 해당 상태에 맞게 정의.

## EV-13 정상 인벤토리
Current, 해당 boot session. 2 sockets/48 physical cores, 16/16 DIMMs, 256 GiB, 각 CPU 128 GiB. 슬롯 A1 MEM-00501, 나머지 기존 구성 유지. A1 16 GiB, rated 4800, configured 4000 MT/s, 1Rx8, 4800-A, SPD read PASS, training PASS. 모든 슬롯 사양/식별자 일관. 현재 관측을 조회한 경우만 검증 근거.

## EV-14 정상 SEL
이전 0042/43 및 0045/46 보존. 신규 대표 0047 BOOT-003 T+0 System Power power on INFO, 0048 T+151 System Firmware memory initialization completed INFO, 0049 T+178 System Firmware POST completed INFO. 신규 관련 오류 0, 과거 관련 오류 4(기존 ECC 제외한 SPD/initialization 이벤트 집계). 조회 성공 및 관측 구간 명시. 장시간 안정성 보장 의미 아님.

## EV-15 OS 통합 검증 (최신 간소화 합의)
단일 결과: hostname compute-r03-s12, OS Boot Completed, SSH Reachable, System State Running, 신규 관련 커널 오류 없음, PASS. 실패 부팅에서는 OS not started, SSH unreachable, system state 미확인, kernel errors 미확인(null), FAIL 또는 기존 동등 결과. 개별 명령어/터미널 UI 구현 금지. CPU/DIMM 중복 검증 없음.

## EV-16 기술 정상화 집계
현재 세션에 유효한 POST/인벤토리/SEL/OS 증거 전부 정상일 때만 기술 검증 PASS/Healthy. 미수행 항목은 명확히 구분. 부품 ID·슬롯·구성 일치 확인. OOS 유지. 작업 기록 조건까지 충족하면 resolve 가능. 별도 버튼 불필요. 운영 복귀 로그 생성 금지.

## 구조 예시 (실제 스키마에 맞게 변환)
```json
{"evidence_id":"EV-08","source":"UEFI_CONSOLE","host_key":"compute-r03-s12","boot_session_id":"BOOT-002","schema_version":"1.0","logs":[{"entry_id":"BOOT002-006","elapsed_sec":14,"severity":"ERROR","code":"0x51","message":"Memory SPD read failure"}]}
```
기존 readings 값/expected/maximum/null 의미 유지. 관측 원자료와 학습자 판단을 구분한다. 공개 응답에 내부 truth, 미확인 자료, 이후 결과를 첨부하지 않는다.
