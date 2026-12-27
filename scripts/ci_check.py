#!/usr/bin/env python3
"""Platform-neutral CI verification script for the web-test skill.

Runs identically locally and inside GitHub Actions, GitLab CI, and Jenkins:
  1. unittest suite (zero external dependencies)
  2. skill root cleanliness (no stray files or __pycache__)
  3. line-ending policy matching .gitattributes

Optional flag:
  --browser-smoke   Start a local fixture HTTP server and run a real headless
                    browser smoke cycle (new -> batch -> validate -> report).

Exit codes: 0 = ok, 1 = failed check.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.dont_write_bytecode = True

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import webtest  # noqa: E402

LF_EXACT = ("scripts/pw", "Dockerfile", ".dockerignore", "LICENSE", "pyproject.toml", "Jenkinsfile")
LF_GLOBS = (
    "*.py",
    "scripts/*.py",
    "tests/*.py",
    "*.md",
    "docs/*.md",
    "docs/en/*.md",
    "docs/examples/*.md",
    "references/*.md",
    "references/en/*.md",
    "*.yml",
    "*.yaml",
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
    "*.json",
    "evals/*.json",
    "scripts/*.sh",
)
CRLF_GLOBS = ("scripts/*.cmd", "scripts/*.ps1")

SMOKE_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Smoke Fixture</title></head>
<body>
  <main><h1>Smoke Fixture</h1><p>Local browser smoke check.</p></main>
</body>
</html>
"""


def check_line_endings(skill_dir: Path = SKILL_DIR) -> list[str]:
    """Verify LF/CRLF line endings match .gitattributes."""
    errors: list[str] = []
    seen_lf: set[Path] = set()

    for rel in LF_EXACT:
        target = skill_dir / rel
        if target.is_file():
            seen_lf.add(target.resolve())
    for pattern in LF_GLOBS:
        for target in skill_dir.glob(pattern):
            if target.is_file():
                seen_lf.add(target.resolve())

    for target in sorted(seen_lf):
        data = target.read_bytes()
        rel = target.relative_to(skill_dir.resolve()).as_posix()
        if b"\r\n" in data:
            errors.append(f"eol: {rel} must use LF, found CRLF")
        elif b"\r" in data:
            errors.append(f"eol: {rel} must use LF, found lone CR")

    seen_crlf: set[Path] = set()
    for pattern in CRLF_GLOBS:
        for target in skill_dir.glob(pattern):
            if target.is_file():
                seen_crlf.add(target.resolve())

    for target in sorted(seen_crlf):
        data = target.read_bytes()
        rel = target.relative_to(skill_dir.resolve()).as_posix()
        stripped = data.replace(b"\r\n", b"")
        if b"\n" in stripped or b"\r" in stripped:
            errors.append(f"eol: {rel} must use CRLF, found LF or lone CR")

    return errors


def check_root(skill_dir: Path = SKILL_DIR) -> list[str]:
    """Check skill root cleanliness and bytecode caches."""
    return webtest.check_skill_root(skill_dir)


def run_unit_tests(skill_dir: Path = SKILL_DIR) -> int:
    """Run stdlib unittest discovery."""
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=str(skill_dir),
    )
    return proc.returncode


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


def run_browser_smoke(skill_dir: Path = SKILL_DIR) -> int:
    """Run a real headless Chrome smoke cycle against a local temporary HTML fixture."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        site_dir = tmp / "site"
        runs_dir = tmp / "runs"
        site_dir.mkdir()
        runs_dir.mkdir()
        (site_dir / "index.html").write_text(SMOKE_HTML, encoding="utf-8")

        handler = functools.partial(_QuietHandler, directory=str(site_dir))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{port}/index.html"
            rc = webtest.main(["new", "--url", url, "--title", "CI Smoke", "--out", str(runs_dir)])
            if rc != 0:
                print("ERROR: webtest new failed", file=sys.stderr)
                return 1
            run_dir = next(path for path in runs_dir.iterdir() if path.is_dir())
            plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
            plan["design"] = [{"technique": "smoke", "applied_to": "local fixture", "cases": ["TC-001"]}]
            plan["cases"] = [
                {
                    "id": "TC-001",
                    "title": "Fixture opens with expected title",
                    "priority": "P0",
                    "technique": ["smoke"],
                    "type": "functional",
                    "steps": [{"action": f"Open {url}"}],
                    "expected": "Title is 'Smoke Fixture' and h1 is 'Smoke Fixture'",
                }
            ]
            (run_dir / "plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

            shot = run_dir / "evidence" / "screenshots" / "TC-001_01_fixture.png"
            steps_file = tmp / "steps.json"
            steps_file.write_text(
                json.dumps([
                    {"id": "open", "args": ["open", url, "--config", str(run_dir / "meta" / "cli.config.json")]},
                    {"id": "title", "args": ["eval", "document.title"], "raw": True, "expect_contains": "Smoke Fixture"},
                    {"id": "shot", "args": ["screenshot", f"--filename={shot}"]},
                ]),
                encoding="utf-8",
            )
            rc = webtest.main(["batch", str(run_dir), str(steps_file), "--session", "ci-smoke", "--stop-on-error"])
            if rc != 0 or not shot.is_file():
                print("ERROR: browser smoke batch failed or screenshot missing", file=sys.stderr)
                return 1

            rc = webtest.main([
                "result", str(run_dir), "TC-001", "passed",
                "--actual", "Title is 'Smoke Fixture'", "--evidence", str(shot),
            ])
            if rc != 0:
                return 1
            rc = webtest.main(["validate", str(run_dir), "--check-root", "--strict"])
            if rc != 0:
                return 1
            rc = webtest.main(["report", str(run_dir), "--format", "md"])
            if rc != 0 or not (run_dir / "report.md").is_file():
                return 1
            print("OK: browser smoke passed")
            return 0
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


def run_optional_linters(skill_dir: Path = SKILL_DIR) -> int:
    """Run ruff / mypy if installed on PATH; skip gracefully when absent."""
    import shutil

    failed = False
    for tool, args in (("ruff", ["check", "scripts", "tests"]), ("mypy", ["scripts"])):
        exe = shutil.which(tool)
        if not exe:
            print(f"[skip] {tool} not installed")
            continue
        proc = subprocess.run([exe, *args], cwd=str(skill_dir))
        if proc.returncode != 0:
            failed = True
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Platform-neutral CI checks for web-test.")
    parser.add_argument(
        "--browser-smoke",
        action="store_true",
        help="also run a real headless Chrome smoke test against a local HTML fixture",
    )
    parser.add_argument(
        "--lint",
        action="store_true",
        help="run ruff/mypy when installed on PATH",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="skip unittest discovery (run root and line-ending checks only)",
    )
    args = parser.parse_args(argv)

    failed = False
    if not args.skip_tests:
        if run_unit_tests(SKILL_DIR) != 0:
            failed = True

    if args.lint:
        if run_optional_linters(SKILL_DIR) != 0:
            failed = True

    errors = check_root(SKILL_DIR) + check_line_endings(SKILL_DIR)
    if errors:
        failed = True
        print("CI check errors:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
    else:
        print("OK: root clean and line endings match .gitattributes")

    if args.browser_smoke and not failed:
        if run_browser_smoke(SKILL_DIR) != 0:
            failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
