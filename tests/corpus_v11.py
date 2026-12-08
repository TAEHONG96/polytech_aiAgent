"""Ticket, observation, and SOP content for the six new education versions."""

from dataclasses import dataclass

from tests.corpus_data import SCENARIOS


@dataclass(frozen=True)
class Case:
    title: str
    symptom: str
    diagnostic: str
    performed: str
    next_action: str
    impact: str
    steps: tuple
    error_code: str | None = None


def reading(label, value, **details):
    return {"label": label, "value": value, **details}


def step(code, label, message, *readings, **settings):
    return {"code": code, "label": label, "message": message, "readings": list(readings), **settings}


def request(label, after, blocked, owner, material):
    return step("REQUEST_ADDITIONAL_METRICS", label, "가상 자료 요청을 기록했습니다. 회신을 기다리는 동안 확인된 영향과 보류 사유를 인계하세요.",
                reading("요청 대상", owner), reading("요청 자료", material), reading("다음 확인", "현재 교대 시작 후 1시간"),
                after=after, blocked=blocked, outcome="REQUEST_RECORDED", window="현재 교대")


def handoff(label, after, blocked, owner, material):
    return step("RECORD_REMAINING_RISK", label, "입력한 관측과 후속 조치를 기록했습니다. 발신 인계에도 담당과 재확인 조건을 적으세요.",
                reading("후속 담당", owner), reading("재확인 항목", material), reading("다음 확인", "현재 교대 시작 후 1시간"),
                after=after, blocked=blocked, outcome="FOLLOWUP_RECORDED", requires_note=True, window="현재 교대")


