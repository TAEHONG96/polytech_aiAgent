"""Synthetic boot records and public observations for POST recovery v1.0."""
from datetime import datetime, timedelta

POST = "CHECK_POST_LOG"
SEL = "CHECK_BMC_SEL"
INVENTORY = "CHECK_HARDWARE_INVENTORY"
VERIFY_POST = "VERIFY_POST"
VERIFY_HARDWARE = "VERIFY_HARDWARE"
VERIFY_OS = "VERIFY_OS"
VERIFICATION_OBSERVATIONS = frozenset({POST, SEL, INVENTORY, VERIFY_POST, VERIFY_HARDWARE, VERIFY_OS})
BMC_OBSERVATIONS = frozenset({POST, SEL, INVENTORY})
EVALUATION_AUDIT = "_post_evaluation"
SPEC_FIELDS = ("type", "capacity_gib", "rated_mt_s", "rank", "timing")

POST_START = (
    (0, None, "System power on"),
    (1, "0x10", "PEI Core started"),
    (3, "0x11", "Pre-memory CPU initialization"),
    (5, "0x15", "Pre-memory chipset initialization"),
)
POST_SUCCESS = (
    (12, "0x2C", "Memory presence detection"),
    (15, "0x2D", "Memory timing configuration"),
    (18, "0x2E", "Memory configuration"),
    (20, None, "Memory training started"),
    (151, "0x31", "Memory installed"),
    (154, None, "Detected memory: {capacity} GiB"),
    (158, "0x60", "DXE Core started"),
    (172, "0x90", "Boot Device Selection started"),
    (175, None, "Boot volume detected"),
    (178, None, "POST completed"),
    (181, None, "OS bootloader started"),
)


def public_event_details(details: dict) -> dict:
    public = {key: value for key, value in details.items() if key != EVALUATION_AUDIT}
    if isinstance(recovery := public.get("post_recovery"), dict):
        fields = ("verification", "scope", "symptom_evidence", "physical_work", "work_record")
        public["post_recovery"] = {field: recovery[field] for field in fields if field in recovery}
    return public


def reading(label: str, value: str | int | None, **metadata) -> dict:
    return {"label": label, "value": value, **metadata}


def specs(part: dict) -> dict:
    return {field: part[field] for field in SPEC_FIELDS}


def inventory(profile: dict, installed: dict, parts: dict) -> dict:
    memory = profile["memory"]
    modules = [
        {**{key: position[key] for key in ("slot", "cpu", "channel")},
         "part_id": installed[position["slot"]], **specs(parts[installed[position["slot"]]]),
         "configured_mt_s": memory["configured_mt_s"], "spd": "PASS", "training": "PASS"}
        for position in memory["slots"] if position["slot"] in installed
    ]
    return {
        "cpu_sockets": profile["cpu_sockets"],
        "physical_cores": profile["cpu_sockets"] * profile["physical_cores_per_socket"],
        "dimm_count": len(modules), "capacity_gib": sum(module["capacity_gib"] for module in modules),
        "capacity_by_cpu": [
            sum(module["capacity_gib"] for module in modules if module["cpu"] == cpu)
            for cpu in range(profile["cpu_sockets"])
        ],
        "slots": modules,
    }


def first_inventory(profile: dict, truth: dict, parts: dict) -> dict:
    first_power = datetime.fromisoformat(truth["first_power_on_at"])
    return {**inventory(profile, truth["cached_module_ids"], parts),
            "captured_at": (first_power - timedelta(minutes=10)).isoformat(),
            "boot_session_id": None}


