"""Synthetic fixture for the POST recovery exercise."""

from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from app.simulation.post_recovery import SCENARIO

KEY, VERSION = SCENARIO
TITLE = "[교육용] 유지보수 이후 서버 부팅 복구"
KST = ZoneInfo("Asia/Seoul")
START = datetime(2026, 11, 20, 8, tzinfo=KST)
PROFILE = "SIM-SERVER-GEN1"
PRIMARY_HOST = "compute-r03-s12"
NETWORK_HOST = "compute-r02-s05"
MEMORY_HOST = "compute-r01-s08"
BOOT_TICKET = "INC-BOOT-001"
NET_TICKET = "INC-NET-002"
MEM_TICKET = "INC-MEM-003"
APPROVED_SPEC = "SIM-MEM-D5-16G-4800-R1"
SOP_CODES = ("SOP-HW-001", "SOP-HW-002", "SOP-HW-003", "SOP-HW-004", "SOP-HW-005", "SOP-SAF-001")


def identifier(key):
    return uuid5(NAMESPACE_URL, f"polytech/simulation/{KEY}/{VERSION}/{key}")


SCENARIO_ID = identifier("scenario")


def shift_time(hour, minute=0):
    return START.replace(hour=hour, minute=minute)


def shift_slots():
    crews = [("A", "NIGHT", "BOT"), ("B", "DAY", "TRAINEE"), ("C", "NIGHT", "BOT")]
    length = timedelta(hours=12)
    for order, (crew, shift, actor) in enumerate(crews):
        yield {
            "id": identifier(f"shift/{order}"), "scenario_id": SCENARIO_ID, "slot_order": order,
            "crew_code": crew, "shift_type": shift, "actor_type": actor,
            "starts_at": START + (order - 1) * length, "ends_at": START + order * length,
        }


def dimm_spec(capacity_gib=16, rated_mt_s=4800, rank="1Rx8", timing="SIM-JEDEC-4800-A"):
    return {
        "type": "DDR5 ECC RDIMM", "capacity_gib": capacity_gib, "rated_mt_s": rated_mt_s,
        "rank": rank, "timing": timing,
    }


