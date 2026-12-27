#!/usr/bin/env python3
"""Command line for one web-test run: keeps the test plan, case results and bug reports
in a run directory and renders the final report from them.

    python webtest.py new --url https://example.com/ [--title T] [--out ROOT]
    python webtest.py result RUN TC-001 passed --actual "..." --evidence evidence/screenshots/a.png
    python webtest.py bug RUN --case TC-001 --title "..." --severity major --step "..." --expected "..." --actual "..." [--environment "..."]
    python webtest.py batch RUN steps.json [--session webtest] [--stop-on-error] [--out results.json]
    python webtest.py status RUN
    python webtest.py validate RUN [--check-root] [--strict]
    python webtest.py report RUN [--lang ru|en] [--format md|json|junit] [--out FILE]
    python webtest.py gate RUN [--max-failed N] [--max-blocked N] [--min-coverage P] [--min-pass-rate P] [--fail-on-severity S,...]
    python webtest.py export-cases RUN --format testit-csv [--out FILE]
    python webtest.py export-bugs RUN --format tracker-md|github-md [--out FILE]
    python webtest.py sync-bugs RUN --provider github|yandex-tracker|webhook [--target T] [--dry-run] [--force] [--only B-001,...]
    python webtest.py prune RUN [--keep-failed-only] [--dry-run]
    python webtest.py diff RUN_A RUN_B [--format md|json] [--out FILE] [--fail-on-regression]
    python webtest.py doctor
    python webtest.py pw [--run RUN] [PLAYWRIGHT_CLI_ARGS...]

Exit codes: 0 = ok, 1 = invalid data or failed check, 2 = usage error.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True  # keeps the skill folder free of __pycache__ on every run
import case_structure as cs  # noqa: E402

NOT_RUN = "not_executed"
SKILL_DIR = Path(__file__).resolve().parents[1]

# Handed to `pw open --config=...` so that auto-named snapshots and console logs land in the
# run directory and the printed file links are absolute.
CLI_CONFIG = {"outputDir": "raw", "filePaths": "absolute"}

ALLOWED_RUN_ENTRIES = frozenset({
    "plan.json", "report.md", "report.json", "report.junit.xml", "diff.md", "diff.json",
    "observations.md", "meta", "results", "bugs", "evidence", "raw", "exports",
})
ALLOWED_EVIDENCE_DIRS = frozenset({"screenshots", "snapshots", "logs"})
ALLOWED_SKILL_ROOT_ENTRIES = frozenset({
    "SKILL.md", "README.md", "README.en.md", ".git", ".gitattributes", ".gitignore", ".dockerignore",
    ".github", ".gitlab-ci.yml", "Jenkinsfile", "Dockerfile", "docker-compose.yml",
    "docs", "evals", "references", "scripts", "tests", "web-test-runs",
})
MIN_NODE_MAJOR = 22
RECOMMENDED_NODE_MAJOR = 26
EVIDENCE_SUBDIRS = ("screenshots", "snapshots", "logs")
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
DOSSIER_MAX_AGE_DAYS = 90
VAGUE_EXPECTED_PATTERNS = (
    "работает корректно",
    "работает нормально",
    "всё ок",
    "все ок",
    "без ошибок",
    "работает как ожидалось",
    "works correctly",
    "works fine",
    "no errors",
    "looks good",
    "as expected",
)
_AUTH_HEADER_RE = re.compile(
    r"(?i)(\bauthorization\s*:\s*(?:bearer|basic)\s+)([^\s\"',;]+)"
)
_COOKIE_HEADER_RE = re.compile(
    r"(?im)(\b(?:set-cookie|cookie)\s*:\s*)([^\r\n]+)"
)
_JSON_SECRET_RE = re.compile(
    r'(?i)("(?:password|passwd|token|access_token|refresh_token|api_key|apikey|secret|client_secret|authorization)"\s*:\s*")([^"]+)(")'
)
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:password|passwd|token|access_token|refresh_token|api_key|apikey|secret|client_secret)=)([^&\s#\"']+)"
)
_DOSSIER_DATE_RE = re.compile(r"Проверено\s+(\d{2})\.(\d{2})\.(\d{4})")


def redact_secrets(text: str) -> str:
    """Mask common credential patterns (tokens, cookies, API keys, passwords) in structured text."""
    if not text:
        return text
    masked = _AUTH_HEADER_RE.sub(r"\1***", text)
    masked = _COOKIE_HEADER_RE.sub(r"\1***", masked)
    masked = _JSON_SECRET_RE.sub(r"\1***\3", masked)
    masked = _QUERY_SECRET_RE.sub(r"\1***", masked)
    return masked


def filter_noise_lines(
    text: str,
    ignore_hosts: list[str] | None = None,
    ignore_console_patterns: list[str] | None = None,
) -> tuple[str, int]:
    """Filter lines matching ignored hosts or console patterns. Returns (filtered_text, removed_count)."""
    if not text:
        return text, 0
    hosts = [h.lower() for h in (ignore_hosts or []) if isinstance(h, str) and h.strip()]
    compiled: list[re.Pattern[str]] = []
    literals: list[str] = []
    for pat in ignore_console_patterns or []:
        if not isinstance(pat, str) or not pat.strip():
            continue
        try:
            compiled.append(re.compile(pat, re.IGNORECASE))
        except re.error:
            literals.append(pat.lower())
    if not hosts and not compiled and not literals:
        return text, 0

    kept: list[str] = []
    removed = 0
    for line in text.splitlines():
        low = line.lower()
        is_noise = (
            any(host in low for host in hosts)
            or any(regex.search(line) for regex in compiled)
            or any(lit in low for lit in literals)
        )
        if is_noise:
            removed += 1
        else:
            kept.append(line)
    return "\n".join(kept), removed


def _format_environment(environment: object) -> str:
    if isinstance(environment, dict) and environment:
        return ", ".join(f"{key}={_one_line(value)}" for key, value in environment.items())
    if isinstance(environment, str):
        return environment.strip()
    return ""


def check_dossier_freshness(
    skill_dir: Path = SKILL_DIR,
    max_age_days: int = DOSSIER_MAX_AGE_DAYS,
    today: datetime.date | None = None,
) -> list[str]:
    """Warn when a site dossier in references/*.md has a verification date older than max_age_days."""
    refs_dir = skill_dir / "references"
    if not refs_dir.is_dir():
        return []
    current = today or datetime.date.today()
    warnings: list[str] = []
    for path in sorted(refs_dir.glob("*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        match = _DOSSIER_DATE_RE.search(text)
        if not match:
            continue
        day, month, year = (int(group) for group in match.groups())
        try:
            verified = datetime.date(year, month, day)
        except ValueError:
            continue
        age = (current - verified).days
        if age > max_age_days:
            warnings.append(
                f"references/{path.name}: dossier last verified {verified.isoformat()} "
                f"({age} days ago > {max_age_days} days)"
            )
    return warnings


def collect_warnings(
    run_dir: Path,
    state: dict,
    *,
    skill_dir: Path = SKILL_DIR,
    today: datetime.date | None = None,
) -> list[str]:
    """Return non-blocking QA quality warnings for plan, results, and referenced dossiers."""
    warnings: list[str] = []
    plan = state.get("plan") or {}
    for case in plan.get("cases") or []:
        if not isinstance(case, dict):
            continue
        cid = case.get("id", "?")
        expected = case.get("expected")
        if isinstance(expected, str):
            low = expected.strip().lower()
            for phrase in VAGUE_EXPECTED_PATTERNS:
                if phrase in low:
                    warnings.append(
                        f"{cid}: expected contains vague phrase {phrase!r} — specify observable URL/text/numbers"
                    )
                    break
            if expected.count(";") >= 3 or len(expected) > 220:
                warnings.append(
                    f"{cid}: expected may combine multiple checks (atomicity) — consider splitting into separate cases"
                )
    for case_id, result in sorted((state.get("results") or {}).items()):
        if result.get("status") != "passed":
            continue
        ev_list = result.get("evidence") or []
        has_image = any(Path(item).suffix.lower() in IMAGE_EXTENSIONS for item in ev_list)
        if ev_list and not has_image:
            warnings.append(
                f"results/{case_id}.json: passed case has no screenshot image ({', '.join(IMAGE_EXTENSIONS)})"
            )
    warnings += check_dossier_freshness(skill_dir=skill_dir, today=today)
    return warnings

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


def _configure_stdio() -> None:
    """Use UTF-8 with replacement on stdout/stderr so Cyrillic and em-dashes do not crash Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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


def _print_errors(errors, header="invalid:") -> int:
    if errors:
        print(header, file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
    return 1


def _fail(message: str, usage: bool = False) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2 if usage else 1


def _load_plan(run_dir: Path) -> tuple[dict, list[str]]:
    plan, errors = cs.load_json(run_dir / "plan.json")
    if not errors and not isinstance(plan, dict):
        errors = ["plan.json: must contain a JSON object"]
    return (plan if isinstance(plan, dict) else {}), errors


def _case_ids(plan: dict) -> list[str]:
    cases = plan.get("cases")
    if not isinstance(cases, list):
        return []
    return [case["id"] for case in cases if isinstance(case, dict) and isinstance(case.get("id"), str)]


def _read_all(folder: Path) -> list[dict]:
    """Leniently read the JSON objects in a folder; broken files are reported by validate_run."""
    items = []
    for path in sorted(folder.glob("*.json")):
        data, _ = cs.load_json(path)
        if isinstance(data, dict):
            items.append(data)
    return items


def _load_results(run_dir: Path) -> dict:
    results = (r for r in _read_all(run_dir / "results") if isinstance(r.get("case_id"), str))
    return {result["case_id"]: result for result in results}


def _load_bugs(run_dir: Path) -> dict:
    bugs = (b for b in _read_all(run_dir / "bugs") if isinstance(b.get("id"), str))
    return {bug["id"]: bug for bug in bugs}


def _store_evidence(run_dir: Path, paths) -> tuple[list[str], list[str]]:
    """Turn evidence paths from the command line into stored paths plus errors for missing files.

    Paths inside the run directory are stored relative to it, so the report stays portable.
    """
    stored, errors = [], []
    for item in paths or []:
        path = Path(item)
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.is_file():
            errors.append(f"{item}: file not found")
            continue
        resolved = path.resolve()
        try:
            stored.append(resolved.relative_to(run_dir.resolve()).as_posix())
        except ValueError:
            stored.append(str(resolved))
    return stored, errors


def _missing_evidence(run_dir: Path, paths, where: str) -> list[str]:
    errors = []
    for item in paths or []:
        target = Path(item)
        if not target.is_absolute():
            target = run_dir / target
        if not target.is_file():
            errors.append(f"{where}: evidence file not found: {item}")
    return errors


def check_skill_root(skill_dir: Path = SKILL_DIR) -> list[str]:
    """Return errors if unexpected files or bytecode caches pollute the skill root."""
    errors: list[str] = []
    if not skill_dir.is_dir():
        return [f"skill root not found: {skill_dir}"]
    for entry in sorted(skill_dir.iterdir(), key=lambda p: p.name):
        if entry.name not in ALLOWED_SKILL_ROOT_ENTRIES:
            errors.append(f"skill root: unexpected entry {entry.name!r}")
    for sub in ("scripts", "tests"):
        cache = skill_dir / sub / "__pycache__"
        if cache.exists():
            errors.append(f"skill root: unexpected bytecode cache {sub}/__pycache__")
    return errors


def validate_run(run_dir: Path) -> dict:
    """Load a run directory and check everything the report relies on."""
    state = {"plan": None, "results": {}, "bugs": {}, "errors": []}
    errors = state["errors"]
    run_dir = Path(run_dir)
    if run_dir.is_dir():
        for entry in sorted(run_dir.iterdir(), key=lambda p: p.name):
            if entry.name not in ALLOWED_RUN_ENTRIES:
                errors.append(
                    f"run dir: unexpected entry {entry.name!r} "
                    f"(allowed: {', '.join(sorted(ALLOWED_RUN_ENTRIES))})"
                )
        evidence_dir = run_dir / "evidence"
        if evidence_dir.is_dir():
            for entry in sorted(evidence_dir.iterdir(), key=lambda p: p.name):
                if not entry.is_dir() or entry.name not in ALLOWED_EVIDENCE_DIRS:
                    errors.append(
                        f"evidence/: unexpected entry {entry.name!r} "
                        "(sort files into evidence/screenshots/, evidence/snapshots/, or evidence/logs/)"
                    )
    plan, plan_errors = _load_plan(run_dir)
    errors += plan_errors
    if errors and state["plan"] is None and plan_errors:
        return state
    state["plan"] = plan
    errors += cs.validate_plan(plan)
    case_ids = set(_case_ids(plan))
    for path in sorted((run_dir / "results").glob("*.json")):
        result, load_errors = cs.load_json(path)
        errors += [f"results/{path.name}: {error}" for error in load_errors]
        if not isinstance(result, dict):
            continue
        errors += [f"results/{path.name}: {error}" for error in cs.validate_result(result)]
        case_id = result.get("case_id")
        if path.stem != case_id:
            errors.append(f"results/{path.name}: file name does not match case_id {case_id!r}")
        state["results"][case_id] = result
    for path in sorted((run_dir / "bugs").glob("*.json")):
        bug, load_errors = cs.load_json(path)
        errors += [f"bugs/{path.name}: {error}" for error in load_errors]
        if not isinstance(bug, dict):
            continue
        errors += [f"bugs/{path.name}: {error}" for error in cs.validate_bug(bug)]
        state["bugs"][bug.get("id")] = bug
    for case_id, result in state["results"].items():
        if case_id not in case_ids:
            errors.append(f"results/{case_id}.json: case is not in plan.json")
        if result.get("status") in ("passed", "failed") and not result.get("evidence"):
            errors.append(
                f"results/{case_id}.json: no evidence — a passed or failed case needs at least a screenshot"
            )
        for bug_id in result.get("bug_ids") or []:
            if bug_id not in state["bugs"]:
                errors.append(
                    f"results/{case_id}.json: bug {bug_id} is not in bugs/ — create it with `webtest.py bug`"
                )
        errors += _missing_evidence(run_dir, result.get("evidence"), f"results/{case_id}.json")
    for bug_id, bug in state["bugs"].items():
        case_id = bug.get("case_id")
        if case_id and case_id not in case_ids:
            errors.append(f"bugs/{bug_id}.json: case {case_id} is not in plan.json")
        result = state["results"].get(case_id) if case_id else None
        if result and result.get("status") == "failed" and bug_id not in result.get("bug_ids", []):
            errors.append(f"bugs/{bug_id}.json: {case_id} is failed but does not link this bug back")
        errors += _missing_evidence(run_dir, bug.get("evidence"), f"bugs/{bug_id}.json")
    return state


def _progress(plan: dict, results: dict) -> str:
    statuses = Counter(
        results[case_id].get("status", NOT_RUN) if case_id in results else NOT_RUN
        for case_id in _case_ids(plan)
    )
    executed = sum(statuses[status] for status in cs.STATUSES)
    return (
        f"{executed}/{len(_case_ids(plan))} executed: "
        + ", ".join(f"{statuses[status]} {status}" for status in cs.STATUSES)
        + f", {statuses[NOT_RUN]} {NOT_RUN}"
    )


def cmd_new(args) -> int:
    env_root = os.environ.get("WEBTEST_RUNS_DIR", "").strip()
    if args.out:
        root = Path(args.out)
    elif env_root:
        root = Path(env_root)
    else:
        root = Path.cwd() / "web-test-runs"
    host = _slug(urlparse(args.url).netloc) or "site"
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    name = f"{timestamp}_{host}"
    if args.title:
        title_slug = _slug(args.title)[:40]
        if title_slug:
            name += f"_{title_slug}"
    run_dir = root / name
    suffix = 2
    while run_dir.exists():
        run_dir = root / f"{name}-{suffix}"
        suffix += 1
    for folder in ("meta", "results", "bugs", "raw"):
        (run_dir / folder).mkdir(parents=True)
    for sub in EVIDENCE_SUBDIRS:
        (run_dir / "evidence" / sub).mkdir(parents=True)
    plan = {
        "schema_version": cs.SCHEMA_VERSION,
        "run_id": run_dir.name,
        "created_at": _now(),
        "title": args.title or f"Web test: {args.url}",
        "url": args.url,
        "input_type": args.input_type,
        "scope": {"in": [], "out": []},
        "assumptions": [],
        "environment": {},
        "design": [],
        "cases": [],
    }
    cli_config = {
        "outputDir": (run_dir / "raw").resolve().as_posix(),
        "filePaths": CLI_CONFIG["filePaths"],
    }
    _write_json(run_dir / "plan.json", plan)
    _write_json(run_dir / "meta" / "cli.config.json", cli_config)
    print(run_dir.resolve())
    print("layout: meta/cli.config.json, evidence/{screenshots,snapshots,logs}/, raw/, results/, bugs/")
    print('next: fill plan.json (design + cases), then: webtest.py validate "<run_dir>"')
    return 0


def cmd_result(args) -> int:
    run_dir = Path(args.run)
    plan, errors = _load_plan(run_dir)
    if errors:
        return _print_errors(errors)
    known = _case_ids(plan)
    if args.case_id not in known:
        return _fail(
            f"{args.case_id} is not in plan.json (known: {', '.join(known) or 'none'})", usage=True,
        )
    evidence, errors = _store_evidence(run_dir, args.evidence)
    if errors:
        return _print_errors(errors)
    if args.status == "failed" and not args.actual:
        return _fail("--actual is required for a failed case: state what was observed instead", usage=True)
    if args.status == "blocked" and not (args.actual or args.note):
        return _fail("a blocked case needs --actual or --note with the reason", usage=True)
    if args.status in ("passed", "skipped") and args.bug:
        return _fail("a passed or skipped case cannot link bugs", usage=True)
    bug_ids = list(args.bug or [])
    if args.status == "failed" and not bug_ids:
        # Bugs created earlier with `--case` are linked automatically.
        bug_ids = [
            bug_id for bug_id, bug in _load_bugs(run_dir).items() if bug.get("case_id") == args.case_id
        ]
    result = {"case_id": args.case_id, "status": args.status, "executed_at": _now()}
    if args.actual:
        result["actual"] = args.actual
    if bug_ids:
        result["bug_ids"] = bug_ids
    if evidence:
        result["evidence"] = evidence
    if args.note:
        result["note"] = args.note
    _write_json(run_dir / "results" / f"{args.case_id}.json", result)
    print(f"{args.case_id} {args.status} — {_progress(plan, _load_results(run_dir))}")
    if args.status == "failed" and not bug_ids:
        print(
            f'no bug linked yet — create one: webtest.py bug "{run_dir}" --case {args.case_id} '
            '--severity major --title "..." --step "..." --expected "..." --actual "..."'
        )
    return 0


def cmd_bug(args) -> int:
    run_dir = Path(args.run)
    plan, errors = _load_plan(run_dir)
    if errors:
        return _print_errors(errors)
    known = _case_ids(plan)
    if args.case and args.case not in known:
        return _fail(f"{args.case} is not in plan.json (known: {', '.join(known) or 'none'})", usage=True)
    existing = _load_bugs(run_dir)
    numbers = [int(bug_id[2:]) for bug_id in existing if cs.BUG_ID.match(bug_id)]
    bug_id = args.id or f"B-{(max(numbers) + 1 if numbers else 1):03d}"
    if bug_id in existing:
        return _fail(f"{bug_id} already exists in bugs/", usage=True)
    evidence, errors = _store_evidence(run_dir, args.evidence)
    if errors:
        return _print_errors(errors)
    bug = {
        "id": bug_id,
        "title": args.title,
        "severity": args.severity,
        "priority": args.priority,
        "type": args.type,
        "case_id": args.case,
        "steps": args.step,
        "expected": args.expected,
        "actual": args.actual,
        "reproducibility": args.reproducibility,
        "created": _now(),
    }
    env_text = args.environment or _format_environment(plan.get("environment"))
    if env_text:
        bug["environment"] = env_text
    if args.preconditions:
        bug["preconditions"] = args.preconditions
    if args.workaround:
        bug["workaround"] = args.workaround
    if evidence:
        bug["evidence"] = evidence
    if args.console_errors:
        bug["console_errors"] = [redact_secrets(line) for line in args.console_errors]
    errors = cs.validate_bug(bug)
    if errors:
        return _print_errors(errors)
    _write_json(run_dir / "bugs" / f"{bug_id}.json", bug)
    linked = ""
    if args.case:
        result_path = run_dir / "results" / f"{args.case}.json"
        if result_path.is_file():
            result, _ = cs.load_json(result_path)
            if isinstance(result, dict):
                result.setdefault("bug_ids", [])
                if bug_id not in result["bug_ids"]:
                    result["bug_ids"].append(bug_id)
                    _write_json(result_path, result)
                    linked = f"; linked to {args.case}"
    print(f"{bug_id} written to {(run_dir / 'bugs' / f'{bug_id}.json').resolve()}{linked}")
    return 0


def cmd_status(args) -> int:
    run_dir = Path(args.run)
    plan, errors = _load_plan(run_dir)
    if errors:
        return _print_errors(errors)
    results, bugs = _load_results(run_dir), _load_bugs(run_dir)
    print(f"{'ID':<7} {'PRI':<4} {'STATUS':<16} {'BUGS':<10} TITLE")
    for case in plan.get("cases") or []:
        if not isinstance(case, dict):
            continue
        result = results.get(case.get("id"), {})
        bugs_of = ",".join(result.get("bug_ids", []))
        print(
            f"{case.get('id', '?'):<7} {case.get('priority', '?'):<4} "
            f"{result.get('status', NOT_RUN):<16} {bugs_of:<10} {_cell(case.get('title', ''))}"
        )
    print(_progress(plan, results) + f", bugs: {len(bugs)}")
    return 0


def _has_session_flag(cmd_args: list[str]) -> bool:
    for token in cmd_args:
        if token == "-s" or token == "--session" or token.startswith("-s=") or token.startswith("--session="):
            return True
    return False


def _is_log_command(step_args: list[str]) -> bool:
    """Return True if step_args invokes playwright-cli's console or requests subcommand."""
    skip_next = False
    for token in step_args:
        if skip_next:
            skip_next = False
            continue
        if token in ("-s", "--session", "--config"):
            skip_next = True
            continue
        if token.startswith("-"):
            continue
        return token in ("console", "requests")
    return False


def _resolve_save_log(run_dir: Path, rel_path: str) -> Path:
    """Resolve a relative save_log path strictly under <run_dir>/evidence/logs/."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("save_log must be a non-empty relative path")
    raw = rel_path.strip()
    if Path(raw).is_absolute() or re.match(r"^[A-Za-z]:", raw):
        raise ValueError(f"save_log must be relative (got {rel_path!r})")
    parts = Path(raw.replace("\\", "/")).parts
    if ".." in parts:
        raise ValueError(f"save_log must not contain '..' traversal (got {rel_path!r})")
    logs_root = (run_dir / "evidence" / "logs").resolve()
    if len(parts) >= 2 and parts[0] == "evidence" and parts[1] == "logs":
        target = (run_dir / Path(*parts)).resolve()
    else:
        target = (logs_root / Path(*parts)).resolve()
    try:
        target.relative_to(logs_root)
    except ValueError:
        raise ValueError(f"save_log escapes evidence/logs/: {rel_path!r}")
    if target == logs_root:
        raise ValueError(f"save_log must name a file inside evidence/logs/: {rel_path!r}")
    return target


def cmd_batch(args) -> int:
    """Execute a JSON list of playwright-cli steps in one process with cwd=<run_dir>/raw."""
    run_dir = Path(args.run).resolve()
    raw_dir = run_dir / "raw"
    if not run_dir.is_dir():
        return _fail(f"run directory not found: {run_dir}", usage=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    try:
        payload = sys.stdin.read() if args.steps == "-" else Path(args.steps).read_text(encoding="utf-8")
        steps = json.loads(payload)
    except (OSError, ValueError) as exc:
        return _fail(f"cannot read batch steps JSON: {exc}", usage=True)

    if not isinstance(steps, list):
        return _fail("batch steps JSON must be a list of command arrays or {id?, args, raw?} objects", usage=True)

    plan, _ = _load_plan(run_dir)
    ignore_hosts = plan.get("ignore_hosts") if isinstance(plan.get("ignore_hosts"), list) else []
    ignore_console_patterns = (
        plan.get("ignore_console_patterns")
        if isinstance(plan.get("ignore_console_patterns"), list)
        else []
    )
    has_noise_rules = bool(ignore_hosts or ignore_console_patterns)

    try:
        import pw
    except ImportError as exc:
        return _fail(f"cannot import scripts/pw.py: {exc}")

    session_flag = f"-s={args.session}"
    results: list[dict] = []
    failed = False

    try:
        for idx, step in enumerate(steps, 1):
            step_id = f"step-{idx:02d}"
            raw_mode = False
            expect_contains = None
            expect_regex = None
            save_log_target: Path | None = None
            filter_noise_flag: bool | None = None
            if isinstance(step, list) and all(isinstance(item, str) for item in step):
                step_args = list(step)
            elif isinstance(step, dict) and isinstance(step.get("args"), list) and all(
                isinstance(item, str) for item in step["args"]
            ):
                step_id = str(step.get("id") or step_id)
                step_args = list(step["args"])
                raw_mode = bool(step.get("raw", False))
                if "expect_contains" in step and step["expect_contains"] is not None:
                    ec = step["expect_contains"]
                    if not (isinstance(ec, str) or (isinstance(ec, list) and all(isinstance(x, str) for x in ec))):
                        return _fail(f"batch step {idx}: expect_contains must be str or list[str]", usage=True)
                    expect_contains = ec
                if "expect_regex" in step and step["expect_regex"] is not None:
                    er = step["expect_regex"]
                    if not isinstance(er, str):
                        return _fail(f"batch step {idx}: expect_regex must be str", usage=True)
                    expect_regex = er
                if "save_log" in step and step["save_log"] is not None:
                    try:
                        save_log_target = _resolve_save_log(run_dir, step["save_log"])
                    except ValueError as exc:
                        return _fail(f"batch step {idx}: {exc}", usage=True)
                if "filter_noise" in step and step["filter_noise"] is not None:
                    filter_noise_flag = bool(step["filter_noise"])
            else:
                return _fail(f"batch step {idx}: expected list[str] or {{id?, args: list[str], raw?}}", usage=True)

            full_args = list(step_args)
            if not _has_session_flag(full_args):
                full_args.insert(0, session_flag)
            if raw_mode and "--raw" not in full_args:
                full_args.insert(1 if full_args[0].startswith("-s") else 0, "--raw")

            should_filter = (
                filter_noise_flag
                if filter_noise_flag is not None
                else (has_noise_rules and _is_log_command(step_args))
            )

            try:
                proc = pw.run_cli(full_args, cwd=raw_dir, capture_output=True, timeout=args.timeout)
                stdout_text = redact_secrets(proc.stdout.strip())
                stderr_text = redact_secrets(proc.stderr.strip())
                returncode = proc.returncode
            except (FileNotFoundError, OSError, subprocess.SubprocessError) as exc:
                stdout_text = ""
                stderr_text = redact_secrets(str(exc))
                returncode = 1

            removed_count = 0
            if should_filter and has_noise_rules and stdout_text:
                stdout_text, removed_count = filter_noise_lines(
                    stdout_text, ignore_hosts, ignore_console_patterns,
                )

            entry: dict = {
                "id": step_id,
                "args": step_args,
                "returncode": returncode,
                "stdout": stdout_text,
                "stderr": stderr_text,
            }
            if removed_count > 0:
                entry["filtered_lines"] = removed_count

            if save_log_target is not None:
                save_log_target.parent.mkdir(parents=True, exist_ok=True)
                log_body = stdout_text
                if stderr_text:
                    log_body = f"{log_body}\n\n[stderr]\n{stderr_text}" if log_body else stderr_text
                save_log_target.write_text(log_body + ("\n" if log_body else ""), encoding="utf-8")
                entry["log_file"] = save_log_target.relative_to(run_dir).as_posix()

            assertion_errors: list[str] = []
            if expect_contains is not None or expect_regex is not None:
                if expect_contains is not None:
                    needles = [expect_contains] if isinstance(expect_contains, str) else list(expect_contains)
                    for needle in needles:
                        if needle not in stdout_text:
                            assertion_errors.append(f"expected stdout to contain {needle!r}")
                if expect_regex is not None:
                    try:
                        if re.search(expect_regex, stdout_text) is None:
                            assertion_errors.append(f"expected stdout to match regex {expect_regex!r}")
                    except re.error as exc:
                        assertion_errors.append(f"invalid expect_regex {expect_regex!r}: {exc}")
                entry["assertions"] = {"passed": not assertion_errors, "errors": assertion_errors}

            results.append(entry)
            if entry["returncode"] != 0 or assertion_errors:
                failed = True
                if args.stop_on_error:
                    break
    finally:
        if not args.keep_open:
            try:
                pw.run_cli([session_flag, "close"], cwd=raw_dir, capture_output=True, timeout=30)
            except (FileNotFoundError, OSError, subprocess.SubprocessError):
                pass

    rendered = json.dumps(results, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(out_path.resolve())
    else:
        print(rendered, end="")
    return 1 if failed else 0


def cmd_prune(args) -> int:
    """Remove temporary files inside <run_dir>/raw/ according to retention flags."""
    run_dir = Path(args.run)
    if not run_dir.is_dir():
        return _fail(f"run directory not found: {run_dir}", usage=True)
    raw_dir = run_dir / "raw"
    if not raw_dir.is_dir():
        print("raw/ is empty (0 file(s), 0 bytes)")
        return 0
    if args.keep_failed_only:
        results = _load_results(run_dir)
        flagged = sorted(
            cid for cid, res in results.items()
            if res.get("status") in ("failed", "blocked")
        )
        if flagged:
            print(f"kept raw/: run has failed/blocked cases ({', '.join(flagged)})")
            return 0
    entries = [p for p in raw_dir.rglob("*") if p.is_file() or p.is_symlink()]
    total_bytes = 0
    for p in entries:
        try:
            total_bytes += p.lstat().st_size
        except OSError:
            pass
    if args.dry_run:
        print(f"dry-run: would remove {len(entries)} file(s) ({total_bytes} bytes) from raw/")
        return 0
    removed = 0
    for p in entries:
        p.unlink()
        removed += 1
    for sub in sorted((p for p in raw_dir.rglob("*") if p.is_dir() and not p.is_symlink()), key=lambda p: len(p.parts), reverse=True):
        try:
            sub.rmdir()
        except OSError:
            pass
    print(f"pruned {removed} file(s) ({total_bytes} bytes) from raw/")
    return 0


def cmd_validate(args) -> int:
    run_dir = Path(args.run)
    state = validate_run(run_dir)
    errors = list(state["errors"])
    if getattr(args, "check_root", False):
        errors += check_skill_root(SKILL_DIR)
    if errors:
        return _print_errors(errors)
    warnings = collect_warnings(run_dir, state)
    if warnings:
        _print_errors(warnings, "warnings:")
        if getattr(args, "strict", False):
            return 1
    results, bugs = state["results"], state["bugs"]
    print(f"OK: {len(_case_ids(state['plan']))} cases, {_progress(state['plan'], results)}, bugs: {len(bugs)}")
    return 0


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


def _emit_output(text: str, out_path: str | None) -> None:
    if out_path:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(target.resolve())
    else:
        print(text, end="")


def cmd_report(args) -> int:
    run_dir = Path(args.run)
    state = validate_run(run_dir)
    if state["errors"]:
        return _print_errors(state["errors"], "fix these before rendering the report:")
    fmt = args.format
    if fmt == "md":
        text = render_report(run_dir, state["plan"], state["results"], state["bugs"], args.lang)
        default_name = "report.md"
    elif fmt == "json":
        text = render_json_report(run_dir, state["plan"], state["results"], state["bugs"])
        default_name = "report.json"
    else:
        text = render_junit_report(run_dir, state["plan"], state["results"], state["bugs"])
        default_name = "report.junit.xml"
    out = Path(args.out) if args.out else run_dir / default_name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(out.resolve())
    print(_progress(state["plan"], state["results"]) + f", bugs: {len(state['bugs'])}")
    return 0


def cmd_gate(args) -> int:
    run_dir = Path(args.run)
    state = validate_run(run_dir)
    if state["errors"]:
        return _print_errors(state["errors"], "gate failed (invalid run):")
    m = _compute_metrics(state["plan"], state["results"])
    bugs = state["bugs"]
    violations: list[str] = []

    if args.max_failed is not None and m["counts"]["failed"] > args.max_failed:
        violations.append(f"failed cases {m['counts']['failed']} > --max-failed {args.max_failed}")
    if args.max_blocked is not None and m["counts"]["blocked"] > args.max_blocked:
        violations.append(f"blocked cases {m['counts']['blocked']} > --max-blocked {args.max_blocked}")
    if args.min_coverage is not None:
        cov = m["coverage_num"] if m["coverage_num"] is not None else 0.0
        if cov < args.min_coverage:
            violations.append(f"coverage {cov:.1f}% < --min-coverage {args.min_coverage:g}%")
    if args.min_pass_rate is not None:
        if m["pass_rate_num"] is None:
            violations.append(f"pass rate undefined (0 decided cases) < --min-pass-rate {args.min_pass_rate:g}%")
        elif m["pass_rate_num"] < args.min_pass_rate:
            violations.append(f"pass rate {m['pass_rate_num']:.1f}% < --min-pass-rate {args.min_pass_rate:g}%")
    if args.fail_on_severity:
        blocked_sevs = {item.strip().lower() for item in args.fail_on_severity.split(",") if item.strip()}
        invalid = blocked_sevs - set(cs.SEVERITIES)
        if invalid:
            return _fail(
                f"unknown severity in --fail-on-severity: {', '.join(sorted(invalid))} "
                f"(allowed: {', '.join(cs.SEVERITIES)})",
                usage=True,
            )
        hits = [
            f"{bug_id} ({bug['severity']})"
            for bug_id, bug in sorted(bugs.items())
            if bug.get("severity", "").lower() in blocked_sevs
        ]
        if hits:
            violations.append(f"bugs matching severity ({', '.join(sorted(blocked_sevs))}): {', '.join(hits)}")

    if violations:
        return _print_errors(violations, "GATE FAIL:")
    print(
        f"GATE PASS: coverage={m['coverage']}, pass_rate={m['pass_rate']}, "
        f"failed={m['counts']['failed']}, blocked={m['counts']['blocked']}, bugs={len(bugs)}"
    )
    return 0


def cmd_export_cases(args) -> int:
    run_dir = Path(args.run)
    plan, errors = _load_plan(run_dir)
    if errors:
        return _print_errors(errors)
    results = _load_results(run_dir)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "External ID", "Name", "Priority", "Type", "Techniques",
        "Preconditions", "Steps", "Expected Result", "Status",
        "Source", "Requirement ID",
    ])
    for case in plan.get("cases") or []:
        if not isinstance(case, dict):
            continue
        cid = case.get("id", "")
        pre = "\n".join(case.get("preconditions") or [])
        steps = "\n".join(
            f"{idx}. {step['action']}" + (f" -> {step['expected']}" if step.get("expected") else "")
            for idx, step in enumerate(case.get("steps") or [], 1)
            if isinstance(step, dict) and step.get("action")
        )
        writer.writerow([
            cid,
            case.get("title", ""),
            case.get("priority", ""),
            case.get("type", "functional"),
            ",".join(case.get("technique") or []),
            pre,
            steps,
            case.get("expected", ""),
            results.get(cid, {}).get("status", NOT_RUN),
            case.get("source", ""),
            case.get("requirement_id", ""),
        ])
    _emit_output(buf.getvalue(), args.out)
    return 0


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


def cmd_export_bugs(args) -> int:
    run_dir = Path(args.run)
    bugs = _load_bugs(run_dir)
    if not bugs:
        _emit_output("Багов не найдено.\n" if args.format == "tracker-md" else "No bugs found.\n", args.out)
        return 0
    chunks = [_render_bug_export(bugs[bug_id], args.format) for bug_id in sorted(bugs)]
    _emit_output("\n---\n\n".join(chunks), args.out)
    return 0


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


def _find_chrome() -> str | None:
    """Return a Chrome/Chromium executable path if found in PATH or standard OS locations."""
    for name in ("chrome", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        candidates.append(str(Path(local_appdata) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


def cmd_doctor(args) -> int:
    ok = True
    try:
        node = subprocess.run(
            ["node", "--version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
        version = node.stdout.strip()
        major = int(version.lstrip("v").split(".")[0]) if version else 0
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        version, major = "", 0
    if major >= RECOMMENDED_NODE_MAJOR:
        print(f"[ok] node {version}")
    elif major >= MIN_NODE_MAJOR:
        print(
            f"[warn] node {version} (LTS supported, but Node.js {RECOMMENDED_NODE_MAJOR}+ is recommended "
            "for upcoming compatibility)"
        )
    else:
        ok = False
        print(
            f"[FAIL] node {version or 'not found'} — playwright-cli needs Node.js {MIN_NODE_MAJOR}+ "
            f"(Node.js {RECOMMENDED_NODE_MAJOR}+ recommended)"
        )

    try:
        import pw
    except ImportError as exc:
        ok = False
        print(f"[FAIL] playwright-cli launcher scripts/pw.py could not be imported: {exc}")
        pw = None

    if pw is not None:
        try:
            cmd, desc = pw.resolve_cli()
        except FileNotFoundError as exc:
            ok = False
            print(f"[FAIL] playwright-cli not found: {exc}")
        else:
            cli = None
            error_detail = ""
            try:
                # The first call may download the pinned package into the npm cache.
                cli = pw.run_cli(["--version"], capture_output=True, timeout=600)
                version = cli.stdout.strip().splitlines()[-1] if cli.stdout.strip() else ""
            except (OSError, subprocess.SubprocessError) as exc:
                version = ""
                error_detail = str(exc)
            if cli is not None and cli.returncode == 0 and version:
                print(f"[ok] playwright-cli {version} via {desc}")
                if sys.platform == "win32" and "via npx" in desc:
                    print('[tip] Windows speed: run "npm install -g @playwright/cli@0.1.27" to skip per-command npx overhead')
            else:
                ok = False
                if not error_detail and cli is not None:
                    output = (cli.stderr or "").strip() or (cli.stdout or "").strip()
                    first_lines = "; ".join(line.strip() for line in output.splitlines()[:3] if line.strip())
                    if cli.returncode != 0:
                        error_detail = f"exit {cli.returncode}: {first_lines}" if first_lines else f"exit {cli.returncode}"
                    else:
                        error_detail = f"empty version output ({first_lines})" if first_lines else "empty version output"
                print(f"[FAIL] playwright-cli check failed via {desc}: {error_detail or 'unknown error'}")

    chrome = _find_chrome()
    if chrome:
        print(f"[ok] chrome {chrome}")
    else:
        print("[warn] chrome not found in standard paths (run install-browser if needed)")
    return 0 if ok else 1


def _bug_match_key(bug: dict) -> tuple[str, str]:
    return ((bug.get("case_id") or "").strip(), (bug.get("title") or "").strip().lower())


def compute_run_diff(run_a: Path, run_b: Path) -> tuple[dict, list[str]]:
    """Compare two run directories and return (diff_dict, errors)."""
    plan_a, err_a = _load_plan(run_a)
    plan_b, err_b = _load_plan(run_b)
    errors = [f"run_a: {e}" for e in err_a] + [f"run_b: {e}" for e in err_b]
    if errors:
        return {}, errors

    res_a, res_b = _load_results(run_a), _load_results(run_b)
    bugs_a, bugs_b = _load_bugs(run_a), _load_bugs(run_b)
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
            "run_id": plan_a.get("run_id") or run_a.name,
            "total": m_a["total"],
            "passed": m_a["counts"]["passed"],
            "failed": m_a["counts"]["failed"],
            "blocked": m_a["counts"]["blocked"],
            "bugs": len(bugs_a),
            "coverage_pct": cov_a,
            "pass_rate_pct": pr_a,
        },
        "current": {
            "run_id": plan_b.get("run_id") or run_b.name,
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
    return diff, []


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


def cmd_diff(args) -> int:
    diff, errors = compute_run_diff(Path(args.run_a), Path(args.run_b))
    if errors:
        return _print_errors(errors)

    rendered = (
        json.dumps(diff, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_diff_md(diff)
    )
    _emit_output(rendered, args.out)

    if args.fail_on_regression:
        severe_new = [b for b in diff["new_bugs"] if b.get("severity") in ("critical", "major")]
        if diff["regressions"] or diff["new_failures"] or severe_new:
            reasons: list[str] = []
            if diff["regressions"]:
                reasons.append(f"regressions: {', '.join(x['id'] for x in diff['regressions'])}")
            if diff["new_failures"]:
                reasons.append(f"new failures: {', '.join(x['id'] for x in diff['new_failures'])}")
            if severe_new:
                reasons.append(
                    "new critical/major bugs: " + ", ".join(f"{b['id']} ({b['severity']})" for b in severe_new)
                )
            return _print_errors(reasons, "DIFF FAIL:")
    return 0


def cmd_sync_bugs(args) -> int:
    run_dir = Path(args.run)
    bugs = _load_bugs(run_dir)
    if not bugs:
        print(json.dumps([], ensure_ascii=False, indent=2))
        return 0
    try:
        import sync as sync_mod
    except ImportError as exc:
        return _fail(f"cannot import scripts/sync.py: {exc}")
    only = {item.strip() for item in args.only.split(",") if item.strip()} if args.only else None
    results, code = sync_mod.sync_bugs(
        run_dir,
        bugs,
        provider=args.provider,
        target=args.target or "",
        dry_run=args.dry_run,
        force=args.force,
        only=only,
        redact=redact_secrets,
    )
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return code


def _infer_pw_cwd(pw_args: list[str]) -> tuple[list[str], Path | None]:
    """Strip optional `--run <dir>` before forwarding, or infer `<run_dir>/raw` from `--config`."""
    args = list(pw_args)
    if len(args) >= 2 and args[0] == "--run":
        raw_dir = Path(args[1]).resolve() / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        return args[2:], raw_dir
    for idx, token in enumerate(args):
        cfg_val = None
        if token == "--config" and idx + 1 < len(args):
            cfg_val = args[idx + 1]
        elif token.startswith("--config="):
            cfg_val = token.split("=", 1)[1]
        if cfg_val:
            cfg_path = Path(cfg_val).resolve()
            if cfg_path.parent.name == "meta":
                raw_dir = cfg_path.parent.parent / "raw"
                raw_dir.mkdir(parents=True, exist_ok=True)
                return args, raw_dir
            if cfg_path.parent.is_dir() and (cfg_path.parent / "raw").is_dir():
                return args, cfg_path.parent / "raw"
    return args, None


def main(argv=None) -> int:
    _configure_stdio()
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list and args_list[0] == "pw":
        try:
            import pw
        except ImportError as exc:
            return _fail(f"cannot import scripts/pw.py: {exc}")
        pw_args, pw_cwd = _infer_pw_cwd(args_list[1:])
        return pw.main(pw_args, cwd=pw_cwd)

    parser = argparse.ArgumentParser(prog="webtest.py", description="Keep a web-test run and build its report.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    new = commands.add_parser("new", help="create a run directory with an empty plan")
    new.add_argument("--url", required=True, help="address of the site under test")
    new.add_argument("--title", help="short name, used in the run directory name and the report")
    new.add_argument("--out", help="parent directory for runs (default: $WEBTEST_RUNS_DIR or ./web-test-runs)")
    new.add_argument("--input-type", choices=cs.INPUT_TYPES, default="url")
    new.set_defaults(func=cmd_new)

    result = commands.add_parser("result", help="record a case verdict")
    result.add_argument("run")
    result.add_argument("case_id")
    result.add_argument("status", choices=cs.STATUSES)
    result.add_argument("--actual", help="what was observed (required for failed)")
    result.add_argument("--evidence", nargs="+", help="evidence files: screenshots, snapshots, logs")
    result.add_argument("--bug", action="append", help="linked bug id (repeatable)")
    result.add_argument("--note", help="reason for blocked/skipped or an extra remark")
    result.set_defaults(func=cmd_result)

    bug = commands.add_parser("bug", help="write a bug report")
    bug.add_argument("run")
    bug.add_argument("--id", help="bug id; next free B-NNN when omitted")
    bug.add_argument("--case", help="test case that revealed the bug")
    bug.add_argument("--title", required=True, help="where and what is broken")
    bug.add_argument("--severity", choices=cs.SEVERITIES, required=True)
    bug.add_argument("--priority", choices=cs.PRIORITIES, required=True)
    bug.add_argument("--type", choices=cs.BUG_TYPES, default="functional")
    bug.add_argument("--step", action="append", required=True, help="reproduction step (repeatable)")
    bug.add_argument("--expected", required=True)
    bug.add_argument("--actual", required=True)
    bug.add_argument("--evidence", nargs="+")
    bug.add_argument("--preconditions")
    bug.add_argument("--environment", help="override environment (defaults to plan.json environment)")
    bug.add_argument("--reproducibility", default="always")
    bug.add_argument("--workaround")
    bug.add_argument("--console-error", action="append", dest="console_errors", help="console line (repeatable)")
    bug.set_defaults(func=cmd_bug)

    status = commands.add_parser("status", help="list case statuses")
    status.add_argument("run")
    status.set_defaults(func=cmd_status)

    validate = commands.add_parser("validate", help="check plan, results, bugs and evidence files")
    validate.add_argument("run")
    validate.add_argument("--check-root", action="store_true", help="also fail if unexpected files exist in skill root")
    validate.add_argument("--strict", action="store_true", help="treat quality warnings as validation failures")
    validate.set_defaults(func=cmd_validate)

    batch = commands.add_parser("batch", help="run JSON list of playwright-cli steps in one live session")
    batch.add_argument("run", help="run directory (cwd for steps is set to <run>/raw)")
    batch.add_argument("steps", help="JSON file with steps list, or '-' for stdin")
    batch.add_argument("--session", default="webtest", help="named playwright-cli session (default: webtest)")
    batch.add_argument("--timeout", type=float, default=120, help="per-step timeout in seconds")
    batch.add_argument("--stop-on-error", action="store_true", help="stop on the first non-zero exit code")
    batch.add_argument("--keep-open", action="store_true", help="do not close the session when finished")
    batch.add_argument("--out", help="write JSON results to this file instead of stdout")
    batch.set_defaults(func=cmd_batch)

    report = commands.add_parser("report", help="render report from the run directory (md, json, or junit)")
    report.add_argument("run")
    report.add_argument("--lang", choices=sorted(LABELS), default="ru")
    report.add_argument("--format", choices=("md", "json", "junit"), default="md")
    report.add_argument("--out", help="output file (default: <run>/report.{md,json,junit.xml})")
    report.set_defaults(func=cmd_report)

    gate = commands.add_parser("gate", help="evaluate CI quality gate thresholds on a run directory")
    gate.add_argument("run")
    gate.add_argument("--max-failed", type=int, help="fail if failed cases exceed this count")
    gate.add_argument("--max-blocked", type=int, help="fail if blocked cases exceed this count")
    gate.add_argument("--min-coverage", type=float, help="fail if coverage %% is below this value")
    gate.add_argument("--min-pass-rate", type=float, help="fail if pass rate %% is below this value")
    gate.add_argument("--fail-on-severity", help="comma-separated bug severities that fail the gate")
    gate.set_defaults(func=cmd_gate)

    exp_cases = commands.add_parser("export-cases", help="export test cases to TestIT-compatible CSV")
    exp_cases.add_argument("run")
    exp_cases.add_argument("--format", choices=("testit-csv",), default="testit-csv")
    exp_cases.add_argument("--out", help="output file (stdout when omitted)")
    exp_cases.set_defaults(func=cmd_export_cases)

    exp_bugs = commands.add_parser("export-bugs", help="export bug reports to tracker or GitHub Markdown")
    exp_bugs.add_argument("run")
    exp_bugs.add_argument("--format", choices=("tracker-md", "github-md"), default="tracker-md")
    exp_bugs.add_argument("--out", help="output file (stdout when omitted)")
    exp_bugs.set_defaults(func=cmd_export_bugs)

    sync_bugs_cmd = commands.add_parser(
        "sync-bugs",
        help="sync bug reports to GitHub Issues, Yandex Tracker, or a TestIT/REST webhook",
    )
    sync_bugs_cmd.add_argument("run")
    sync_bugs_cmd.add_argument("--provider", choices=("github", "yandex-tracker", "webhook"), required=True)
    sync_bugs_cmd.add_argument("--target", help="owner/repo (github), queue key (yandex-tracker), or webhook URL")
    sync_bugs_cmd.add_argument("--dry-run", action="store_true", help="preview requests without calling the API")
    sync_bugs_cmd.add_argument("--force", action="store_true", help="re-send bugs already recorded in meta/sync-state.json")
    sync_bugs_cmd.add_argument("--only", help="comma-separated bug ids to sync (e.g. B-001,B-002)")
    sync_bugs_cmd.set_defaults(func=cmd_sync_bugs)

    prune = commands.add_parser("prune", help="remove temporary files from <run>/raw/")
    prune.add_argument("run")
    prune.add_argument("--keep-failed-only", action="store_true", help="keep raw/ intact if any case is failed or blocked")
    prune.add_argument("--dry-run", action="store_true", help="report what would be removed without deleting")
    prune.set_defaults(func=cmd_prune)

    diff = commands.add_parser("diff", help="compare two runs and report regressions, fixes, and bug deltas")
    diff.add_argument("run_a", help="baseline run directory")
    diff.add_argument("run_b", help="current run directory")
    diff.add_argument("--format", choices=("md", "json"), default="md")
    diff.add_argument("--out", help="output file (stdout when omitted)")
    diff.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="exit 1 if new failures/regressions or new critical/major bugs appear",
    )
    diff.set_defaults(func=cmd_diff)

    doctor = commands.add_parser("doctor", help="check Node.js and playwright-cli availability")
    doctor.set_defaults(func=cmd_doctor)

    pw_cmd = commands.add_parser(
        "pw",
        add_help=False,
        help="forward arguments directly to playwright-cli via scripts/pw.py",
    )
    pw_cmd.set_defaults(func=lambda _args: 0)  # intercepted before argparse when argv[0] == "pw"

    args = parser.parse_args(args_list)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