def start_boot(hardware: dict, generation: int, profile: dict, truth: dict) -> dict:
    previous = hardware["boots"]
    initial = generation == 0
    work_changed = bool(previous and previous[-1]["work_revision"] != hardware["work_revision"])
    boot_id = f"BOOT-{generation + 1:03d}"
    fault = truth["fault"]
    failure = fault["part_id"] in hardware["installed"].values() and (
        fault["part_id"] not in hardware["reseats"] or fault["persists_after_reseat"]
    )
    current = None if failure else inventory(profile, hardware["installed"], hardware["parts"])
    spd_at, error_at = (8, 12) if initial else (9, 14)
    window = profile["post"]["after_dimm_change_observation_seconds"]
    post_rows = (*POST_START, (spd_at, "0x2B", "Reading memory SPD data"))
    if failure:
        post_rows += ((error_at, fault["post_code"], "Memory SPD read failure"),
                      (window, fault["post_code"], "No further POST progress observed"))
    else:
        if not work_changed:
            # Same configuration uses the normal training profile on later boots.
            post_rows += tuple((elapsed - 70 if elapsed >= 151 else elapsed, code, message)
                               for elapsed, code, message in POST_SUCCESS)
        else:
            post_rows += POST_SUCCESS

    first_power = datetime.fromisoformat(truth["first_power_on_at"]) if initial else None
    post_logs = [
        {"entry_id": f"{boot_id}-{index:03d}", "boot_session_id": boot_id, "elapsed_sec": elapsed,
         **({"timestamp": (first_power + timedelta(seconds=elapsed)).isoformat()} if initial else {}),
         "severity": "ERROR" if failure and elapsed >= error_at else "INFO", "code": code,
         "message": message.format(capacity=current["capacity_gib"]) if not failure else message,
         **({"source": "OBSERVER"} if elapsed == window and failure else {})}
        for index, (elapsed, code, message) in enumerate(post_rows, 1)
    ]

    first_sel = 0x3E if initial else int(previous[-1]["sel_logs"][-1]["entry_id"], 16) + 1
    sel_logs = []
    if initial:
        for at, sensor, severity, message in (
            ((first_power - timedelta(days=3)).replace(hour=5), f"Memory/{fault['slot']}", "WARN",
             "Correctable ECC threshold exceeded"),
            (first_power.replace(hour=6, minute=10), "System Power", "INFO", "System power off"),
            (first_power.replace(hour=6, minute=10, second=12), "Power Supply", "WARN", "PSU A input lost"),
        ):
            sel_logs.append({"entry_id": f"{first_sel + len(sel_logs):04X}", "boot_session_id": None,
                             "timestamp": at.isoformat(), "sensor": sensor, "severity": severity,
                             "code": None, "message": message})
    sel_rows = [(0, "System Power", "INFO", "System power on")]
    if failure:
        slot = next(slot for slot, part in hardware["installed"].items() if part == fault["part_id"])
        sel_rows.extend(((error_at, f"Memory/{slot}", "CRITICAL", "SPD communication failure"),
                         (error_at + 1, "System Firmware", "CRITICAL", "Memory initialization failed")))
    else:
        sel_rows.extend(((151 if work_changed else 81, "System Firmware", "INFO", "Memory initialization completed"),
                         (178 if work_changed else 108, "System Firmware", "INFO", "POST completed")))
    for elapsed, sensor, severity, message in sel_rows:
        sel_logs.append({"entry_id": f"{first_sel + len(sel_logs):04X}", "boot_session_id": boot_id,
                         "elapsed_sec": elapsed,
                         **({"timestamp": (first_power + timedelta(seconds=elapsed)).isoformat()} if initial else {}),
                         "sensor": sensor, "severity": severity, "code": None, "message": message})

    return {
        "id": boot_id, "power_generation": generation, "revision": hardware["revision"],
        "work_revision": hardware["work_revision"], "post_status": "FAIL" if failure else "PASS",
        "os_status": "NOT_STARTED" if failure else "BOOTLOADER_STARTED",
        "evidence": {}, "post_logs": post_logs, "sel_logs": sel_logs, "inventory": current,
        "post_seconds": None if failure else post_rows[-2][0],
    }


def relevant_errors(entries: list[dict]) -> list[dict]:
    return [entry for entry in entries if entry["severity"] in {"ERROR", "CRITICAL"}
            and (entry["sensor"].startswith("Memory/") or entry["sensor"] == "System Firmware")]


def post_timing(hardware: dict, profile: dict) -> tuple[bool, int]:
    boots = hardware["boots"]
    current = boots[-1]
    changed = len(boots) == 1 or current["work_revision"] != boots[-2]["work_revision"]
    post = profile["post"]
    return changed, post["after_dimm_change_observation_seconds"] if changed else post["standard_seconds"][1]


def os_observation(hostname: str, boot: dict | None, profile: dict, *, service_address: str,
                   components_healthy: bool) -> dict:
    bootloader_ready = bool(boot and boot["post_status"] == "PASS" and boot["os_status"] == "BOOTLOADER_STARTED")
    # A bootloader can start before the OS volume and supporting devices are usable.
    completed = (bootloader_ready and components_healthy and bool(profile["storage"]["os"])
                 and any(entry["message"] == "Boot volume detected" for entry in boot["post_logs"]))
    reachable = bool(completed and service_address and profile["network"]["service_ports"] > 0)
    os_boot = ("Completed" if completed else "Incomplete" if bootloader_ready else "Not Started") if boot else None
    os_result = {
        "hostname": hostname, "os_boot": os_boot, "ssh_connectivity": "Reachable" if reachable else "Unreachable",
        "system_state": "Running" if completed else None, "new_relevant_kernel_errors": 0 if completed else None,
        "status": "PASS" if reachable else "FAIL",
    }
    return {
        "source": "SYNTHETIC_OS", "evidence_id": "EV-15", "boot_session_id": boot["id"] if boot else None,
        "diagnostic_status": "NO_ISSUE" if reachable else "ISSUE_FOUND", "os_verification": os_result,
        "observations": [
            reading("Hostname", os_result["hostname"]), reading("OS Boot", os_result["os_boot"]),
            reading("SSH Connectivity", os_result["ssh_connectivity"]), reading("System State", os_result["system_state"]),
            reading("신규 관련 커널 오류", os_result["new_relevant_kernel_errors"], unit="건"),
            reading("OS 통합 검증", os_result["status"]),
        ],
    }