def slots():
    return [
        {"slot": f"{channel}{position}", "cpu": index // 4, "channel": channel, **dimm_spec()}
        for index, channel in enumerate("ABCDEFGH") for position in range(2)
    ]


def profile():
    return {
        "model": PROFILE, "board": "SIM-MB-GEN1", "rack_units": 2, "uefi": "SIM-UEFI 1.4.2",
        "bmc_firmware": "SIM-BMC 2.8.0", "cpu_sockets": 2, "physical_cores_per_socket": 24,
        "smt_threads_per_core": 2, "logical_cpus": 96,
        "memory": {
            "expected_gib": 256, "configured_mt_s": 4000, "slots": slots(), "approved_spec": APPROVED_SPEC,
            "timing_aliases": {"4800-A": "SIM-JEDEC-4800-A"},
            "population": "채널당 슬롯 0 우선, CPU 간 대칭 구성",
            "channel_match": ["type", "capacity_gib", "rated_mt_s", "rank", "timing"],
        },
        "storage": {"disks": 2, "ssd_gb": 480, "raid": "RAID1", "os": "Ubuntu Server 24.04 LTS"},
        "network": {"service_ports": 2, "service_port_gbe": 25, "bond_mode": "active-backup", "bmc_gbe": 1},
        "power": {"supplies": 2, "watts_per_supply": 1100, "redundancy": "1+1", "feeds": ["A", "B"],
                  "example_load_watts": 420},
        "post": {"standard_seconds": [90, 120], "after_dimm_change_observation_seconds": 300},
    }


def private_content():
    cached_modules = {row["slot"]: f"MEM-{80 + index:05}" for index, row in enumerate(slots())}
    current_modules = {**cached_modules, "A1": "MEM-00421"}
    return {
        "host_key": PRIMARY_HOST,
        "fault": {"cpu": 0, "channel": "A", "slot": "A1", "part_id": current_modules["A1"],
                  "post_code": "0x51", "classification": "POST_SPD_READ_FAILURE", "cause": "DIMM_A1_DEFECTIVE",
                  "persists_after_reseat": True, "other_components_healthy": True},
        "cached_module_ids": cached_modules, "installed_module_ids": current_modules,
        "first_power_on_at": shift_time(6, 50).isoformat(),
        "spare_dimms": [
            {"id": f"MEM-{501 + index:05}", "available": True, **spec}
            for index, spec in enumerate([
                dimm_spec(), dimm_spec(capacity_gib=32), dimm_spec(rated_mt_s=5600, timing="SIM-JEDEC-5600-B"),
                dimm_spec(rank="2Rx8"), dimm_spec(timing="SIM-JEDEC-4800-B"),
            ])
        ],
        "approved_spare_ids": ["MEM-00501"],
    }


def configuration():
    return {
        "synthetic": True, "scenario_sops_only": True, "same_host_history_only": True,
        "evaluation_rule_version": "post-recovery-1.0",
        "incoming_report": {
            "summary": "2026-11-20 07:50 KST · A 야간조 Bot 인계. 대체 호스트가 요청을 처리 중이며 "
                       "고객 요청 실패는 보고되지 않았습니다. compute-r03-s12의 운영 복귀는 보류합니다. "
                       "콘솔과 이벤트 기록을 보존했고 추가 변경은 하지 않았습니다. "
                       "추가 작업 전 승인과 안전 조건을 확인하세요. 서비스 NIC 오류는 조사 중이며 "
                       "compute-r01-s08 메모리 교체는 검증 완료했습니다.",
            "ticket_templates": [BOOT_TICKET, NET_TICKET, MEM_TICKET],
        },
        "work_approval": {
            "id": "APR-POST-001", "ticket_key": BOOT_TICKET, "host_key": PRIMARY_HOST,
            "asset": "SIM-SRV-00312", "granted_at": shift_time(7, 40).isoformat(), "approved_by": "DCO Hardware",
            "scope": ["DIMM 점검", "재장착", "조건부 승인 부품 교체"],
            "conditions": ["대상과 서비스 영향 확인", "승인된 전원 및 ESD 안전 조건 충족",
                           "재장착 후 새 POST 및 SEL로 동일 장애 지속 확인", "승인 부품의 호환성 확인"],
            "synthetic": True,
        },
        "post_recovery_truth": private_content(),
    }


def hosts():
    for key, rack, position, kind, health in [
        (PRIMARY_HOST, 3, 12, "memory", "degraded"),
        (NETWORK_HOST, 2, 5, "network", "degraded"),
        (MEMORY_HOST, 1, 8, "memory", "healthy"),
    ]:
        asset = f"SIM-SRV-{rack:03}{position:02}"
        state = {
            "synthetic": True, "site": "SIM-DC01", "region": "SIM-KR", "cluster": "COMPUTE-01",
            "asset": asset, "rack": f"SRV-R{rack:02}", "asset_kind": kind,
            "server_profile": PROFILE, "health": health, "error_code": None,
        }
        if key == PRIMARY_HOST:
            state.update({
                "profile": profile(), "system_power": "ON", "service_rotation": "OOS",
                "bmc_reachable": True, "console": "초기화 화면에서 진행 정지", "os_reachable": False,
                "service_address": f"10.10.{rack}.{position}/24", "service_gateway": f"10.10.{rack}.1",
                "bmc_address": f"10.20.{rack}.{position}/24", "bmc_gateway": f"10.20.{rack}.1",
            })
        yield {"id": identifier(key), "scenario_id": SCENARIO_ID, "host_key": key,
               "hostname": key, "aliases": [asset], "initial_state": state}


def observation(at, text):
    return {"at": at.isoformat(), "crew": "A조 Bot", "observation": text}


def ticket_templates(sop_ids):
    tickets = [
        (BOOT_TICKET, PRIMARY_HOST, shift_time(6, 55), {
            "title": "유지보수 이후 서버 부팅 실패", "service": "DCO Hardware", "status": "in_progress", "severity": "P2",
            "description": "Maintenance Validation에서 감지. 하드웨어 유지보수 이후 부팅 실패. "
                           "전원 ON, BMC 접근 가능, 콘솔은 초기화 화면에서 정지, OS 접속 불가.",
            "impact": "대상 호스트 운영 제외. 대체 호스트가 요청을 처리 중이며 고객 요청 실패는 보고되지 않음. "
                      "가용 컴퓨팅 자원 감소.",
            "next_action": "부팅 단계와 최근 유지보수 이력을 대조하여 추가 진단.",
            "sop_refs": [str(sop_ids[code]) for code in SOP_CODES],
            "observed_history": [
                observation(shift_time(7, 10), "BMC 접속과 콘솔 정지를 확인하고 콘솔 및 이벤트 기록을 보존했습니다."),
                observation(shift_time(7, 50), "추가 변경과 운영 복귀를 보류하고 다음 교대에 인계했습니다."),
            ],
        }),
        (NET_TICKET, NETWORK_HOST, shift_time(7, 40), {
            "title": "서비스 NIC 오류 증가", "service": "network", "status": "open", "severity": "P3",
            "description": "07:30–07:40 KST 서비스 NIC 로컬 CRC +130건. 상대편 포트 표본은 아직 미확보.",
            "impact": "서비스 영향 확인 중. 고객 요청 실패는 보고되지 않음.",
            "next_action": "같은 관측 구간의 양단 포트 카운터와 서비스 영향을 확인. 미해결 시 누락 지표와 후속 조치를 인계.",
        }),
        (MEM_TICKET, MEMORY_HOST, shift_time(4, 25), {
            "title": "이전 근무조 DIMM 교체 및 정상 검증", "service": "DCO Hardware",
            "status": "resolved", "severity": "P3",
            "description": "이전 A 야간조가 승인된 DIMM 교체 및 정상 검증을 완료한 참고 티켓.",
            "resolution": "교체 후 POST 완료, 예상 메모리 인식, 새 관련 SEL 오류 없음, OS 기동 확인.",
            "resolved_at": shift_time(5, 15).isoformat(),
            "observed_history": [
                observation(shift_time(5), "승인 범위와 안전 조건을 확인한 후 DIMM 교체를 완료했습니다."),
                observation(shift_time(5, 15), "POST, 메모리 인식, 신규 SEL 및 OS를 검증하고 해결했습니다."),
            ],
        }),
    ]
    for key, host, detected, fields in tickets:
        fields["description"] = f"[교육용] {key} · {host}\n{fields['description']}"
        yield {"id": identifier(key), "scenario_id": SCENARIO_ID, "scenario_host_id": identifier(host),
               "template_key": key, "initial_ticket": fields, "detected_at": detected, "origin": "CARRYOVER"}


def host_history():
    for key, at, title, resolution in [
        ("WO-MEM-081", shift_time(6, 40), "반복 ECC에 따른 DIMM 교체 작업",
         "05:50 승인 및 서비스 제외, 06:10 종료·격리. 06:40 A1 MEM-00081을 승인 사양 "
         "SIM-MEM-D5-16G-4800-R1의 MEM-00421로 교체했습니다. 라벨과 승인 목록 대조, 안전 확인 및 "
         "물리 교체를 완료했습니다. 06:50 전원 인가, 06:55 POST 실패, 07:10 BMC 확인 및 기록 보존. "
         "OS 검증은 수행하지 않았으며 07:50 후속 진단을 인계했습니다."),
        ("HIST-ECC-081", shift_time(5) - timedelta(days=3), "A1 정정 가능 ECC 경보",
         "A1 MEM-00081에서 30분간 정정 가능 ECC 오류가 24건 증가했고 경보가 반복됐습니다. "
         "후속 유지보수 요청에 기록했습니다."),
        ("HIST-UEFI-142", shift_time(10) - timedelta(days=14), "UEFI 1.4.2 업데이트",
         "SIM-UEFI 1.4.2 업데이트 후 POST 및 OS 부팅 정상 확인."),
        ("HIST-PM-030", shift_time(10) - timedelta(days=30), "서버 정기 점검",
         "정기 점검 시 POST, 하드웨어 인벤토리 및 OS 정상 확인. A0의 등록 부품은 MEM-00080."),
    ]:
        yield {"id": identifier(key), "scenario_id": SCENARIO_ID, "scenario_host_id": identifier(PRIMARY_HOST),
               "incident_key": key, "occurred_at": at, "title": title, "resolution": resolution,
               "error_code": None, "approved": True}