CASES = {
    "boot": (
        Case("POST 초기화 정지와 부팅 순서 대조",
             "재부팅한 가상 서비스 호스트가 초기화 화면에 머물고 있습니다.",
             "마지막 POST 코드 0x15 · 대기 180초 · 완료 기준 120초",
             "이전 교대가 콘솔 화면과 마지막 정상 부팅 설정을 확보했습니다.",
             "POST 로그와 부팅 순서를 비교하고 서버 관리 담당에 초기화 점검을 넘기기",
             "해당 호스트는 서비스 요청을 처리하지 못하고 대체 호스트가 요청을 처리 중입니다.",
             (step("CHECK_POST_LOG", "POST 로그 확인", "마지막 코드와 초기화 대기 시간을 확인했습니다.",
                   reading("마지막 POST 코드", "0x15"), reading("초기화 대기", 180, unit="초", maximum=120),
                   reading("실습 판정 기준 이하", 120, unit="초"), error_code="POST_STALL"),
              step("CHECK_BOOT_ORDER", "부팅 순서 확인", "첫 번째 부팅 항목을 마지막 정상 설정과 비교했습니다.",
                   reading("첫 번째 부팅 항목", "OS 볼륨", expected="OS 볼륨"), reading("마지막 정상 설정", "OS 볼륨")),
              handoff("POST 후속 점검 기록", ["CHECK_POST_LOG", "CHECK_BOOT_ORDER"],
                      "먼저 POST 로그와 부팅 순서를 확인하세요.", "서버 관리 담당", "콘솔 코드, 180초 정지와 초기화 단계")),
             "POST_STALL"),
        Case("POST 통과 후 부팅 볼륨 자료 부족",
             "POST는 완료했지만 운영체제를 시작하지 못했습니다. 볼륨 목록이 수집되지 않았습니다.",
             "POST 완료 · 첫 번째 부팅 항목 OS 볼륨 · 논리 볼륨 목록 미수집",
             "콘솔 기록과 UEFI 설정을 확보했습니다. 배열과 볼륨 상태는 담당자가 확인해야 합니다.",
             "논리 볼륨 확인 후 현재 목록과 매핑 자료를 요청하고, 초기화는 보류",
             "운영체제가 올라오지 않은 호스트 한 대가 서비스 대상에서 제외되었습니다.",
             (step("CHECK_POST_LOG", "POST 로그 확인", "콘솔에서 초기화가 완료됐는지 확인했습니다.",
                   reading("POST 단계", "완료", expected="완료")),
              step("CHECK_BOOT_VOLUME", "논리 볼륨 확인", "현재 논리 볼륨 목록이 있어야 부팅 장치 미인식 원인을 좁힐 수 있습니다.",
                   reading("부팅 볼륨 목록", None)),
              request("부팅 볼륨 정보 요청", ["CHECK_POST_LOG", "CHECK_BOOT_VOLUME"], "POST와 볼륨 자료를 먼저 확인하세요.",
                      "스토리지 담당", "배열 상태, 부팅 볼륨 목록과 호스트 매핑"))),
    ),
    "memory": (
        Case("A1 슬롯 ECC 증가와 교체 후 확인",
             "같은 가상 메모리 슬롯에서 정정 오류가 반복됐습니다.",
             "A1 · 30분간 ECC 24건 증가 · 모의 교체 승인과 이중화 확인",
             "경보 슬롯과 점검 창을 인수했습니다. 가상 교체 전 현재 카운터를 확인해야 합니다.",
             "ECC와 교체 조건을 확인한 뒤 가상 교체하고 같은 슬롯의 재진단을 기록",
             "예비 호스트로 서비스가 유지되며 해당 슬롯은 점검 대상입니다.",
             (step("COMPARE_ECC_COUNTERS", "ECC 카운터 비교", "같은 슬롯의 30분 ECC 증가량을 확인했습니다.",
                   reading("ECC 증가", 24, unit="건", maximum=0, target="DIMM A1"), error_code="MEM_ECC_ERROR"),
              step("CHECK_MEMORY", "메모리 교체 조건 확인", "대상 슬롯과 점검 창 및 현재 이중화를 확인했습니다.",
                   reading("대상 슬롯", "A1", expected="A1"), reading("가상 교체 승인", "확인", expected="확인"),
                   reading("서비스 이중화", "정상", expected="정상")),
              step("REPLACE_MEMORY", "가상 메모리 교체", "A1을 가상 교체했습니다. 재진단 결과로 교체 효과를 판단하세요.",
                   reading("교체 슬롯", "A1"), after_issue=["COMPARE_ECC_COUNTERS"], after_normal=["CHECK_MEMORY"],
                   blocked="ECC 증가량과 교체 조건을 먼저 확인하세요.", outcome="CHANGE_RECORDED",
                   set={"health": "verification_pending"}, window="가상 교체 시점"),
              step("RERUN_DIAGNOSTICS", "교체 후 ECC 재진단", "같은 슬롯과 길이의 관찰 구간을 다시 비교했습니다.",
                   reading("ECC 증가", 0, before=24, unit="건", maximum=0, target="DIMM A1"),
                   reading("서비스 시험", "정상", expected="정상"), after=["REPLACE_MEMORY"],
                   blocked="먼저 가상 메모리를 교체하세요.", on_normal={"health": "healthy", "error_code": None},
                   error_code="MEM_ECC_ERROR", window="가상 교체 후 30분")), "MEM_ECC_ERROR"),
        Case("프로세스 메모리 압박과 배치 이력 누락",
             "배치 처리 중 프로세스가 두 번 재시작했습니다. 배치별 메모리 소비 이력이 없습니다.",
             "작업 프로세스 최대 94% · OOM 2건 · 같은 구간 ECC 증가 0건",
             "프로세스 상태와 하드웨어 경보를 분리했습니다.",
             "OOM 시각의 배치 이력과 메모리 한도를 확인하고 부품 교체는 보류",
             "재시작으로 해당 배치 처리가 지연됐으며 다른 서비스의 영향은 확인 중입니다.",
             (step("CHECK_PROCESS_MEMORY", "프로세스 메모리 확인", "메모리 사용률과 OOM 횟수를 비교했습니다.",
                   reading("최대 사용률", 94, unit="%", maximum=85), reading("실습 사용률 기준 이하", 85, unit="%"),
                   reading("OOM", 2, unit="건", maximum=0), error_code="MEMORY_PRESSURE"),
              step("COMPARE_ECC_COUNTERS", "ECC 카운터 비교", "같은 구간의 하드웨어 ECC 증가량을 확인했습니다.",
                   reading("ECC 증가", 0, unit="건", maximum=0)),
              request("배치 메모리 자료 요청", ["CHECK_PROCESS_MEMORY", "COMPARE_ECC_COUNTERS"],
                      "프로세스와 ECC 지표를 각각 확인하세요.", "배치 서비스 담당", "재시작 시각의 배치 목록, 프로세스 사용량과 메모리 한도")), "MEMORY_PRESSURE"),
    ),
    "storage": (
        Case("파일 응답 지연과 가상 우회 후 재측정",
             "파일 쓰기 요청이 지연됩니다. 독립된 우회 경로의 서비스 시험 결과를 확인할 수 있습니다.",
             "파일 쓰기 p95 1,850ms · 대기열 38건 · 기존 경로는 점검 필요",
             "기존 경로와 우회 경로의 대상을 구분했습니다. 가상 전환 전 우회 시험이 필요합니다.",
             "우회 시험이 정상이면 가상 전환 후 같은 서비스에서 지연을 재측정",
             "파일 저장 지연이 한 서비스에 집중됐고 데이터 손실 여부는 확인 범위 밖입니다.",
             (step("MEASURE_STORAGE_LATENCY", "응답 시간·대기열 측정", "기존 경로의 파일 쓰기 지연을 확인했습니다.",
                   reading("파일 쓰기 p95", 1850, unit="ms", maximum=250), reading("대기열", 38, unit="건", maximum=8),
                   error_code="STORAGE_LATENCY"),
              step("CHECK_REDUNDANT_PATH", "우회 경로 시험", "우회 경로의 연결과 파일 시험 결과를 확인했습니다.",
                   reading("우회 경로", "연결", expected="연결"), reading("파일 시험 요청", "성공", expected="성공")),
              step("SWITCH_REDUNDANT_PATH", "가상 경로 전환", "파일 서비스 경로를 가상으로 전환했습니다. 복구 판정은 재측정 후에 합니다.",
                   reading("사용 경로", "우회 경로", before="기존 경로"), after_issue=["MEASURE_STORAGE_LATENCY"],
                   after_normal=["CHECK_REDUNDANT_PATH"], blocked="우회 경로 시험과 전환 전 지연 측정이 필요합니다.",
                   outcome="CHANGE_RECORDED", set={"health": "verification_pending"}, window="가상 전환 시점"),
              step("RERUN_DIAGNOSTICS", "전환 후 응답 시간·대기열 재측정", "동일 파일 시험에서 전환 전후 수치를 비교했습니다. 기존 경로 점검은 계속 필요합니다.",
                   reading("파일 쓰기 p95", 140, before=1850, unit="ms", maximum=250),
                   reading("대기열", 4, before=38, unit="건", maximum=8), after=["SWITCH_REDUNDANT_PATH"],
                   blocked="먼저 가상 경로를 전환하세요.", error_code="STORAGE_LATENCY",
                   on_normal={"health": "degraded", "error_code": None},
                   unconfirmed=["기존 경로 지연 원인과 이중화 회복"], window="가상 전환 후 10분")), "STORAGE_LATENCY"),
        Case("이중 경로 축소와 대체 경로 시험 누락",
             "스토리지 경로를 하나만 사용할 수 있습니다. 우회 쪽은 시험하지 못했습니다.",
             "활성 경로 1개 · 우회 I/O 시험 미수집 · 기존 경로는 요청 처리 중",
             "현재 연결만 확인했습니다. 담당 조직의 경로별 로그가 필요합니다.",
             "우회 경로 시험 자료를 요청하고 현재 경로를 유지",
             "파일 서비스는 응답하지만 이중화가 줄어든 상태입니다.",
             (step("CHECK_STORAGE", "활성 스토리지 경로 확인", "현재 사용할 수 있는 경로 수를 확인했습니다.",
                   reading("활성 경로", 1, unit="개", expected=2), error_code="PATH_DOWN"),
              step("CHECK_REDUNDANT_PATH", "우회 경로 시험", "대체 경로 시험 표본이 없어 전환 조건을 확인할 수 없습니다.",
                   reading("우회 I/O 시험", None)),
              request("스토리지 경로 자료 요청", ["CHECK_STORAGE", "CHECK_REDUNDANT_PATH"],
                      "현재 연결과 우회 시험 자료를 먼저 확인하세요.", "스토리지 담당", "우회 경로 I/O 성공 여부와 양쪽 경로 오류 이력")), "PATH_DOWN"),
    ),
    "power": (
        Case("B 입력 상실과 서비스 지속 확인",
             "이중 전원 입력 중 B에서만 입력 상실 경보가 발생했습니다.",
             "A 정상 · B 입력 없음 · 업무 요청 20건 중 20건 성공",
             "업무 영향과 전원 이중화 경보를 분리해 접수했습니다.",
             "A/B 입력과 서비스 응답을 확인해 시설 담당에게 후속 점검을 인계",
             "서비스는 응답 중이며 전원 경로가 하나만 남았습니다.",
             (step("CHECK_POWER_INPUTS", "A/B 입력 확인", "두 전원 입력을 각각 확인했습니다.",
                   reading("A 입력", "정상", expected="정상"), reading("B 입력", "없음", expected="정상"),
                   error_code="PSU_REDUNDANCY_LOST"),
              step("CHECK_HOST_SERVICE", "호스트 서비스 확인", "같은 구간의 업무 요청 성공 건수를 확인했습니다.",
                   reading("업무 요청 성공", 20, unit="건", expected=20), reading("업무 요청", 20, unit="건")),
              handoff("전원 이중화 후속 점검 기록", ["CHECK_POWER_INPUTS", "CHECK_HOST_SERVICE"],
                      "전원 입력과 업무 응답을 먼저 확인하세요.", "시설 담당", "B 입력과 상위 분기, 남은 A 입력 상태")),
             "PSU_REDUNDANCY_LOST"),
        Case("전원 경보와 상위 분기 시간선 부족",
             "B 입력 경보와 시설 분기 알림이 비슷한 시간에 발생했지만 두 이벤트의 시각을 대조하지 못했습니다.",
             "A 정상 · B 입력 없음 · 상위 분기 이벤트 시각 미수집",
             "BMC와 시설 알림을 분리해 접수했습니다. 영향 범위와 분기 원인은 확인 중입니다.",
             "시설 담당에게 같은 시간대의 분기와 인접 장비 이벤트 요청",
             "가상 호스트 한 대에서 전원 이중화가 줄었으며 주변 장비 영향은 미확인입니다.",
             (step("CHECK_POWER_INPUTS", "A/B 입력 확인", "서버의 입력 상태를 확인했습니다.",
                   reading("A 입력", "정상", expected="정상"), reading("B 입력", "없음", expected="정상"),
                   error_code="PSU_REDUNDANCY_LOST"),
              step("CHECK_UPSTREAM_POWER", "상위 분기 이벤트 조회", "상위 분기 이벤트의 시각과 인접 장비 기록이 필요합니다.",
                   reading("상위 분기 이벤트 시각", None), reading("인접 장비 경보", None)),
              request("시설 분기 기록 요청", ["CHECK_POWER_INPUTS", "CHECK_UPSTREAM_POWER"],
                      "서버 입력과 분기 자료를 먼저 확인하세요.", "시설 담당", "같은 구간의 분기 이벤트 시각과 인접 랙 경보")), "PSU_REDUNDANCY_LOST"),
    ),
    "major": (
        Case("P1 복수 서비스 오류와 공통 시간선",
             "인증과 파일 서비스에서 같은 구간에 오류율이 증가했습니다.",
             "인증 오류율 12% · 파일 오류율 8% · 조회 서비스 0.5%",
             "서비스별 담당을 연결하고 첫 알림 시각을 확보했습니다. 영향 범위와 변화 이력을 대조해야 합니다.",
             "서비스 영향을 나눠 확인하고 지휘 담당에게 공통 시간선과 다음 갱신 시각 제공",
             "인증과 파일 서비스에 일부 요청 실패가 있습니다.",
             (step("CHECK_SERVICE_IMPACT", "서비스별 영향 확인", "같은 구간의 오류율을 서비스별 기준과 비교했습니다.",
                   reading("인증 오류율", 12, unit="%", maximum=1), reading("파일 오류율", 8, unit="%", maximum=1),
                   reading("조회 오류율", 0.5, unit="%", maximum=1), error_code="MULTI_SERVICE_ALERT"),
              step("CHECK_RECURRENCE", "경보와 변경 시각 비교", "교대 시작 전 발생한 경보와 최근 변경의 시각을 비교했습니다.",
                   reading("첫 인증 오류", "교대 시작 14분 전"), reading("첫 파일 오류", "교대 시작 12분 전"),
                   reading("최근 배포", "교대 시작 25분 전")),
              step("RECORD_SHARED_TIMELINE", "공통 시간선 기록", "영향 범위와 확인된 시각을 공통 시간선에 기록했습니다.",
                   reading("지휘 담당", "장애 지휘 담당"), reading("다음 갱신", "현재 교대 시작 후 1시간"),
                   after=["CHECK_SERVICE_IMPACT", "CHECK_RECURRENCE"], blocked="서비스별 지표와 시간선을 먼저 확인하세요.",
                   outcome="FOLLOWUP_RECORDED", requires_note=True, window="현재 교대")), "MULTI_SERVICE_ALERT"),
        Case("P1 서비스 영향 집계 중 일부 표본 미수집",
             "인증 오류는 계속되며 조회 서비스의 현재 오류율은 수집되지 않았습니다.",
             "인증 오류율 6% · 파일 오류율 0.7% · 조회 오류율 미수집",
             "인증과 파일 서비스 지표를 확보했습니다. 조회 서비스는 영향 판정을 보류했습니다.",
             "조회 서비스의 동일 구간 표본을 요청하고 전체 복구 발표는 보류",
             "인증 서비스에는 영향이 있으며 조회 서비스의 영향은 미확인입니다.",
             (step("CHECK_SERVICE_IMPACT", "서비스별 영향 확인", "관측된 영향과 아직 수집되지 않은 영역을 구분했습니다.",
                   reading("인증 오류율", 6, unit="%", maximum=1), reading("파일 오류율", 0.7, unit="%", maximum=1),
                   reading("조회 오류율", None, unit="%")),
              request("조회 서비스 지표 요청", ["CHECK_SERVICE_IMPACT"], "먼저 서비스별 영향과 빠진 표본을 확인하세요.",
                      "조회 서비스 담당", "같은 10분 구간의 요청 건수와 오류 건수"))),
    ),
    "recovery": (
        Case("잠정 복구 뒤 30분 관찰과 오류 재발",
             "오류율이 한때 기준 이내로 내려갔지만 이후 다시 증가했습니다.",
             "복구 직후 오류율 0.8% · 이후 간헐 재발 보고",
             "일시 회복을 기록하고 장기 안정 판정을 다음 교대에 넘겼습니다.",
             "30분 관찰 창의 오류율과 재발 횟수를 확인하고 감시 조건 인계",
             "일부 요청이 간헐적으로 실패하며 서비스 전체 중단은 관측되지 않았습니다.",
             (step("START_RECOVERY_OBSERVATION", "30분 복구 관찰 시작", "가상 관찰 창을 열었습니다. 이후 같은 시험의 재측정값을 확인하세요.",
                   reading("관찰 창", 30, unit="분"), outcome="OBSERVATION_STARTED", window="현재 교대"),
              step("COMPARE_RECOVERY_METRICS", "조치 전후 오류율 비교", "같은 서비스의 오류율을 복구 기준과 비교했습니다.",
                   reading("최대 오류율", 3.2, before=0.8, unit="%", maximum=1),
                   reading("실습 오류율 기준 이하", 1, unit="%"), error_code="INTERMITTENT_ERROR",
                   after=["START_RECOVERY_OBSERVATION"], blocked="먼저 30분 복구 관찰을 시작하세요.", window="가상 관찰 30분"),
              step("CHECK_RECURRENCE", "관찰 창 재발 확인", "관찰 창 내 재발 횟수를 확인했습니다.",
                   reading("재발 횟수", 2, unit="건", maximum=0), after=["START_RECOVERY_OBSERVATION"],
                   blocked="먼저 30분 복구 관찰을 시작하세요.", window="가상 관찰 30분"),
              handoff("잔여 위험 인계 기록", ["COMPARE_RECOVERY_METRICS", "CHECK_RECURRENCE"],
                      "관찰 창의 오류율과 재발 횟수를 먼저 확인하세요.", "서비스 운영 담당", "오류율, 재발 시각과 다음 30분 관찰")),
             "INTERMITTENT_ERROR"),
        Case("복구 후 특정 경로 지연과 대기열 자료 누락",
             "대부분의 요청은 회복했지만 한 스토리지 경로의 응답이 느립니다.",
             "잔여 경로 p95 1,600ms · 동일 구간 대기열 미수집",
             "남은 지연을 확인했으며 부하나 경로 중 어느 쪽에서 발생하는지는 확인 중입니다.",
             "같은 경로의 대기열과 경로별 시각 자료를 요청하고 전체 종료를 보류",
             "대부분 응답하지만 한 경로의 파일 저장에 지연이 남아 있습니다.",
             (step("MEASURE_STORAGE_LATENCY", "잔여 응답 시간·대기열 측정", "지연은 확인됐으며 대기열 데이터는 확보되지 않았습니다.",
                   reading("잔여 경로 p95", 1600, unit="ms", maximum=250), reading("대기열", None, unit="건", maximum=8),
                   error_code="STORAGE_LATENCY"),
              request("잔여 경로 지표 요청", ["MEASURE_STORAGE_LATENCY"], "잔여 응답 시간과 빠진 대기열 자료를 먼저 확인하세요.",
                      "스토리지 담당", "같은 10분 구간의 대기열과 경로별 p95")), "STORAGE_LATENCY"),
    ),
}