def observation(code: str, hardware: dict, profile: dict, online: bool) -> dict:
    boot = hardware["boots"][-1]
    failed = boot["post_status"] == "FAIL"
    initial = boot["power_generation"] == 0
    if code == POST:
        evidence_id = ("EV-02" if initial else "EV-08") if failed else "EV-12"
        logs = boot["post_logs"]
        reads = [reading("POST", boot["post_status"]),
                 reading("부팅 장치 선택", "미도달" if failed else "도달"),
                 reading("OS 부팅 단계", "시작하지 않음" if failed else "부트로더 시작")]
        if failed:
            window = logs[-1]["elapsed_sec"]
            reads.extend([reading("관찰 구간", window, unit="초"),
                          reading("마지막 코드 유지", window - logs[-2]["elapsed_sec"], unit="초")])
        else:
            reads.append(reading("POST 완료", boot["post_seconds"], unit="초"))
        changed, limit = post_timing(hardware, profile)
        reads.append(reading("DIMM 작업 후 최대 관찰 기준" if changed else "일반 재부팅 예상 범위",
                             limit if changed else f"{profile['post']['standard_seconds'][0]}~{limit}", unit="초"))
        result = {"source": "UEFI_CONSOLE", "logs": logs, "observations": reads,
                  "error_code": logs[-2]["code"] if failed else None,
                  "diagnostic_status": "ISSUE_FOUND" if failed else "NO_ISSUE"}
    elif code == SEL:
        evidence_id = ("EV-03" if initial else "EV-09") if failed else "EV-14"
        prior = [entry for earlier in hardware["boots"][:-1] for entry in earlier["sel_logs"]]
        current = relevant_errors(boot["sel_logs"])
        reads = [reading("현재 부팅 관련 신규 오류", len(current), unit="건"),
                 reading("이전 부팅 관련 오류", len(relevant_errors(prior)), unit="건")]
        reads.extend(reading("현재 부팅 SEL", entry["message"], target=entry["sensor"]) for entry in current)
        result = {"source": "BMC_SEL", "logs": [*prior, *boot["sel_logs"]], "observations": reads,
                  "diagnostic_status": "ISSUE_FOUND" if current else "NO_ISSUE"}
    else:
        current = {"boot_session_id": boot["id"], **boot["inventory"]} if online and boot["inventory"] else None
        previous = next((entry for entry in reversed(hardware["boots"][:-1] if current else hardware["boots"])
                         if entry["inventory"] is not None), None)
        cache = ({"boot_session_id": previous["id"], **previous["inventory"]}
                 if previous else hardware["first_inventory"])
        evidence_id = "EV-13" if current else "EV-04"
        reads = [
            reading("현재 감지 DIMM", current["dimm_count"] if current else None, unit="개"),
            reading("현재 감지 용량", current["capacity_gib"] if current else None, unit=" GiB"),
            reading("예상 DIMM", len(profile["memory"]["slots"]), unit="개"),
            reading("예상 용량", profile["memory"]["expected_gib"], unit=" GiB"),
        ]
        if online and failed and SEL in boot["evidence"]:
            reads.extend(reading("확보한 현재 부팅 SEL", entry["message"], target=entry["sensor"])
                         for entry in relevant_errors(boot["sel_logs"]) if entry["sensor"].startswith("Memory/"))
        if current:
            reads.extend([reading("CPU 소켓", current["cpu_sockets"]),
                          reading("물리 코어", current["physical_cores"]),
                          *[reading(f"CPU{cpu} 용량", size, unit=" GiB")
                            for cpu, size in enumerate(current["capacity_by_cpu"])]])
        result = {"source": "BMC_INVENTORY", "observations": reads,
                  "inventory": {"current": current, "last_successful": cache},
                  "diagnostic_status": "NO_ISSUE" if current else "INCONCLUSIVE"}
    return {**result, "evidence_id": evidence_id, "boot_session_id": boot["id"]}
