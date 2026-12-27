"""Data model and validators for web-test artifacts: test plan, case results, bug reports.

A validator returns a list of "path: message" strings; an empty list means the artifact
is valid. Standard library only, so nothing has to be installed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SCHEMA_VERSION = 1

# How the request describes the work. Drives which test-design techniques apply.
INPUT_TYPES = ("url", "test_case", "requirements", "bug_report", "checklist")

PRIORITIES = ("P0", "P1", "P2", "P3")  # P0: critical path, P3: nice to have
STATUSES = ("passed", "failed", "blocked", "skipped")
SEVERITIES = ("critical", "major", "minor", "trivial")

CASE_TYPES = (
    "functional", "ui", "usability", "security", "performance", "compatibility", "accessibility",
)
BUG_TYPES = (
    "functional", "ui", "usability", "data", "security", "performance", "compatibility",
    "accessibility", "other",
)

# Test-design techniques. Keep in sync with references/test-design.md.
TECHNIQUES = (
    "smoke", "use_case", "equivalence_partitioning", "boundary_value", "decision_table",
    "state_transition", "pairwise", "error_guessing", "exploratory", "risk_based", "crud",
    "regression", "ui_usability", "accessibility", "security", "performance", "compatibility",
)

CASE_ID = re.compile(r"^TC-\d{3}$")
BUG_ID = re.compile(r"^B-\d{3}$")


def _non_empty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _str_list(value) -> bool:
    return isinstance(value, list) and all(_non_empty_str(item) for item in value)


def _check(obj, key, ok, what, errors, path, required=True) -> None:
    """Append one error when `key` is missing (if required) or its value fails `ok`."""
    if key not in obj or obj[key] is None:
        if required:
            errors.append(f"{path}.{key}: is required ({what})")
        return
    if not ok(obj[key]):
        errors.append(f"{path}.{key}: must be {what}")


def _check_enum(obj, key, allowed, errors, path, required=True) -> None:
    _check(
        obj, key, lambda value: value in allowed, f"one of {', '.join(allowed)}",
        errors, path, required,
    )


def validate_case(case, path="case") -> list[str]:
    if not isinstance(case, dict):
        return [f"{path}: must be a JSON object"]
    errors = []
    _check(
        case, "id", lambda v: isinstance(v, str) and CASE_ID.match(v),
        'an id like "TC-001"', errors, path,
    )
    _check(case, "title", _non_empty_str, "a non-empty string naming what is verified", errors, path)
    _check_enum(case, "priority", PRIORITIES, errors, path)
    _check(
        case, "technique",
        lambda v: _str_list(v) and all(t in TECHNIQUES for t in v),
        f"a non-empty list of techniques: {', '.join(TECHNIQUES)}",
        errors, path,
    )
    _check_enum(case, "type", CASE_TYPES, errors, path, required=False)
    _check(
        case, "source", _non_empty_str,
        "a non-empty string naming where the case came from",
        errors, path, required=False,
    )
    _check(
        case, "requirement_id", _non_empty_str,
        "a non-empty string such as REQ-12 or BUG-45",
        errors, path, required=False,
    )
    _check(case, "preconditions", _str_list, "a list of strings", errors, path, required=False)
    _check(
        case, "data", lambda v: isinstance(v, dict), "a JSON object with the test data",
        errors, path, required=False,
    )
    _check(
        case, "steps",
        lambda v: isinstance(v, list) and len(v) > 0 and all(isinstance(s, dict) for s in v),
        "a non-empty list of {action, expected?} objects", errors, path,
    )
    steps = case.get("steps")
    for index, step in enumerate(steps if isinstance(steps, list) else []):
        _check(
            step, "action", _non_empty_str, "a non-empty string with one user action",
            errors, f"{path}.steps[{index}]",
        )
        _check(
            step, "expected", _non_empty_str,
            "a non-empty string with the observable state after the action",
            errors, f"{path}.steps[{index}]", required=False,
        )
    _check(
        case, "expected", _non_empty_str,
        "a non-empty string: the observable end state that counts as a pass",
        errors, path,
    )
    return errors


def validate_plan(plan) -> list[str]:
    if not isinstance(plan, dict):
        return ["plan: must be a JSON object"]
    errors = []
    _check(plan, "title", _non_empty_str, "a non-empty string", errors, "plan")
    _check(plan, "url", _non_empty_str, "the address of the site under test", errors, "plan")
    _check_enum(plan, "input_type", INPUT_TYPES, errors, "plan")
    _check(
        plan, "scope", lambda v: isinstance(v, dict), "a JSON object with in/out lists",
        errors, "plan", required=False,
    )
    _check(plan, "assumptions", _str_list, "a list of strings", errors, "plan", required=False)
    _check(plan, "environment", lambda v: isinstance(v, dict), "a JSON object", errors, "plan", required=False)
    _check(
        plan, "ignore_hosts", _str_list,
        "a list of non-empty host strings",
        errors, "plan", required=False,
    )
    _check(
        plan, "ignore_console_patterns", _str_list,
        "a list of non-empty regex/substring patterns",
        errors, "plan", required=False,
    )
    _check(
        plan, "cases", lambda v: isinstance(v, list) and len(v) > 0,
        "a non-empty list of test cases", errors, "plan",
    )
    cases = plan.get("cases")
    cases = cases if isinstance(cases, list) else []
    for index, case in enumerate(cases):
        errors += validate_case(case, f"plan.cases[{index}]")
    ids = [case["id"] for case in cases if isinstance(case, dict) and isinstance(case.get("id"), str)]
    for duplicate in sorted({case_id for case_id in ids if ids.count(case_id) > 1}):
        errors.append(f"plan.cases: duplicate id {duplicate}")
    design = plan.get("design")
    described = {
        entry.get("technique") for entry in design if isinstance(entry, dict)
    } if isinstance(design, list) else set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict) or not isinstance(case.get("technique"), list):
            continue
        for technique in case["technique"]:
            if technique not in described:
                errors.append(f"plan.cases[{index}].technique: {technique} is not described in plan.design")
    errors += _validate_design(plan.get("design"), set(ids))
    return errors


def _validate_design(design, case_ids, path="plan.design") -> list[str]:
    """`design` maps each applied technique to what it was applied to and the cases it produced."""
    if design is None:
        return [f"{path}: is required (a non-empty list of technique applications — see references/test-design.md)"]
    if not isinstance(design, list) or not design:
        return [f"{path}: must be a non-empty list of technique applications"]
    errors = []
    for index, entry in enumerate(design):
        where = f"{path}[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{where}: must be a JSON object")
            continue
        _check_enum(entry, "technique", TECHNIQUES, errors, where)
        _check(entry, "applied_to", _non_empty_str, "a non-empty string naming the feature or field", errors, where)
        _check(entry, "cases", _str_list, "a list of case ids", errors, where)
        for case_id in entry.get("cases") if isinstance(entry.get("cases"), list) else []:
            if case_id not in case_ids:
                errors.append(f"{where}.cases: unknown case {case_id}")
    return errors


def validate_result(result) -> list[str]:
    if not isinstance(result, dict):
        return ["result: must be a JSON object"]
    errors = []
    _check(
        result, "case_id", lambda v: isinstance(v, str) and CASE_ID.match(v),
        'a case id like "TC-001"', errors, "result",
    )
    _check_enum(result, "status", STATUSES, errors, "result")
    status = result.get("status")
    if status == "failed":
        _check(
            result, "actual", _non_empty_str, "a non-empty string with what was observed instead",
            errors, "result",
        )
        _check(
            result, "bug_ids", lambda v: _str_list(v) and len(v) > 0,
            "a non-empty list of linked bug ids", errors, "result",
        )
    if status == "blocked" and not (_non_empty_str(result.get("actual")) or _non_empty_str(result.get("note"))):
        errors.append("result: a blocked case needs `actual` or `note` with the reason")
    _check(result, "evidence", _str_list, "a list of file paths", errors, "result", required=False)
    _check(result, "note", _non_empty_str, "a non-empty string", errors, "result", required=False)
    return errors


def validate_bug(bug) -> list[str]:
    if not isinstance(bug, dict):
        return ["bug: must be a JSON object"]
    errors = []
    _check(bug, "id", lambda v: isinstance(v, str) and BUG_ID.match(v), 'an id like "B-001"', errors, "bug")
    _check(bug, "title", _non_empty_str, "a non-empty string: what and where is broken", errors, "bug")
    _check_enum(bug, "severity", SEVERITIES, errors, "bug")
    _check_enum(bug, "priority", PRIORITIES, errors, "bug")
    _check_enum(bug, "type", BUG_TYPES, errors, "bug")
    _check(
        bug, "steps", lambda v: _str_list(v) and len(v) > 0,
        "a non-empty list of reproduction steps", errors, "bug",
    )
    _check(bug, "expected", _non_empty_str, "a non-empty string", errors, "bug")
    _check(bug, "actual", _non_empty_str, "a non-empty string", errors, "bug")
    _check(
        bug, "case_id", lambda v: isinstance(v, str) and CASE_ID.match(v),
        'a case id like "TC-001"', errors, "bug", required=False,
    )
    for key in ("preconditions", "environment", "reproducibility", "workaround"):
        _check(bug, key, _non_empty_str, "a non-empty string", errors, "bug", required=False)
    _check(bug, "evidence", _str_list, "a list of file paths", errors, "bug", required=False)
    _check(bug, "console_errors", _str_list, "a list of strings", errors, "bug", required=False)
    return errors


def load_json(path) -> tuple[object, list[str]]:
    """Read a JSON file; returns (data, errors). `data` is None when the file cannot be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle), []
    except FileNotFoundError:
        return None, [f"{Path(path).name}: file not found"]
    except (OSError, ValueError) as exc:
        return None, [f"{Path(path).name}: cannot read JSON ({exc})"]
