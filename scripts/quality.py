"""Run-directory validation, quality warnings, dossier freshness, and root hygiene."""
from __future__ import annotations

import datetime
import re
from pathlib import Path

import case_structure as cs

ALLOWED_RUN_ENTRIES = frozenset({
    "plan.json", "report.md", "report.json", "report.junit.xml", "diff.md", "diff.json",
    "observations.md", "meta", "results", "bugs", "evidence", "raw", "exports",
})
ALLOWED_EVIDENCE_DIRS = frozenset({"screenshots", "snapshots", "logs"})
ALLOWED_SKILL_ROOT_ENTRIES = frozenset({
    "SKILL.md", "README.md", "README.en.md", "LICENSE", "CHANGELOG.md", "CONTRIBUTING.md",
    "pyproject.toml", ".git", ".gitattributes", ".gitignore", ".dockerignore",
    ".github", ".gitlab-ci.yml", "Jenkinsfile", "Dockerfile", "docker-compose.yml",
    "docs", "evals", "references", "scripts", "tests", "web-test-runs",
})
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
_DOSSIER_DATE_RE = re.compile(r"Проверено\s+(\d{2})\.(\d{2})\.(\d{4})")


def load_plan(run_dir: Path) -> tuple[dict, list[str]]:
    plan, errors = cs.load_json(run_dir / "plan.json")
    if not errors and not isinstance(plan, dict):
        errors = ["plan.json: must contain a JSON object"]
    return (plan if isinstance(plan, dict) else {}), errors


def case_ids(plan: dict) -> list[str]:
    cases = plan.get("cases")
    if not isinstance(cases, list):
        return []
    return [case["id"] for case in cases if isinstance(case, dict) and isinstance(case.get("id"), str)]


def missing_evidence(run_dir: Path, paths, where: str) -> list[str]:
    errors: list[str] = []
    for item in paths or []:
        target = Path(item)
        if not target.is_absolute():
            target = run_dir / target
        if not target.is_file():
            errors.append(f"{where}: evidence file not found: {item}")
    return errors


def check_dossier_freshness(
    skill_dir: Path,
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
    skill_dir: Path,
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


def check_skill_root(skill_dir: Path) -> list[str]:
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
    state: dict = {"plan": None, "results": {}, "bugs": {}, "errors": []}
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
    plan, plan_errors = load_plan(run_dir)
    errors += plan_errors
    if errors and state["plan"] is None and plan_errors:
        return state
    state["plan"] = plan
    errors += cs.validate_plan(plan)
    cids = set(case_ids(plan))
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
        if case_id not in cids:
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
        errors += missing_evidence(run_dir, result.get("evidence"), f"results/{case_id}.json")
    for bug_id, bug in state["bugs"].items():
        case_id = bug.get("case_id")
        if case_id and case_id not in cids:
            errors.append(f"bugs/{bug_id}.json: case {case_id} is not in plan.json")
        result = state["results"].get(case_id) if case_id else None
        if result and result.get("status") == "failed" and bug_id not in result.get("bug_ids", []):
            errors.append(f"bugs/{bug_id}.json: {case_id} is failed but does not link this bug back")
        errors += missing_evidence(run_dir, bug.get("evidence"), f"bugs/{bug_id}.json")
    return state
