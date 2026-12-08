"""Build virtual actions from the readings and prerequisites of a published case."""

from app.simulation.corpus_actions import change, inspect

GUIDED_VERSION = "1.1"
GUIDED_RULE_VERSION = "guided-training-1"
GUIDED_SCENARIOS = frozenset(f"synthetic-ops-{key}" for key in ("boot", "memory", "storage", "power", "major", "recovery"))


def checked_readings(readings: list[dict]) -> tuple[bool, list[str]]:
    outside_limit = False
    missing = []
    for reading in readings:
        value = reading["value"]
        if value is None:
            missing.append(reading["label"])
            continue
        outside_limit |= ("maximum" in reading and value > reading["maximum"]) or (
            "expected" in reading and value != reading["expected"]
        )
    return outside_limit, missing


def guided_options(case: dict) -> dict:
    result = {}
    for step in case["steps"]:
        code = step["code"]
        requires = {f"guided_done_{prior}": True for prior in step.get("after", ())}
        requires.update({f"guided_normal_{prior}": True for prior in step.get("after_normal", ())})
        requires.update({f"guided_issue_{prior}": True for prior in step.get("after_issue", ())})
        readings = step["readings"]
        observations = [
            {"window": step.get("window", case["window"]), **{key: value for key, value in reading.items()
                                        if key in ("label", "value", "unit", "target", "before")}}
            for reading in readings
        ]
        rule = {
            "requires": requires, "blocked": step.get("blocked", ""), "observations": observations,
            "set": {f"guided_done_{code}": True, **step.get("set", {})},
        }
        if "outcome" in step:
            result[code] = change(step["label"], step["message"], outcome=step["outcome"],
                                  requires_note=step.get("requires_note", False), **rule)
            continue
        issue, missing = checked_readings(readings)
        has_criteria = any("maximum" in reading or "expected" in reading for reading in readings)
        normal = has_criteria and not issue and not missing
        rule["set"].update({f"guided_normal_{code}": normal, f"guided_issue_{code}": issue})
        if normal:
            rule["set"].update(step.get("on_normal", {}))
        if issue:
            rule["error_code"] = step.get("error_code")
        status = "ISSUE_FOUND" if issue else "NO_ISSUE" if normal else "INCONCLUSIVE"
        result[code] = inspect(step["label"], step["message"], diagnostic_status=status,
                               outcome="MISSING_DATA" if missing else "MEASURED",
                               unconfirmed=[*missing, *step.get("unconfirmed", ())], **rule)
    return result
