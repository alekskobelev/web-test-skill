"""Report rendering (Markdown, JSON, JUnit XML), bug exports, and run diffing."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import case_structure as cs
from security import redact_secrets

NOT_RUN = "not_executed"

LABELS = {
    "ru": {
        "report": "Отчёт о тестировании",
        "site": "Сайт",
        "date": "Дата",
        "request": "Тип запроса",
        "environment": "Окружение",
        "summary": "Итоги",
        "total": "Кейсов",
        "executed": "Исполнено",
        "passed": "Пройдено",
        "failed": "Провалено",
        "blocked": "Заблокировано",
        "skipped": "Пропущено",
        "not_executed": "Не исполнено",
        "coverage": "Покрытие",
        "pass_rate": "Прохождение",
        "analysis": "Анализ и объём",
        "scope_in": "В объёме",
        "scope_out": "Вне объёма",
        "assumptions": "Допущения",
        "design": "Применённые техники тест-дизайна",
        "technique": "Техника",
        "applied_to": "Применена к",
        "cases": "Кейсы",
        "results": "Результаты",
        "id": "ID",
        "title": "Название",
        "priority": "Приоритет",
        "status": "Статус",
        "bugs": "Баги",
        "details": "Детали по кейсам",
        "source": "Источник",
        "requirement_id": "Требование",
        "steps": "Шаги",
        "expected": "Ожидаемый результат",
        "actual": "Фактический результат",
        "evidence": "Доказательства",
        "note": "Заметка",
        "bug_reports": "Баг-репорты",
        "no_bugs": "Багов не найдено.",
        "severity": "Серьёзность",
        "type": "Тип",
        "case": "Кейс",
        "preconditions": "Предусловия",
        "reproducibility": "Воспроизводимость",
        "console_errors": "Ошибки консоли",
        "workaround": "Обходной путь",
        "observations": "Прочие наблюдения",
    },
    "en": {
        "report": "Test report",
        "site": "Site",
        "date": "Date",
        "request": "Request type",
        "environment": "Environment",
        "summary": "Summary",
        "total": "Cases",
        "executed": "Executed",
        "passed": "Passed",
        "failed": "Failed",
        "blocked": "Blocked",
        "skipped": "Skipped",
        "not_executed": "Not executed",
        "coverage": "Coverage",
        "pass_rate": "Pass rate",
        "analysis": "Analysis and scope",
        "scope_in": "In scope",
        "scope_out": "Out of scope",
        "assumptions": "Assumptions",
        "design": "Applied test-design techniques",
        "technique": "Technique",
        "applied_to": "Applied to",
        "cases": "Cases",
        "results": "Results",
        "id": "ID",
        "title": "Title",
        "priority": "Priority",
        "status": "Status",
        "bugs": "Bugs",
        "details": "Case details",
        "source": "Source",
        "requirement_id": "Requirement",
        "steps": "Steps",
        "expected": "Expected result",
        "actual": "Actual result",
        "evidence": "Evidence",
        "note": "Note",
        "bug_reports": "Bug reports",
        "no_bugs": "No bugs found.",
        "severity": "Severity",
        "type": "Type",
        "case": "Case",
        "preconditions": "Preconditions",
        "reproducibility": "Reproducibility",
        "console_errors": "Console errors",
        "workaround": "Workaround",
        "observations": "Other observations",
    },
}
STATUS_LABELS = {
    "ru": {
        "passed": "пройден", "failed": "провален", "blocked": "заблокирован",
        "skipped": "пропущен", NOT_RUN: "не исполнен",
    },
    "en": {
        "passed": "passed", "failed": "failed", "blocked": "blocked",
        "skipped": "skipped", NOT_RUN: "not executed",
    },
}
SUMMARY_KEYS = (
    "total", "executed", "passed", "failed", "blocked", "skipped", "not_executed", "coverage", "pass_rate",
)


def _cell(value) -> str:
    """Make a value safe for a Markdown table cell."""
    return str(value).replace("|", "\\|").replace("\n", " ")


def _one_line(value) -> str:
    return str(value).replace("\n", " ")


def _link(run_dir: Path, path: str) -> str:
    """Markdown link to an evidence file: relative to the report when the file is inside the run."""
    target = Path(path)
    if target.is_absolute():
        try:
            target = target.relative_to(run_dir)
        except ValueError:
            try:
                return f"[{target.name}]({target.as_uri()})"
            except ValueError:
                return f"[{target.name}]({target.as_posix()})"
    return f"[{target.name}]({target.as_posix()})"


def _compute_metrics(plan: dict, results: dict) -> dict:
    cases = plan["cases"]
    status_of = {case["id"]: results.get(case["id"], {}).get("status", NOT_RUN) for case in cases}
    counts = Counter(status_of.values())
    total = len(cases)
    executed = total - counts[NOT_RUN]
    decided = counts["passed"] + counts["failed"]
    coverage_num = (100.0 * decided / total) if total else None
    pass_rate_num = (100.0 * counts["passed"] / decided) if decided else None
    return {
        "status_of": status_of,
        "counts": counts,
        "total": total,
        "executed": executed,
        "decided": decided,
        "coverage_num": coverage_num,
        "pass_rate_num": pass_rate_num,
        "coverage": f"{coverage_num:.0f}%" if coverage_num is not None else "—",
        "pass_rate": f"{pass_rate_num:.0f}%" if pass_rate_num is not None else "—",
    }


def render_json_report(run_dir: Path, plan: dict, results: dict, bugs: dict) -> str:
    m = _compute_metrics(plan, results)
    cases_out = []
    for case in plan["cases"]:
        res = results.get(case["id"], {})
        cases_out.append({
            "id": case["id"],
            "title": case["title"],
            "priority": case["priority"],
            "type": case.get("type", "functional"),
            "technique": case.get("technique", []),
            "source": case.get("source"),
            "requirement_id": case.get("requirement_id"),
            "status": m["status_of"][case["id"]],
            "expected": case["expected"],
            "actual": res.get("actual"),
            "note": res.get("note"),
            "evidence": res.get("evidence", []),
            "bug_ids": res.get("bug_ids", []),
        })
    bugs_out = []
    for bug_id in sorted(bugs):
        bug = dict(bugs[bug_id])
        if bug.get("console_errors"):
            bug["console_errors"] = [redact_secrets(line) for line in bug["console_errors"]]
        bugs_out.append(bug)
    payload = {
        "schema_version": cs.SCHEMA_VERSION,
        "run_id": plan.get("run_id") or run_dir.name,
        "title": plan["title"],
        "url": plan["url"],
        "created_at": plan.get("created_at", ""),
        "input_type": plan["input_type"],
        "environment": plan.get("environment") or {},
        "summary": {
            "total": m["total"],
            "executed": m["executed"],
            "passed": m["counts"]["passed"],
            "failed": m["counts"]["failed"],
            "blocked": m["counts"]["blocked"],
            "skipped": m["counts"]["skipped"],
            "not_executed": m["counts"][NOT_RUN],
            "coverage_pct": round(m["coverage_num"], 1) if m["coverage_num"] is not None else None,
            "pass_rate_pct": round(m["pass_rate_num"], 1) if m["pass_rate_num"] is not None else None,
            "bugs": len(bugs),
        },
        "cases": cases_out,
        "bugs": bugs_out,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def render_junit_report(run_dir: Path, plan: dict, results: dict, bugs: dict) -> str:
    m = _compute_metrics(plan, results)
    skipped_count = m["counts"]["blocked"] + m["counts"]["skipped"] + m["counts"][NOT_RUN]
    suite = ET.Element("testsuite", {
        "name": plan["title"],
        "tests": str(m["total"]),
        "failures": str(m["counts"]["failed"]),
        "skipped": str(skipped_count),
        "errors": "0",
        "timestamp": plan.get("created_at", ""),
    })
    classname = plan.get("run_id") or run_dir.name
    for case in plan["cases"]:
        cid = case["id"]
        status = m["status_of"][cid]
        res = results.get(cid, {})
        tc = ET.SubElement(suite, "testcase", {
            "classname": classname,
            "name": f"{cid}: {case['title']}",
        })
        if status == "failed":
            msg = _one_line(res.get("actual") or "Test failed")
            details = [f"Expected: {case['expected']}", f"Actual: {res.get('actual', '')}"]
            if res.get("bug_ids"):
                details.append("Bugs: " + ", ".join(res["bug_ids"]))
            fail = ET.SubElement(tc, "failure", {"message": msg})
            fail.text = "\n".join(details)
        elif status in ("blocked", "skipped", NOT_RUN):
            reason = res.get("note") or res.get("actual") or status
            ET.SubElement(tc, "skipped", {"message": _one_line(reason)})
    ET.indent(suite, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(suite, encoding="unicode") + "\n"


def _render_bug_export(bug: dict, fmt: str) -> str:
    lines: list[str] = []
    if fmt == "github-md":
        lines.append(f"## [{bug['id']}] {bug['title']}")
        lines.append(f"<!-- suggested labels: bug, severity:{bug['severity']}, priority:{bug['priority']}, type:{bug['type']} -->")
        lines.append("")
        lines.append(
            f"- **Severity:** `{bug['severity']}` | **Priority:** `{bug['priority']}` | **Type:** `{bug['type']}`"
        )
    else:
        lines.append(f"### [{bug['id']}] {bug['title']}")
        lines.append("")
        lines.append("| Поле | Значение |")
        lines.append("| --- | --- |")
        lines.append(f"| Серьёзность | {bug['severity']} |")
        lines.append(f"| Приоритет | {bug['priority']} |")
        lines.append(f"| Тип | {bug['type']} |")
    if bug.get("case_id"):
        lines.append(f"| Кейс | {bug['case_id']} |" if fmt == "tracker-md" else f"- **Case:** `{bug['case_id']}`")
    if bug.get("environment"):
        lines.append(
            f"| Окружение | {_cell(bug['environment'])} |" if fmt == "tracker-md" else f"- **Environment:** {_one_line(bug['environment'])}"
        )
    if bug.get("reproducibility"):
        lines.append(
            f"| Воспроизводимость | {_cell(bug['reproducibility'])} |"
            if fmt == "tracker-md"
            else f"- **Reproducibility:** {_one_line(bug['reproducibility'])}"
        )
    lines.append("")
    if bug.get("preconditions"):
        heading = "**Предусловия:**" if fmt == "tracker-md" else "### Preconditions"
        lines += [heading, _one_line(bug["preconditions"]), ""]
    lines.append("**Шаги воспроизведения:**" if fmt == "tracker-md" else "### Steps to Reproduce")
    lines += [f"{idx}. {_one_line(step)}" for idx, step in enumerate(bug.get("steps") or [], 1)]
    lines.append("")
    if fmt == "tracker-md":
        lines.append(f"**Ожидаемый результат:** {_one_line(bug['expected'])}")
        lines.append(f"**Фактический результат:** {_one_line(bug['actual'])}")
    else:
        lines += ["### Expected Behavior", _one_line(bug["expected"]), "", "### Actual Behavior", _one_line(bug["actual"])]
    if bug.get("console_errors"):
        lines.append("")
        lines.append("**Ошибки консоли:**" if fmt == "tracker-md" else "### Console Errors")
        for line in bug["console_errors"]:
            lines.append(f"- `{redact_secrets(_one_line(line))}`")
    if bug.get("evidence"):
        lines.append("")
        lines.append("**Доказательства:**" if fmt == "tracker-md" else "### Evidence")
        for item in bug["evidence"]:
            lines.append(f"- `{item}`")
    return "\n".join(lines).rstrip() + "\n"


def render_report(run_dir: Path, plan: dict, results: dict, bugs: dict, lang="ru") -> str:
    L, S = LABELS[lang], STATUS_LABELS[lang]
    cases = plan["cases"]
    status_of = {case["id"]: results.get(case["id"], {}).get("status", NOT_RUN) for case in cases}
    counts = Counter(status_of.values())
    executed = len(cases) - counts[NOT_RUN]
    decided = counts["passed"] + counts["failed"]
    coverage = f"{100 * decided / len(cases):.0f}%" if cases else "—"
    pass_rate = f"{100 * counts['passed'] / decided:.0f}%" if decided else "—"

    created_raw = plan.get("created_at", "")
    created_display = created_raw[:19].replace("T", " ") if len(created_raw) >= 19 else created_raw[:10]

    lines = [f"# {L['report']}: {_cell(plan['title'])}", ""]
    lines.append(f"- **{L['site']}:** {plan['url']}")
    lines.append(f"- **{L['date']}:** {created_display}")
    lines.append(f"- **{L['request']}:** {plan['input_type']}")
    environment = plan.get("environment") or {}
    if environment:
        lines.append(
            f"- **{L['environment']}:** " + ", ".join(f"{key}={_one_line(value)}" for key, value in environment.items())
        )

    lines += ["", f"## {L['summary']}", ""]
    lines.append("| " + " | ".join(L[key] for key in SUMMARY_KEYS) + " |")
    lines.append("|" + " --- |" * len(SUMMARY_KEYS))
    lines.append(
        f"| {len(cases)} | {executed} | {counts['passed']} | {counts['failed']} | {counts['blocked']} | "
        f"{counts['skipped']} | {counts[NOT_RUN]} | {coverage} | {pass_rate} |"
    )

    lines += ["", f"## {L['analysis']}", ""]
    scope = plan.get("scope") or {}
    if scope.get("in"):
        lines.append(f"- **{L['scope_in']}:** " + "; ".join(_one_line(item) for item in scope["in"]))
    if scope.get("out"):
        lines.append(f"- **{L['scope_out']}:** " + "; ".join(_one_line(item) for item in scope["out"]))
    if plan.get("assumptions"):
        lines += [f"**{L['assumptions']}:**"] + [f"- {_one_line(item)}" for item in plan["assumptions"]]

    lines += ["", f"## {L['design']}", ""]
    lines.append(f"| {L['technique']} | {L['applied_to']} | {L['cases']} |")
    lines.append("| --- | --- | --- |")
    for entry in plan.get("design") or []:
        lines.append(
            f"| {entry.get('technique', '')} | {_cell(entry.get('applied_to', ''))} | "
            f"{', '.join(entry.get('cases') or [])} |"
        )

    lines += ["", f"## {L['results']}", ""]
    lines.append(f"| {L['id']} | {L['title']} | {L['priority']} | {L['status']} | {L['bugs']} |")
    lines.append("| --- | --- | --- | --- | --- |")
    for case in cases:
        result = results.get(case["id"], {})
        lines.append(
            f"| {case['id']} | {_cell(case['title'])} | {case['priority']} | "
            f"{S[status_of[case['id']]]} | {', '.join(result.get('bug_ids') or [])} |"
        )

    lines += ["", f"## {L['details']}", ""]
    for case in cases:
        result = results.get(case["id"], {})
        lines.append(f"### {case['id']} — {_cell(case['title'])} ({S[status_of[case['id']]]})")
        lines.append("")
        trace = []
        if case.get("requirement_id"):
            trace.append(f"**{L['requirement_id']}:** {_one_line(case['requirement_id'])}")
        if case.get("source"):
            trace.append(f"**{L['source']}:** {_one_line(case['source'])}")
        if trace:
            lines.append("- " + " · ".join(trace))
            lines.append("")
        lines.append(f"**{L['steps']}:**")
        for number, step in enumerate(case["steps"], 1):
            expected = f" → {step['expected']}" if step.get("expected") else ""
            lines.append(f"{number}. {_one_line(step['action'])}{expected}")
        lines.append("")
        lines.append(f"- **{L['expected']}:** {_one_line(case['expected'])}")
        if result.get("actual"):
            lines.append(f"- **{L['actual']}:** {_one_line(result['actual'])}")
        if result.get("note"):
            lines.append(f"- **{L['note']}:** {_one_line(result['note'])}")
        if result.get("evidence"):
            lines.append(
                f"- **{L['evidence']}:** " + ", ".join(_link(run_dir, item) for item in result["evidence"])
            )
        lines.append("")

    lines += ["", f"## {L['bug_reports']} ({len(bugs)})", ""]
    if not bugs:
        lines.append(L["no_bugs"])
    for bug_id in sorted(bugs):
        bug = bugs[bug_id]
        meta = [
            f"{L['severity']}: {bug['severity']}",
            f"{L['priority']}: {bug['priority']}",
            f"{L['type']}: {bug['type']}",
        ]
        if bug.get("case_id"):
            meta.append(f"{L['case']}: {bug['case_id']}")
        lines += [f"### {bug_id}: {_cell(bug['title'])}", "", "- " + " · ".join(meta)]
        for key in ("environment", "preconditions", "reproducibility", "workaround"):
            if bug.get(key):
                lines.append(f"- **{L[key]}:** {_one_line(bug[key])}")
        lines.append(f"- **{L['steps']}:**")
        lines += [f"  {number}. {_one_line(step)}" for number, step in enumerate(bug["steps"], 1)]
        lines.append(f"- **{L['expected']}:** {_one_line(bug['expected'])}")
        lines.append(f"- **{L['actual']}:** {_one_line(bug['actual'])}")
        if bug.get("evidence"):
            lines.append(
                f"- **{L['evidence']}:** " + ", ".join(_link(run_dir, item) for item in bug["evidence"])
            )
        if bug.get("console_errors"):
            lines.append(f"- **{L['console_errors']}:**")
            for line in bug["console_errors"]:
                safe = redact_secrets(_one_line(line)).replace("`", "'")
                lines.append(f"  - `{safe}`")
        lines.append("")

    observations = run_dir / "observations.md"
    if observations.is_file():
        lines += [f"## {L['observations']}", "", observations.read_text(encoding="utf-8").rstrip(), ""]

    return "\n".join(lines).rstrip() + "\n"


def _bug_match_key(bug: dict) -> tuple[str, str]:
    return ((bug.get("case_id") or "").strip(), (bug.get("title") or "").strip().lower())


def compute_run_diff_data(
    run_a_name: str,
    plan_a: dict,
    res_a: dict,
    bugs_a: dict,
    run_b_name: str,
    plan_b: dict,
    res_b: dict,
    bugs_b: dict,
) -> dict:
    """Compare two loaded run states and return a diff dictionary."""
    m_a = _compute_metrics(plan_a, res_a)
    m_b = _compute_metrics(plan_b, res_b)

    cases_a = {c["id"]: c for c in (plan_a.get("cases") or []) if isinstance(c, dict) and isinstance(c.get("id"), str)}
    cases_b = {c["id"]: c for c in (plan_b.get("cases") or []) if isinstance(c, dict) and isinstance(c.get("id"), str)}

    all_ids = sorted(set(cases_a) | set(cases_b))
    regressions: list[dict] = []
    new_failures: list[dict] = []
    fixed: list[dict] = []
    new_cases: list[dict] = []
    removed_cases: list[dict] = []

    for cid in all_ids:
        in_a = cid in cases_a
        in_b = cid in cases_b
        if in_b and not in_a:
            new_cases.append({"id": cid, "title": cases_b[cid].get("title", ""), "status": m_b["status_of"].get(cid, NOT_RUN)})
            continue
        if in_a and not in_b:
            removed_cases.append({"id": cid, "title": cases_a[cid].get("title", ""), "status": m_a["status_of"].get(cid, NOT_RUN)})
            continue
        st_a = m_a["status_of"].get(cid, NOT_RUN)
        st_b = m_b["status_of"].get(cid, NOT_RUN)
        if st_a == "passed" and st_b == "failed":
            regressions.append({"id": cid, "title": cases_b[cid].get("title", ""), "from": st_a, "to": st_b})
        elif st_a != "failed" and st_b == "failed":
            new_failures.append({"id": cid, "title": cases_b[cid].get("title", ""), "from": st_a, "to": st_b})
        elif st_a == "failed" and st_b == "passed":
            fixed.append({"id": cid, "title": cases_b[cid].get("title", ""), "from": st_a, "to": st_b})

    bugs_by_key_a = {_bug_match_key(b): b for b in bugs_a.values()}
    bugs_by_key_b = {_bug_match_key(b): b for b in bugs_b.values()}
    titles_a = {(b.get("title") or "").strip().lower() for b in bugs_a.values()}
    titles_b = {(b.get("title") or "").strip().lower() for b in bugs_b.values()}

    new_bugs = [
        {"id": b["id"], "title": b["title"], "severity": b["severity"], "priority": b["priority"], "case_id": b.get("case_id")}
        for k, b in sorted(bugs_by_key_b.items(), key=lambda kv: kv[1]["id"])
        if k not in bugs_by_key_a and (b.get("title") or "").strip().lower() not in titles_a
    ]
    resolved_bugs = [
        {"id": b["id"], "title": b["title"], "severity": b["severity"], "priority": b["priority"], "case_id": b.get("case_id")}
        for k, b in sorted(bugs_by_key_a.items(), key=lambda kv: kv[1]["id"])
        if k not in bugs_by_key_b and (b.get("title") or "").strip().lower() not in titles_b
    ]

    cov_a = round(m_a["coverage_num"], 1) if m_a["coverage_num"] is not None else None
    cov_b = round(m_b["coverage_num"], 1) if m_b["coverage_num"] is not None else None
    pr_a = round(m_a["pass_rate_num"], 1) if m_a["pass_rate_num"] is not None else None
    pr_b = round(m_b["pass_rate_num"], 1) if m_b["pass_rate_num"] is not None else None

    def _delta(a_val: float | None, b_val: float | None) -> float | None:
        if a_val is None or b_val is None:
            return None
        return round(b_val - a_val, 1)

    diff = {
        "baseline": {
            "run_id": plan_a.get("run_id") or run_a_name,
            "total": m_a["total"],
            "passed": m_a["counts"]["passed"],
            "failed": m_a["counts"]["failed"],
            "blocked": m_a["counts"]["blocked"],
            "bugs": len(bugs_a),
            "coverage_pct": cov_a,
            "pass_rate_pct": pr_a,
        },
        "current": {
            "run_id": plan_b.get("run_id") or run_b_name,
            "total": m_b["total"],
            "passed": m_b["counts"]["passed"],
            "failed": m_b["counts"]["failed"],
            "blocked": m_b["counts"]["blocked"],
            "bugs": len(bugs_b),
            "coverage_pct": cov_b,
            "pass_rate_pct": pr_b,
        },
        "delta": {
            "total": m_b["total"] - m_a["total"],
            "passed": m_b["counts"]["passed"] - m_a["counts"]["passed"],
            "failed": m_b["counts"]["failed"] - m_a["counts"]["failed"],
            "blocked": m_b["counts"]["blocked"] - m_a["counts"]["blocked"],
            "bugs": len(bugs_b) - len(bugs_a),
            "coverage_pct": _delta(cov_a, cov_b),
            "pass_rate_pct": _delta(pr_a, pr_b),
        },
        "regressions": regressions,
        "new_failures": new_failures,
        "fixed": fixed,
        "new_cases": new_cases,
        "removed_cases": removed_cases,
        "new_bugs": new_bugs,
        "resolved_bugs": resolved_bugs,
    }
    return diff


def render_diff_md(diff: dict) -> str:
    b, c, d = diff["baseline"], diff["current"], diff["delta"]

    def _fmt_pct(v):
        return f"{v:.1f}%" if v is not None else "—"

    def _fmt_delta(v, suffix=""):
        if v is None:
            return "—"
        sign = "+" if v > 0 else ""
        return f"{sign}{v}{suffix}"

    lines = [
        f"# Сравнение прогонов: `{b['run_id']}` → `{c['run_id']}`",
        "",
        "| Метрика | Было | Стало | Дельта |",
        "| --- | --- | --- | --- |",
        f"| Кейсов | {b['total']} | {c['total']} | {_fmt_delta(d['total'])} |",
        f"| Пройдено | {b['passed']} | {c['passed']} | {_fmt_delta(d['passed'])} |",
        f"| Провалено | {b['failed']} | {c['failed']} | {_fmt_delta(d['failed'])} |",
        f"| Заблокировано | {b['blocked']} | {c['blocked']} | {_fmt_delta(d['blocked'])} |",
        f"| Багов | {b['bugs']} | {c['bugs']} | {_fmt_delta(d['bugs'])} |",
        f"| Покрытие | {_fmt_pct(b['coverage_pct'])} | {_fmt_pct(c['coverage_pct'])} | {_fmt_delta(d['coverage_pct'], '%')} |",
        f"| Прохождение | {_fmt_pct(b['pass_rate_pct'])} | {_fmt_pct(c['pass_rate_pct'])} | {_fmt_delta(d['pass_rate_pct'], '%')} |",
        "",
    ]

    sections = [
        ("Регрессии (`passed → failed`)", diff["regressions"], lambda x: f"- **{x['id']}**: {_one_line(x['title'])}"),
        ("Новые падения", diff["new_failures"], lambda x: f"- **{x['id']}** (`{x['from']} → {x['to']}`): {_one_line(x['title'])}"),
        ("Починенные (`failed → passed`)", diff["fixed"], lambda x: f"- **{x['id']}**: {_one_line(x['title'])}"),
        ("Новые кейсы", diff["new_cases"], lambda x: f"- **{x['id']}** (`{x['status']}`): {_one_line(x['title'])}"),
        ("Удалённые кейсы", diff["removed_cases"], lambda x: f"- **{x['id']}** (`{x['status']}`): {_one_line(x['title'])}"),
        ("Новые баги", diff["new_bugs"], lambda x: f"- **{x['id']}** (`{x['severity']}`, {x['priority']}): {_one_line(x['title'])}"),
        ("Закрытые баги", diff["resolved_bugs"], lambda x: f"- **{x['id']}** (`{x['severity']}`, {x['priority']}): {_one_line(x['title'])}"),
    ]
    for title, items, fmt in sections:
        lines.append(f"## {title} ({len(items)})")
        lines.append("")
        if items:
            lines.extend(fmt(item) for item in items)
        else:
            lines.append("Нет.")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"