@dataclass(frozen=True)
class Sop:
    title: str
    section: str
    scope: str
    checks: str
    hold: str
    verify: str

    @property
    def text(self):
        return (
            f"# {self.title}\n\n가상 데이터센터 교육용 SOP입니다. 수치와 판정 기준은 이 실습에 적용합니다.\n\n"
            f"## 적용 범위\n\n{self.scope}\n\n## 점검과 판단 기준\n\n{self.checks}\n\n"
            f"## {self.section}\n\n{self.hold}\n\n## 복구 확인과 발신 인계\n\n{self.verify}\n"
        )


SOPS = {
    "boot": Sop(
        "POST 정지와 부팅 볼륨 점검 v1.1", "부팅 볼륨 자료가 없을 때 요청과 보류",
        "호스트가 초기화 화면에서 멈추거나 POST 완료 뒤에도 운영체제가 시작되지 않을 때 적용합니다. 콘솔 대상과 서비스 영향을 먼저 기록합니다.",
        "1. ‘POST 로그 확인’에서 마지막 코드와 대기 시간을 기록합니다. 120초를 넘겨 같은 코드에 머무르면 POST 정지로 분류합니다. 코드 0x15만으로 부품을 특정할 수 없습니다.\n"
        "2. ‘부팅 순서 확인’에서 첫 항목과 마지막 정상 설정을 대조합니다. 두 값이 같으면 설정 차이를 원인으로 볼 근거가 부족합니다. POST 정지가 계속되면 ‘POST 후속 점검 기록’에 서버 관리 담당과 재확인 조건을 입력합니다.",
        "POST가 완료됐으면 ‘논리 볼륨 확인’에서 OS 볼륨이 조회되는지 확인합니다. 볼륨 자료가 없을 때는 초기화와 설정 변경을 보류합니다. ‘부팅 볼륨 정보 요청’으로 배열 상태, 볼륨 목록과 호스트 매핑을 요청합니다.",
        "조치 후 POST 완료, OS 기동, 업무 서비스 응답을 각각 확인합니다. 미해결이면 콘솔 코드·시간, 확인한 부팅 항목 또는 누락된 볼륨 자료, 담당자와 다음 확인 시각을 인계합니다.",
    ),
    "memory": Sop(
        "ECC 교체 전후 비교와 프로세스 메모리 압박 대응 v1.1", "배치 메모리 자료가 없을 때 요청과 보류",
        "같은 메모리 슬롯에서 ECC 경보가 반복되거나, 작업 프로세스가 메모리 부족으로 재시작할 때 적용합니다. 슬롯 오류와 프로세스 지표를 각각 기록합니다.",
        "1. ‘ECC 카운터 비교’에서 같은 슬롯과 30분 구간의 증가량을 기록합니다. 이 실습의 정상 기준은 증가 0건입니다.\n"
        "2. A1 증가가 확인되면 ‘메모리 교체 조건 확인’에서 대상 슬롯, 가상 교체 승인과 서비스 이중화를 확인합니다. 세 조건을 확인한 뒤 ‘가상 메모리 교체’를 실행합니다.\n"
        "3. ‘프로세스 메모리 확인’에서 최대 사용률 85% 초과 또는 OOM 1건 이상이면 프로세스 압박을 조사합니다. 같은 구간의 ECC 증가량도 확인합니다.",
        "ECC 증가가 0건이고 프로세스 압박이 관측되면 부품 교체를 보류합니다. 배치 메모리 자료가 없을 때 ‘배치 메모리 자료 요청’으로 재시작 시각의 배치 목록, 사용량, 메모리 한도를 요청합니다.",
        "‘교체 후 ECC 재진단’에서 동일 슬롯의 30분 ECC 증가 0건과 서비스 시험 정상을 각각 확인합니다. 재발 또는 미수집 자료가 남으면 슬롯·관찰 구간 또는 OOM 시각, 담당자와 다음 확인 시각을 인계합니다.",
    ),
    "storage": Sop(
        "스토리지 응답 지연과 우회 경로 전환 v1.1", "우회 경로 시험 자료가 없을 때 요청과 보류",
        "파일 쓰기 지연이 발생하거나 스토리지 경로 이중화가 줄었을 때 적용합니다. 같은 파일 시험 대상과 동일한 10분 구간을 사용합니다.",
        "1. ‘응답 시간·대기열 측정’에서 p95와 대기열을 기록합니다. 이 실습의 회복 기준은 p95 250ms 이하, 대기열 8건 이하입니다.\n"
        "2. ‘우회 경로 시험’에서 우회 경로 연결과 파일 요청 성공을 모두 확인합니다. 전환 전 측정과 우회 시험을 완료한 뒤 ‘가상 경로 전환’을 실행합니다.",
        "활성 경로가 하나이고 우회 경로 시험 자료가 없을 때는 현재 경로를 유지합니다. ‘활성 스토리지 경로 확인’과 ‘우회 경로 시험’을 수행한 뒤 ‘스토리지 경로 자료 요청’으로 우회 I/O 결과와 오류 이력을 확보합니다.",
        "‘전환 후 응답 시간·대기열 재측정’에서 동일 대상이 두 기준을 충족했는지 확인합니다. 서비스 응답이 회복돼도 기존 경로 점검이 남으면 티켓을 열어 두고 전후 수치, 남은 위험, 담당자와 다음 확인 시각을 인계합니다.",
    ),
    "power": Sop(
        "A/B 전원 이중화 경보와 시설 인계 v1.1", "상위 분기 이벤트 자료가 없을 때 요청과 보류",
        "A/B 입력 중 하나가 상실되거나 상위 시설 분기 알림과 서버 경보의 관계를 확인해야 할 때 적용합니다.",
        "1. ‘A/B 입력 확인’에서 두 입력을 별도로 확인합니다. 두 입력 모두 정상이면 이중화가 확인됩니다. 한 입력만 정상이면 서비스를 유지하면서 남은 입력 상태를 관찰합니다.\n"
        "2. ‘호스트 서비스 확인’에서 20건 중 정상 응답 건수를 기록합니다. 이중화가 줄었더라도 업무 영향은 서비스 측정 결과로 판정합니다. ‘전원 이중화 후속 점검 기록’으로 시설 담당에게 확인할 입력을 전달합니다.",
        "‘상위 분기 이벤트 조회’에서 서버와 시설 알림의 시각을 비교합니다. 상위 분기 이벤트 자료가 없을 때는 시설 원인 판정을 보류하고 남아 있는 전원 경로를 유지합니다. ‘시설 분기 기록 요청’으로 동일 구간의 분기 및 인접 랙 기록을 요청합니다.",
        "시설 확인 후 A/B 입력, 이중화 상태, 서비스 응답을 다시 확인합니다. 단일 입력이 지속되면 정상 입력, 시설 회신 여부, 담당자와 다음 확인 시각을 인계합니다.",
    ),
    "major": Sop(
        "P1 서비스 영향과 공통 시간선 운영 v1.1", "서비스 영향 표본이 없을 때 요청과 보류",
        "P1 또는 두 개 이상의 서비스에서 동시에 오류가 증가할 때 적용합니다. 서비스별 담당을 확인하고 지휘 담당에게 갱신할 근거를 준비합니다.",
        "1. ‘서비스별 영향 확인’에서 같은 10분 동안 인증, 파일, 조회 오류율을 비교합니다. 이 실습의 서비스 기준은 오류율 1% 이하입니다. 영향과 미확인 범위를 따로 기록합니다.\n"
        "2. ‘경보와 변경 시각 비교’로 첫 경보와 최근 변경을 같은 시간대에 둡니다. 시각이 가깝더라도 추가 관측이 있어야 원인을 판단합니다. ‘공통 시간선 기록’에 사건 순서, 서비스별 지표와 담당을 남깁니다.",
        "서비스 영향 표본이 없을 때는 해당 서비스의 상태를 미확인으로 표시하고 전체 복구 발표를 보류합니다. ‘조회 서비스 지표 요청’으로 동일 구간의 요청 건수와 오류 건수를 요청합니다.",
        "각 서비스의 오류율이 기준 이내로 돌아왔는지 다음 검증 창에서 확인합니다. 발신 인계에 지휘 담당, 서비스별 영향, 빠진 표본과 다음 갱신 시각을 남깁니다.",
    ),
    "recovery": Sop(
        "잠정 복구 관찰과 잔여 위험 인계 v1.1", "잔여 경로 대기열 자료가 없을 때 요청과 보류",
        "오류가 일시적으로 줄었지만 재발 보고가 있거나, 복구 뒤 특정 경로에 지연이 남았을 때 적용합니다.",
        "1. ‘30분 복구 관찰 시작’ 후 ‘조치 전후 오류율 비교’와 ‘관찰 창 재발 확인’을 수행합니다. 동일 서비스에서 30분 최대 오류율 1% 이하와 재발 0건을 모두 충족해야 안정으로 판단합니다.\n"
        "2. 기준을 초과했으면 ‘잔여 위험 인계 기록’에 관찰 창과 재발 횟수, 다음 관찰 시작 시각을 남깁니다.",
        "‘잔여 응답 시간·대기열 측정’으로 대상 경로의 p95와 대기열을 확인합니다. 실습 기준은 p95 250ms 이하와 대기열 8건 이하입니다. 잔여 경로 대기열 자료가 없을 때는 원인·전체 종료를 보류하고 ‘잔여 경로 지표 요청’으로 같은 10분 자료를 요청합니다.",
        "같은 대상을 다시 측정해 기준과 비교합니다. 관찰 중 재발하거나 지표가 빠졌으면 확인 수치, 남은 위험, 담당자와 다음 확인 시각을 발신 인계에 기록합니다.",
    ),
}


def sop_key(key):
    return f"{key}-training-v1.1"


def scenario_row(key):
    *metadata, original = SCENARIOS[key]
    updated = [
        (*original[index][:3], case.title, case.symptom, case.diagnostic, case.performed, case.next_action)
        for index, case in enumerate(CASES[key])
    ]
    return (*metadata, [*updated, *original[len(updated):]])
