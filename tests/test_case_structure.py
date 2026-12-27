"""Tests for the web-test case structure: validators in scripts/case_structure.py,
the run workflow in scripts/webtest.py, and the cross-platform launcher in scripts/pw.py.

Run from the skill directory (zero third-party dependencies, keeps the folder free of cache directories):
  python -B -m unittest discover -s tests -v

Also works with pytest:
  python -B -m pytest tests -q -p no:cacheprovider
"""
import contextlib
import csv
import datetime
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import case_structure as cs  # noqa: E402
import pw  # noqa: E402
import webtest  # noqa: E402


def valid_case(**overrides):
    """A minimal valid test case; keyword arguments override or add fields."""
    case = {
        "id": "TC-001",
        "title": "Login with valid credentials",
        "priority": "P0",
        "technique": ["use_case"],
        "type": "functional",
        "preconditions": ["Login page is open"],
        "data": {"username": "standard_user", "password": "secret_sauce"},
        "steps": [
            {"action": "Fill 'Username' with standard_user"},
            {"action": "Click 'Login'", "expected": "Inventory page opens"},
        ],
        "expected": "URL ends with /inventory.html and the header shows 'Products'",
    }
    case.update(overrides)
    return case


def valid_plan(**overrides):
    plan = {
        "schema_version": 1,
        "run_id": "2026-12-24-example",
        "created_at": "2026-12-24T12:00:00+03:00",
        "title": "Example",
        "url": "https://www.saucedemo.com/",
        "input_type": "url",
        "scope": {"in": ["login"], "out": ["checkout"]},
        "assumptions": [],
        "environment": {"browser": "Chrome"},
        "design": [{"technique": "use_case", "applied_to": "login form", "cases": ["TC-001"]}],
        "cases": [valid_case()],
    }
    plan.update(overrides)
    return plan


def valid_result(**overrides):
    result = {"case_id": "TC-001", "status": "passed", "evidence": ["evidence/TC-001_01.png"]}
    result.update(overrides)
    return result


def valid_bug(**overrides):
    bug = {
        "id": "B-001",
        "title": "Login: button does nothing",
        "severity": "major",
        "priority": "P1",
        "type": "functional",
        "case_id": "TC-001",
        "steps": ["Open /", "Click Login"],
        "expected": "Catalog opens",
        "actual": "Nothing happens",
    }
    bug.update(overrides)
    return bug


def make_run(tmp_path: Path) -> Path:
    """Create a run directory with a two-case plan and one evidence file."""
    out = str(tmp_path / "runs")
    assert webtest.main(["new", "--url", "https://www.saucedemo.com/", "--title", "Smoke", "--out", out]) == 0
    run_dir = next(path for path in tmp_path.joinpath("runs").iterdir() if path.is_dir())
    plan = valid_plan()
    plan["cases"] = [valid_case(), valid_case(id="TC-002", title="Sort by price")]
    plan["design"][0]["cases"] = ["TC-001", "TC-002"]
    (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return run_dir


def add_evidence(run_dir: Path, name: str = "TC-001_01.png", subdir: str = "screenshots") -> Path:
    path = run_dir / "evidence" / subdir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG fake image")
    return path


class _TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)


class TestPlan(unittest.TestCase):
    def test_valid_plan_has_no_errors(self):
        self.assertEqual(cs.validate_plan(valid_plan()), [])

    def test_required_fields(self):
        for key in ("title", "url", "input_type", "cases", "design"):
            with self.subTest(key=key):
                plan = valid_plan()
                del plan[key]
                self.assertTrue(any(f"plan.{key}: is required" in error for error in cs.validate_plan(plan)))

    def test_cases_must_not_be_empty(self):
        errors = cs.validate_plan(valid_plan(cases=[]))
        self.assertIn("plan.cases: must be a non-empty list of test cases", errors)

    def test_input_type_is_an_enum(self):
        errors = cs.validate_plan(valid_plan(input_type="guess"))
        self.assertTrue(any("plan.input_type: must be one of url, test_case" in error for error in errors))

    def test_duplicate_case_ids_are_rejected(self):
        plan = valid_plan(cases=[valid_case(), valid_case(title="Same id")])
        self.assertIn("plan.cases: duplicate id TC-001", cs.validate_plan(plan))

    def test_design_must_reference_existing_cases(self):
        plan = valid_plan(design=[{"technique": "smoke", "applied_to": "login", "cases": ["TC-009"]}])
        self.assertIn("plan.design[0].cases: unknown case TC-009", cs.validate_plan(plan))

    def test_design_technique_must_be_known(self):
        plan = valid_plan(design=[{"technique": "bva", "applied_to": "postal code", "cases": ["TC-001"]}])
        self.assertTrue(any("plan.design[0].technique: must be one of" in error for error in cs.validate_plan(plan)))

    def test_case_technique_must_be_described_in_design(self):
        plan = valid_plan(cases=[valid_case(technique=["boundary_value"])])
        errors = cs.validate_plan(plan)
        self.assertIn("plan.cases[0].technique: boundary_value is not described in plan.design", errors)
        plan["design"].append({"technique": "boundary_value", "applied_to": "postal code", "cases": ["TC-001"]})
        self.assertEqual(cs.validate_plan(plan), [])

    def test_plan_must_be_an_object(self):
        self.assertEqual(cs.validate_plan([]), ["plan: must be a JSON object"])


class TestCaseStructure(unittest.TestCase):
    def test_valid_case_has_no_errors(self):
        self.assertEqual(cs.validate_case(valid_case()), [])

    def test_id_format(self):
        for case_id in ("TC-1", "TC-001a", "CASE-001", 1):
            with self.subTest(case_id=case_id):
                self.assertTrue(any("case.id: must be" in error for error in cs.validate_case(valid_case(id=case_id))))

    def test_required_fields(self):
        for key in ("title", "priority", "technique", "steps", "expected"):
            with self.subTest(key=key):
                case = valid_case()
                del case[key]
                self.assertTrue(any(f"case.{key}: is required" in error for error in cs.validate_case(case)))

    def test_priority_is_an_enum(self):
        for priority in ("P5", "High"):
            with self.subTest(priority=priority):
                self.assertTrue(
                    any("case.priority: must be one of" in error for error in cs.validate_case(valid_case(priority=priority)))
                )

    def test_null_priority_counts_as_missing(self):
        self.assertTrue(
            any("case.priority: is required" in error for error in cs.validate_case(valid_case(priority=None)))
        )

    def test_unknown_technique_lists_the_allowed_values(self):
        errors = cs.validate_case(valid_case(technique=["bva"]))
        self.assertTrue(
            any("case.technique: must be a non-empty list of techniques: smoke, use_case" in error for error in errors)
        )

    def test_step_needs_an_action(self):
        case = valid_case(steps=[{"expected": "Something happens"}])
        self.assertTrue(any("steps[0].action: is required" in error for error in cs.validate_case(case)))

    def test_step_expected_is_optional_but_not_empty(self):
        self.assertEqual(cs.validate_case(valid_case(steps=[{"action": "Click 'Login'"}])), [])
        errors = cs.validate_case(valid_case(steps=[{"action": "Click 'Login'", "expected": "   "}]))
        self.assertTrue(any("steps[0].expected: must be" in error for error in errors))

    def test_expected_must_be_observable_text(self):
        errors = cs.validate_case(valid_case(expected="   "))
        self.assertIn(
            "case.expected: must be a non-empty string: the observable end state that counts as a pass",
            errors,
        )

    def test_optional_fields_are_checked_when_present(self):
        case = valid_case(data="standard_user", preconditions="logged in", type="e2e")
        errors = cs.validate_case(case)
        self.assertTrue(any("case.data: must be a JSON object" in error for error in errors))
        self.assertTrue(any("case.preconditions: must be a list of strings" in error for error in errors))
        self.assertTrue(any("case.type: must be one of" in error for error in errors))

    def test_case_must_be_an_object(self):
        self.assertEqual(cs.validate_case("TC-001"), ["case: must be a JSON object"])


class TestResult(unittest.TestCase):
    def test_passed_result_needs_only_case_and_status(self):
        self.assertEqual(cs.validate_result({"case_id": "TC-001", "status": "passed"}), [])

    def test_failed_result_needs_actual_and_bugs(self):
        errors = cs.validate_result({"case_id": "TC-001", "status": "failed"})
        self.assertTrue(any("result.actual: is required" in error for error in errors))
        self.assertTrue(any("result.bug_ids: is required" in error for error in errors))

    def test_failed_result_with_actual_and_bug_is_valid(self):
        self.assertEqual(
            cs.validate_result(valid_result(status="failed", actual="Error box shown", bug_ids=["B-001"])),
            [],
        )

    def test_failed_result_rejects_empty_bug_list(self):
        errors = cs.validate_result(valid_result(status="failed", actual="Error box shown", bug_ids=[]))
        self.assertTrue(any("result.bug_ids: must be a non-empty list" in error for error in errors))

    def test_blocked_result_needs_a_reason(self):
        errors = cs.validate_result({"case_id": "TC-001", "status": "blocked"})
        self.assertIn("result: a blocked case needs `actual` or `note` with the reason", errors)
        self.assertEqual(cs.validate_result({"case_id": "TC-001", "status": "blocked", "note": "No credentials"}), [])

    def test_status_is_an_enum(self):
        errors = cs.validate_result(valid_result(status="pass"))
        self.assertTrue(any("result.status: must be one of" in error for error in errors))


class TestBug(unittest.TestCase):
    def test_valid_bug_has_no_errors(self):
        self.assertEqual(cs.validate_bug(valid_bug()), [])

    def test_required_fields(self):
        for key in ("title", "severity", "priority", "steps", "expected", "actual"):
            with self.subTest(key=key):
                bug = valid_bug()
                del bug[key]
                self.assertTrue(any(f"bug.{key}: is required" in error for error in cs.validate_bug(bug)))

    def test_out_of_scale_values_are_rejected(self):
        bug = valid_bug(severity="blocker", priority="High", id="BUG-1", case_id="TC-1")
        errors = cs.validate_bug(bug)
        self.assertTrue(any("bug.severity: must be one of" in error for error in errors))
        self.assertTrue(any("bug.priority: must be one of" in error for error in errors))
        self.assertTrue(any("bug.id: must be" in error for error in errors))
        self.assertTrue(any("bug.case_id: must be" in error for error in errors))

    def test_steps_must_be_a_non_empty_list(self):
        self.assertTrue(any("bug.steps: must be a non-empty list" in error for error in cs.validate_bug(valid_bug(steps=[]))))
        self.assertTrue(
            any("bug.steps: must be a non-empty list" in error for error in cs.validate_bug(valid_bug(steps="Open /")))
        )

    def test_bug_may_have_no_case(self):
        self.assertEqual(cs.validate_bug(valid_bug(case_id=None)), [])


class TestLoadJson(_TempDirTestCase):
    def test_missing_file(self):
        data, errors = cs.load_json(self.tmp_path / "nope.json")
        self.assertIsNone(data)
        self.assertEqual(errors, ["nope.json: file not found"])

    def test_broken_json(self):
        path = self.tmp_path / "plan.json"
        path.write_text("{not json", encoding="utf-8")
        data, errors = cs.load_json(path)
        self.assertIsNone(data)
        self.assertTrue(errors[0].startswith("plan.json: cannot read JSON"))

    def test_valid_file(self):
        path = self.tmp_path / "plan.json"
        path.write_text('{"a": 1}', encoding="utf-8")
        self.assertEqual(cs.load_json(path), ({"a": 1}, []))


class TestRunWorkflow(_TempDirTestCase):
    def test_new_creates_run_directory_with_empty_plan(self):
        self.assertEqual(
            webtest.main(["new", "--url", "https://www.saucedemo.com/", "--title", "Smoke", "--out", str(self.tmp_path)]),
            0,
        )
        run_dir = next(self.tmp_path.iterdir())
        self.assertRegex(run_dir.name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_www-saucedemo-com_smoke$")
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["url"], "https://www.saucedemo.com/")
        self.assertEqual(plan["cases"], [])
        self.assertEqual(plan["input_type"], "url")
        self.assertTrue(all((run_dir / name).is_dir() for name in ("meta", "evidence", "results", "bugs", "raw")))
        self.assertTrue(
            all((run_dir / "evidence" / sub).is_dir() for sub in ("screenshots", "snapshots", "logs"))
        )
        cfg = json.loads((run_dir / "meta" / "cli.config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["outputDir"], (run_dir / "raw").resolve().as_posix())
        self.assertEqual(cfg["filePaths"], "absolute")

    def test_new_uses_webtest_runs_dir_env_var(self):
        env_dir = self.tmp_path / "env_runs"
        with mock.patch.dict(os.environ, {"WEBTEST_RUNS_DIR": str(env_dir)}, clear=False):
            self.assertEqual(webtest.main(["new", "--url", "https://example.com/"]), 0)
        dirs = [p for p in env_dir.iterdir() if p.is_dir()]
        self.assertEqual(len(dirs), 1)
        self.assertRegex(dirs[0].name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_example-com$")

    def test_new_never_overwrites_an_existing_run(self):
        args = ["new", "--url", "https://example.com/", "--out", str(self.tmp_path)]
        fixed_now = datetime.datetime(2026, 12, 27, 13, 15, 0)
        with mock.patch.object(webtest.datetime, "datetime") as dt_mock:
            dt_mock.now.return_value = fixed_now
            self.assertEqual(webtest.main(args), 0)
            self.assertEqual(webtest.main(args), 0)
        names = sorted(path.name for path in self.tmp_path.iterdir())
        self.assertEqual(names, ["2026-12-27_13-15-00_example-com", "2026-12-27_13-15-00_example-com-2"])

    def test_result_records_a_passed_case(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = webtest.main([
                "result", str(run_dir), "TC-001", "passed", "--actual", "Inventory opened", "--evidence", str(shot),
            ])
        self.assertEqual(code, 0)
        result = json.loads((run_dir / "results" / "TC-001.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["evidence"], ["evidence/screenshots/TC-001_01.png"])
        self.assertIn("TC-001 passed — 1/2 executed: 1 passed", out.getvalue())

    def test_evidence_inside_the_run_is_stored_relative(self):
        run_dir = make_run(self.tmp_path)
        add_evidence(run_dir)
        old_cwd = os.getcwd()
        os.chdir(run_dir)
        # Registered after setUp's cleanup, so LIFO restores cwd before deleting tmp_path (required on Windows).
        self.addCleanup(os.chdir, old_cwd)
        self.assertEqual(
            webtest.main(["result", ".", "TC-001", "passed", "--evidence", "evidence/screenshots/TC-001_01.png"]),
            0,
        )
        result = json.loads((run_dir / "results" / "TC-001.json").read_text(encoding="utf-8"))
        self.assertEqual(result["evidence"], ["evidence/screenshots/TC-001_01.png"])

    def test_result_rejects_unknown_case(self):
        self.assertEqual(webtest.main(["result", str(make_run(self.tmp_path)), "TC-999", "passed"]), 2)

    def test_result_rejects_missing_evidence_file(self):
        run_dir = make_run(self.tmp_path)
        missing = str(self.tmp_path / "nope.png")
        self.assertEqual(webtest.main(["result", str(run_dir), "TC-001", "passed", "--evidence", missing]), 1)
        self.assertFalse((run_dir / "results" / "TC-001.json").exists())

    def test_failed_case_needs_actual(self):
        self.assertEqual(webtest.main(["result", str(make_run(self.tmp_path)), "TC-001", "failed"]), 2)

    def test_blocked_case_needs_a_reason(self):
        self.assertEqual(webtest.main(["result", str(make_run(self.tmp_path)), "TC-001", "blocked"]), 2)

    def test_passed_case_cannot_link_a_bug(self):
        args = ["result", str(make_run(self.tmp_path)), "TC-001", "passed", "--bug", "B-001"]
        self.assertEqual(webtest.main(args), 2)

    def test_empty_plan_does_not_pass_validation(self):
        run_dir = make_run(self.tmp_path)
        (run_dir / "plan.json").write_text("{}", encoding="utf-8")
        self.assertEqual(webtest.main(["validate", str(run_dir)]), 1)

    def test_passed_case_without_evidence_does_not_pass(self):
        run_dir = make_run(self.tmp_path)
        self.assertEqual(webtest.main(["result", str(run_dir), "TC-001", "passed", "--actual", "ok"]), 0)
        state = webtest.validate_run(run_dir)
        self.assertTrue(any("no evidence" in error for error in state["errors"]))

    def test_failed_case_needs_a_linked_bug(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        self.assertEqual(
            webtest.main([
                "result", str(run_dir), "TC-001", "failed", "--actual", "Error box shown",
                "--evidence", str(shot),
            ]),
            0,
        )
        state = webtest.validate_run(run_dir)
        self.assertTrue(any("bug" in error for error in state["errors"]))

    def test_bug_links_back_to_the_failed_case_and_heals_validation(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        webtest.main([
            "result", str(run_dir), "TC-001", "failed", "--actual", "Error box shown", "--evidence", str(shot),
        ])
        code = webtest.main([
            "bug", str(run_dir), "--case", "TC-001", "--title", "Login: button does nothing",
            "--severity", "major", "--priority", "P1", "--step", "Open /", "--step", "Click Login",
            "--expected", "Catalog opens", "--actual", "Nothing happens", "--evidence", str(shot),
        ])
        self.assertEqual(code, 0)
        bug = json.loads((run_dir / "bugs" / "B-001.json").read_text(encoding="utf-8"))
        self.assertEqual(bug["steps"], ["Open /", "Click Login"])
        self.assertEqual(bug["case_id"], "TC-001")
        result = json.loads((run_dir / "results" / "TC-001.json").read_text(encoding="utf-8"))
        self.assertEqual(result["bug_ids"], ["B-001"])
        self.assertEqual(webtest.main(["validate", str(run_dir)]), 0)

    def test_bug_created_before_result_is_linked_automatically(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        webtest.main([
            "bug", str(run_dir), "--case", "TC-002", "--title", "Sort: wrong order", "--severity", "minor",
            "--priority", "P2", "--step", "Choose price sort", "--expected", "Ascending", "--actual", "Default order",
        ])
        self.assertEqual(
            webtest.main([
                "result", str(run_dir), "TC-002", "failed", "--actual", "Default order",
                "--evidence", str(shot),
            ]),
            0,
        )
        result = json.loads((run_dir / "results" / "TC-002.json").read_text(encoding="utf-8"))
        self.assertEqual(result["bug_ids"], ["B-001"])
        self.assertEqual(webtest.main(["validate", str(run_dir)]), 0)

    def test_bug_ids_increase_and_reject_known_case_only(self):
        run_dir = make_run(self.tmp_path)
        base = ["--title", "T", "--severity", "minor", "--priority", "P3", "--step", "Do", "--expected", "A", "--actual", "B"]
        self.assertEqual(webtest.main(["bug", str(run_dir), "--id", "B-007", *base]), 0)
        self.assertEqual(webtest.main(["bug", str(run_dir), *base]), 0)
        self.assertEqual(sorted(path.name for path in (run_dir / "bugs").iterdir()), ["B-007.json", "B-008.json"])
        self.assertEqual(webtest.main(["bug", str(run_dir), "--case", "TC-999", *base]), 2)

    def test_report_renders_summary_and_bugs(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        webtest.main(["result", str(run_dir), "TC-001", "passed", "--actual", "Catalog opened", "--evidence", str(shot)])
        webtest.main(["result", str(run_dir), "TC-002", "failed", "--actual", "Wrong order", "--evidence", str(shot)])
        webtest.main([
            "bug", str(run_dir), "--case", "TC-002", "--title", "Sort: price order is wrong",
            "--severity", "major", "--priority", "P1", "--step", "Choose Price (low to high)",
            "--expected", "Ascending prices", "--actual", "Default order", "--evidence", str(shot),
            "--console-error", "[ERROR] sort failed",
        ])
        self.assertEqual(webtest.main(["report", str(run_dir)]), 0)
        text = (run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("| 2 | 2 | 1 | 1 | 0 | 0 | 0 | 100% | 50% |", text)
        self.assertIn("### B-001: Sort: price order is wrong", text)
        self.assertIn("[TC-001_01.png](evidence/screenshots/TC-001_01.png)", text)
        self.assertIn("`[ERROR] sort failed`", text)
        self.assertIn("## Применённые техники тест-дизайна", text)
        self.assertIn("use_case", text)
        self.assertEqual(webtest.main(["report", str(run_dir), "--lang", "en", "--out", str(self.tmp_path / "en.md")]), 0)
        self.assertIn("# Test report:", (self.tmp_path / "en.md").read_text(encoding="utf-8"))

    def test_report_counts_cases_without_verdict_as_not_executed(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        webtest.main(["result", str(run_dir), "TC-001", "passed", "--evidence", str(shot)])
        self.assertEqual(webtest.main(["report", str(run_dir)]), 0)
        self.assertIn("| 2 | 1 | 1 | 0 | 0 | 0 | 1 | 50% | 100% |", (run_dir / "report.md").read_text(encoding="utf-8"))

    def test_report_excludes_blocked_and_skipped_from_pass_rate(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["cases"].append(valid_case(id="TC-003", title="Blocked case"))
        plan["design"][0]["cases"].append("TC-003")
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        webtest.main(["result", str(run_dir), "TC-001", "passed", "--evidence", str(shot)])
        webtest.main(["result", str(run_dir), "TC-002", "blocked", "--note", "No creds"])
        webtest.main(["result", str(run_dir), "TC-003", "skipped", "--note", "Out of scope"])
        self.assertEqual(webtest.main(["report", str(run_dir)]), 0)
        self.assertIn("| 3 | 3 | 1 | 0 | 1 | 1 | 0 | 33% | 100% |", (run_dir / "report.md").read_text(encoding="utf-8"))

    def test_validate_rejects_stray_run_and_flat_evidence_files(self):
        run_dir = make_run(self.tmp_path)
        (run_dir / "stray.txt").write_text("oops", encoding="utf-8")
        (run_dir / "evidence" / "flat.png").write_bytes(b"\x89PNG")
        state = webtest.validate_run(run_dir)
        self.assertTrue(any("stray.txt" in error for error in state["errors"]))
        self.assertTrue(any("flat.png" in error for error in state["errors"]))

    def test_check_skill_root_flags_unexpected_entries_and_pycache(self):
        fake_root = self.tmp_path / "skill"
        (fake_root / "scripts" / "__pycache__").mkdir(parents=True)
        (fake_root / "SKILL.md").write_text("# skill\n", encoding="utf-8")
        (fake_root / "({src").write_text("", encoding="utf-8")
        errors = webtest.check_skill_root(fake_root)
        self.assertTrue(any("({src" in error for error in errors))
        self.assertTrue(any("__pycache__" in error for error in errors))

    def test_batch_runs_steps_in_raw_cwd_and_closes_session(self):
        run_dir = make_run(self.tmp_path)
        steps_file = self.tmp_path / "steps.json"
        steps_file.write_text(
            json.dumps([
                {"id": "open", "args": ["open", "https://example.com/"]},
                {"id": "title", "args": ["eval", "document.title"], "raw": True},
            ]),
            encoding="utf-8",
        )
        calls = []

        def fake_run_cli(args, *, cwd=None, capture_output=False, timeout=None):
            calls.append((list(args), Path(cwd) if cwd else None, capture_output))
            return subprocess.CompletedProcess(args, 0, stdout="ok\n", stderr="")

        out = io.StringIO()
        with mock.patch.object(pw, "run_cli", side_effect=fake_run_cli):
            with contextlib.redirect_stdout(out):
                code = webtest.main(["batch", str(run_dir), str(steps_file)])
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 3)  # 2 steps + close
        for _args, cwd, _cap in calls:
            self.assertEqual(cwd, (run_dir / "raw").resolve())
        self.assertEqual(calls[0][0], ["-s=webtest", "open", "https://example.com/"])
        self.assertEqual(calls[1][0], ["-s=webtest", "--raw", "eval", "document.title"])
        self.assertEqual(calls[2][0], ["-s=webtest", "close"])
        parsed = json.loads(out.getvalue())
        self.assertEqual([item["id"] for item in parsed], ["open", "title"])

    def test_report_refuses_to_render_an_invalid_run(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        webtest.main(["result", str(run_dir), "TC-001", "failed", "--actual", "Error box shown", "--evidence", str(shot)])
        self.assertEqual(webtest.main(["report", str(run_dir)]), 1)
        self.assertFalse((run_dir / "report.md").exists())

    def test_report_includes_observations(self):
        run_dir = make_run(self.tmp_path)
        (run_dir / "observations.md").write_text("Телеметрия отдаёт 401.\n", encoding="utf-8")
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["cases"] = plan["cases"][:1]
        plan["design"][0]["cases"] = ["TC-001"]
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        webtest.main(["result", str(run_dir), "TC-001", "skipped", "--note", "Not in this run"])
        self.assertEqual(webtest.main(["report", str(run_dir)]), 0)
        self.assertIn("Телеметрия отдаёт 401.", (run_dir / "report.md").read_text(encoding="utf-8"))

    def test_status_lists_every_case(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        webtest.main(["result", str(run_dir), "TC-001", "passed", "--evidence", str(shot)])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = webtest.main(["status", str(run_dir)])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("TC-001  P0   passed", text)
        self.assertIn("TC-002  P0   not_executed", text)
        self.assertIn("1/2 executed: 1 passed", text)


class TestPwLauncher(unittest.TestCase):
    def test_resolve_cli_prefers_env_var(self):
        with mock.patch.dict(os.environ, {"PLAYWRIGHT_CLI_BIN": "/custom/playwright-cli"}, clear=False):
            with mock.patch.object(pw.shutil, "which", return_value="/usr/bin/playwright-cli"):
                cmd, desc = pw.resolve_cli()
        self.assertEqual(cmd, ["/custom/playwright-cli"])
        self.assertIn("PLAYWRIGHT_CLI_BIN", desc)

    def test_resolve_cli_prefers_playwright_cli_over_npx(self):
        env = {"PLAYWRIGHT_CLI_BIN": ""}

        def fake_which(name):
            return {"playwright-cli": "C:/bin/playwright-cli.cmd", "npx": "C:/node/npx.cmd"}.get(name)

        with mock.patch.dict(os.environ, env, clear=False):
            with mock.patch.object(pw.shutil, "which", side_effect=fake_which):
                cmd, desc = pw.resolve_cli()
        self.assertEqual(cmd, ["C:/bin/playwright-cli.cmd"])
        self.assertIn("playwright-cli", desc)

    def test_resolve_cli_falls_back_to_npx_with_pinned_version(self):
        env = {"PLAYWRIGHT_CLI_BIN": ""}

        def fake_which(name):
            return {"npx": "C:/node/npx.cmd"}.get(name)

        with mock.patch.dict(os.environ, env, clear=False):
            with mock.patch.object(pw.shutil, "which", side_effect=fake_which):
                cmd, desc = pw.resolve_cli()
        self.assertEqual(cmd, ["C:/node/npx.cmd", "--yes", pw.PINNED])
        self.assertIn(pw.PINNED, desc)
        self.assertIn("npx", desc)

    def test_resolve_cli_raises_when_none_available(self):
        env = {"PLAYWRIGHT_CLI_BIN": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            with mock.patch.object(pw.shutil, "which", return_value=None):
                with self.assertRaises(FileNotFoundError):
                    pw.resolve_cli()

    def test_main_forwards_args_without_shell_and_returns_exit_code(self):
        completed = subprocess.CompletedProcess(["stub"], returncode=42)
        args = ["-s=webtest", "open", "https://example.com/?a=1&b=2"]
        with mock.patch.object(pw, "resolve_cli", return_value=(["stub-cli"], "stub")):
            with mock.patch.object(pw.subprocess, "run", return_value=completed) as run_mock:
                code = pw.main(args)
        self.assertEqual(code, 42)
        run_mock.assert_called_once()
        call_args, call_kwargs = run_mock.call_args
        self.assertEqual(call_args[0], ["stub-cli", *args])
        self.assertIs(call_kwargs.get("shell"), False)

    def test_main_handles_file_not_found_gracefully(self):
        err = io.StringIO()
        with mock.patch.object(pw, "resolve_cli", side_effect=FileNotFoundError("no cli available")):
            with contextlib.redirect_stderr(err):
                code = pw.main(["--version"])
        self.assertEqual(code, 1)
        self.assertIn("no cli available", err.getvalue())


class TestWindowsSupport(_TempDirTestCase):
    def test_link_returns_relative_posix_inside_run_dir(self):
        run_dir = self.tmp_path / "run"
        shot = run_dir / "evidence" / "shot.png"
        self.assertEqual(webtest._link(run_dir, "evidence/shot.png"), "[shot.png](evidence/shot.png)")
        self.assertEqual(webtest._link(run_dir, str(shot)), "[shot.png](evidence/shot.png)")

    def test_link_returns_file_uri_for_external_absolute_path(self):
        run_dir = self.tmp_path / "run"
        external = self.tmp_path / "outside" / "shot.png"
        link = webtest._link(run_dir, str(external))
        self.assertEqual(link, f"[shot.png]({external.as_uri()})")
        self.assertTrue(link.startswith("[shot.png](file:///"))

    def test_configure_stdio_handles_streams_without_reconfigure(self):
        class BareStream:
            pass

        with mock.patch.object(sys, "stdout", BareStream()), mock.patch.object(sys, "stderr", BareStream()):
            webtest._configure_stdio()

    def test_configure_stdio_handles_reconfigure_value_error(self):
        class FailingStream:
            def reconfigure(self, **_kwargs):
                raise ValueError("I/O operation on closed file")

        with mock.patch.object(sys, "stdout", FailingStream()), mock.patch.object(sys, "stderr", FailingStream()):
            webtest._configure_stdio()

    def test_webtest_pw_passthrough_bypasses_argparse(self):
        with mock.patch.object(pw, "main", return_value=7) as pw_main_mock:
            code = webtest.main(["pw", "-s=webtest", "--version"])
        self.assertEqual(code, 7)
        pw_main_mock.assert_called_once_with(["-s=webtest", "--version"], cwd=None)

    def test_webtest_pw_run_flag_sets_cwd_to_raw(self):
        run_dir = make_run(self.tmp_path)
        with mock.patch.object(pw, "main", return_value=0) as pw_main_mock:
            code = webtest.main(["pw", "--run", str(run_dir), "-s=webtest", "--version"])
        self.assertEqual(code, 0)
        pw_main_mock.assert_called_once_with(["-s=webtest", "--version"], cwd=(run_dir / "raw").resolve())

    def test_build_cli_command_quotes_cmd_metacharacters(self):
        with mock.patch.object(pw, "resolve_cli", return_value=(["C:/tools/custom.cmd"], "custom")):
            with mock.patch.object(pw.sys, "platform", "win32"):
                target, desc = pw.build_cli_command(["eval", "a=>b", "https://example.com/?a=1&b=2"])
        self.assertEqual(desc, "custom")
        self.assertIsInstance(target, str)
        self.assertIn('"a=>b"', target)
        self.assertIn('"https://example.com/?a=1&b=2"', target)

    def test_cmd_doctor_success_does_not_use_sh(self):
        calls = []

        def fake_run(cmd, **_kwargs):
            calls.append(list(cmd))
            if cmd[0] == "node":
                return subprocess.CompletedProcess(cmd, 0, stdout="v26.1.0\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="0.1.27\n", stderr="")

        out = io.StringIO()
        with mock.patch.object(pw, "resolve_cli", return_value=(["npx.cmd", "--yes", pw.PINNED], f"{pw.PINNED} via npx")):
            with mock.patch.object(webtest.subprocess, "run", side_effect=fake_run):
                with mock.patch.object(pw.subprocess, "run", side_effect=fake_run):
                    with mock.patch.object(webtest, "_find_chrome", return_value="C:/Program Files/Google/Chrome/Application/chrome.exe"):
                        with contextlib.redirect_stdout(out):
                            code = webtest.cmd_doctor(None)
        self.assertEqual(code, 0)
        self.assertTrue(all(cmd[0] != "sh" for cmd in calls))
        text = out.getvalue()
        self.assertIn("[ok] node v26.1.0", text)
        self.assertIn("[ok] playwright-cli 0.1.27", text)
        self.assertIn("[ok] chrome", text)

    def test_cmd_doctor_failure_reports_real_stderr(self):
        calls = []

        def fake_run(cmd, **_kwargs):
            calls.append(list(cmd))
            if cmd[0] == "node":
                return subprocess.CompletedProcess(cmd, 0, stdout="v26.1.0\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="npm error ENOTFOUND registry.npmjs.org\n")

        out = io.StringIO()
        with mock.patch.object(pw, "resolve_cli", return_value=(["npx.cmd", "--yes", pw.PINNED], "npx")):
            with mock.patch.object(webtest.subprocess, "run", side_effect=fake_run):
                with mock.patch.object(pw.subprocess, "run", side_effect=fake_run):
                    with mock.patch.object(webtest, "_find_chrome", return_value=None):
                        with contextlib.redirect_stdout(out):
                            code = webtest.cmd_doctor(None)
        self.assertEqual(code, 1)
        self.assertTrue(all(cmd[0] != "sh" for cmd in calls))
        text = out.getvalue()
        self.assertIn("[FAIL]", text)
        self.assertIn("ENOTFOUND registry.npmjs.org", text)

    def test_cmd_doctor_failure_reports_resolve_exception(self):
        def fake_run(cmd, **_kwargs):
            if cmd[0] == "node":
                return subprocess.CompletedProcess(cmd, 0, stdout="v26.1.0\n", stderr="")
            raise AssertionError(f"unexpected subprocess call: {cmd}")

        out = io.StringIO()
        with mock.patch.object(pw, "resolve_cli", side_effect=FileNotFoundError("no npx on PATH")):
            with mock.patch.object(webtest.subprocess, "run", side_effect=fake_run):
                with mock.patch.object(pw.subprocess, "run", side_effect=fake_run):
                    with mock.patch.object(webtest, "_find_chrome", return_value=None):
                        with contextlib.redirect_stdout(out):
                            code = webtest.cmd_doctor(None)
        self.assertEqual(code, 1)
        self.assertIn("no npx on PATH", out.getvalue())

    def test_cmd_doctor_failure_reports_subprocess_os_error(self):
        def fake_run(cmd, **_kwargs):
            if cmd[0] == "node":
                return subprocess.CompletedProcess(cmd, 0, stdout="v26.1.0\n", stderr="")
            raise OSError("Access is denied")

        out = io.StringIO()
        with mock.patch.object(pw, "resolve_cli", return_value=(["C:/bad/npx.cmd", "--yes", pw.PINNED], "npx")):
            with mock.patch.object(webtest.subprocess, "run", side_effect=fake_run):
                with mock.patch.object(pw.subprocess, "run", side_effect=fake_run):
                    with mock.patch.object(webtest, "_find_chrome", return_value=None):
                        with contextlib.redirect_stdout(out):
                            code = webtest.cmd_doctor(None)
        self.assertEqual(code, 1)
        self.assertIn("Access is denied", out.getvalue())


class TestDocsContracts(unittest.TestCase):
    def test_techniques_match_test_design_md(self):
        doc = (SKILL_DIR / "references" / "test-design.md").read_text(encoding="utf-8")
        doc_techniques = re.findall(r"^\*\*`([a-z_]+)`\s+—", doc, flags=re.MULTILINE)
        self.assertEqual(len(doc_techniques), len(set(doc_techniques)), "duplicate techniques in test-design.md")
        self.assertEqual(set(doc_techniques), set(cs.TECHNIQUES))

    def test_evals_json_is_valid_and_complete(self):
        data, errors = cs.load_json(SKILL_DIR / "evals" / "evals.json")
        self.assertEqual(errors, [])
        self.assertIsInstance(data, dict)
        self.assertEqual(data.get("skill_name"), "web-test")
        evals = data.get("evals")
        self.assertIsInstance(evals, list)
        self.assertGreaterEqual(len(evals), 16)
        ids = []
        for entry in evals:
            for key in ("id", "category", "prompt", "expected_output"):
                self.assertIn(key, entry)
                self.assertTrue(entry[key])
            ids.append(entry["id"])
        self.assertEqual(len(ids), len(set(ids)), "duplicate eval ids")

    def test_tester_docs_exist_and_pass_root_check(self):
        self.assertTrue((SKILL_DIR / "README.md").is_file())
        self.assertTrue((SKILL_DIR / "docs" / "tester-guide.md").is_file())
        self.assertEqual(webtest.check_skill_root(SKILL_DIR), [])


class TestStage0Quality(_TempDirTestCase):
    def test_bug_inherits_environment_from_plan_and_allows_override(self):
        run_dir = make_run(self.tmp_path)
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["environment"] = {"os": "Windows 11", "browser": "Chrome"}
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        base = ["--title", "T", "--severity", "minor", "--priority", "P3", "--step", "Do", "--expected", "A", "--actual", "B"]
        self.assertEqual(webtest.main(["bug", str(run_dir), *base]), 0)
        self.assertEqual(webtest.main(["bug", str(run_dir), "--environment", "macOS, Safari", *base]), 0)
        b1 = json.loads((run_dir / "bugs" / "B-001.json").read_text(encoding="utf-8"))
        b2 = json.loads((run_dir / "bugs" / "B-002.json").read_text(encoding="utf-8"))
        self.assertEqual(b1["environment"], "os=Windows 11, browser=Chrome")
        self.assertEqual(b2["environment"], "macOS, Safari")

    def test_redact_secrets_masks_credentials_without_breaking_prose(self):
        raw = (
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc\n"
            "Authorization: Basic dXNlcjpwYXNz\n"
            "Set-Cookie: session=xyz123; HttpOnly\n"
            '{"password":"mySecretPassword","api_key":"sk-12345","user":"alice"}\n'
            "https://example.com/api?token=abc123&page=2\n"
            "Ввести логин standard_user"
        )
        redacted = webtest.redact_secrets(raw)
        for secret in ("eyJhbGciOiJIUzI1NiJ9.abc", "dXNlcjpwYXNz", "session=xyz123", "mySecretPassword", "sk-12345", "abc123"):
            self.assertNotIn(secret, redacted)
        self.assertIn('"user":"alice"', redacted)
        self.assertIn("page=2", redacted)
        self.assertIn("standard_user", redacted)

    def test_bug_redacts_console_errors_and_batch_redacts_output(self):
        run_dir = make_run(self.tmp_path)
        self.assertEqual(
            webtest.main([
                "bug", str(run_dir), "--title", "Auth leak", "--severity", "major", "--priority", "P1",
                "--step", "Login", "--expected", "No token leaked", "--actual", "Logged",
                "--console-error", "Authorization: Bearer super_secret_jwt",
            ]),
            0,
        )
        bug = json.loads((run_dir / "bugs" / "B-001.json").read_text(encoding="utf-8"))
        self.assertEqual(bug["console_errors"], ["Authorization: Bearer ***"])

        steps_file = self.tmp_path / "steps.json"
        steps_file.write_text(json.dumps([{"id": "req", "args": ["requests"]}]), encoding="utf-8")

        def fake_run_cli(args, **_kwargs):
            return subprocess.CompletedProcess(args, 0, stdout='{"access_token":"tok_999"}', stderr="Cookie: sid=555")

        out = io.StringIO()
        with mock.patch.object(pw, "run_cli", side_effect=fake_run_cli):
            with contextlib.redirect_stdout(out):
                code = webtest.main(["batch", str(run_dir), str(steps_file)])
        self.assertEqual(code, 0)
        self.assertNotIn("tok_999", out.getvalue())
        self.assertNotIn("sid=555", out.getvalue())
        self.assertIn("***", out.getvalue())

    def test_collect_warnings_detects_vague_atomicity_missing_shot_and_stale_dossier(self):
        run_dir = make_run(self.tmp_path)
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["cases"][0]["expected"] = "Всё работает корректно"
        plan["cases"][1]["expected"] = "a; b; c; d"
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        snap = add_evidence(run_dir, name="TC-001.yml", subdir="snapshots")
        webtest.main(["result", str(run_dir), "TC-001", "passed", "--evidence", str(snap)])

        fake_skill = self.tmp_path / "skill"
        (fake_skill / "references").mkdir(parents=True)
        (fake_skill / "references" / "old.md").write_text("Проверено 01.01.2026: старые данные\n", encoding="utf-8")

        state = webtest.validate_run(run_dir)
        self.assertEqual(state["errors"], [])
        warnings = webtest.collect_warnings(run_dir, state, skill_dir=fake_skill, today=datetime.date(2026, 12, 27))
        self.assertTrue(any("vague phrase" in w for w in warnings))
        self.assertTrue(any("atomicity" in w for w in warnings))
        self.assertTrue(any("no screenshot image" in w for w in warnings))
        self.assertTrue(any("old.md" in w and "dossier" in w for w in warnings))

    def test_validate_strict_fails_on_warnings_while_default_warns(self):
        run_dir = make_run(self.tmp_path)
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["cases"][0]["expected"] = "Страница работает корректно"
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

        err_normal = io.StringIO()
        with contextlib.redirect_stderr(err_normal):
            rc_normal = webtest.main(["validate", str(run_dir)])
        self.assertEqual(rc_normal, 0)
        self.assertIn("warnings:", err_normal.getvalue())

        err_strict = io.StringIO()
        with contextlib.redirect_stderr(err_strict):
            rc_strict = webtest.main(["validate", str(run_dir), "--strict"])
        self.assertEqual(rc_strict, 1)
        self.assertIn("vague phrase", err_strict.getvalue())


class TestStage1CI(_TempDirTestCase):
    def _build_mixed_run(self) -> Path:
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["environment"] = {"os": "Windows 11", "browser": "Chrome"}
        plan["cases"].append(valid_case(id="TC-003", title="Blocked checkout"))
        plan["design"][0]["cases"].append("TC-003")
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        webtest.main(["result", str(run_dir), "TC-001", "passed", "--actual", "OK", "--evidence", str(shot)])
        webtest.main(["result", str(run_dir), "TC-002", "failed", "--actual", "Wrong sort", "--evidence", str(shot)])
        webtest.main(["result", str(run_dir), "TC-003", "blocked", "--note", "No test card"])
        webtest.main([
            "bug", str(run_dir), "--case", "TC-002", "--title", "Sort broken",
            "--severity", "major", "--priority", "P1", "--step", "Open catalog",
            "--expected", "Ascending", "--actual", "Default order",
            "--evidence", str(shot),
            "--console-error", "Authorization: Bearer secret_tok",
        ])
        return run_dir

    def test_report_json_and_junit_formats(self):
        run_dir = self._build_mixed_run()
        self.assertEqual(webtest.main(["report", str(run_dir), "--format", "json"]), 0)
        data = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["summary"]["total"], 3)
        self.assertEqual(data["summary"]["passed"], 1)
        self.assertEqual(data["summary"]["failed"], 1)
        self.assertEqual(data["summary"]["blocked"], 1)
        self.assertEqual(data["summary"]["pass_rate_pct"], 50.0)
        self.assertEqual(data["summary"]["coverage_pct"], 66.7)
        self.assertNotIn("secret_tok", json.dumps(data))

        self.assertEqual(webtest.main(["report", str(run_dir), "--format", "junit"]), 0)
        root = ET.fromstring((run_dir / "report.junit.xml").read_text(encoding="utf-8"))
        self.assertEqual(root.tag, "testsuite")
        self.assertEqual(root.attrib["tests"], "3")
        self.assertEqual(root.attrib["failures"], "1")
        self.assertEqual(root.attrib["skipped"], "1")
        cases = root.findall("testcase")
        self.assertEqual(len(cases), 3)
        self.assertIsNotNone(cases[1].find("failure"))
        self.assertIsNotNone(cases[2].find("skipped"))
        # Generated report files remain valid inside run_dir.
        self.assertEqual(webtest.validate_run(run_dir)["errors"], [])

    def test_gate_passes_and_fails_on_thresholds(self):
        run_dir = self._build_mixed_run()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = webtest.main([
                "gate", str(run_dir), "--max-failed", "1", "--max-blocked", "1",
                "--min-coverage", "60", "--min-pass-rate", "50", "--fail-on-severity", "critical",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("GATE PASS", out.getvalue())

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc_fail = webtest.main([
                "gate", str(run_dir), "--max-failed", "0", "--max-blocked", "0",
                "--min-coverage", "80", "--min-pass-rate", "90", "--fail-on-severity", "major",
            ])
        self.assertEqual(rc_fail, 1)
        msg = err.getvalue()
        self.assertIn("GATE FAIL", msg)
        self.assertIn("--max-failed 0", msg)
        self.assertIn("--max-blocked 0", msg)
        self.assertIn("--min-coverage 80%", msg)
        self.assertIn("--min-pass-rate 90%", msg)
        self.assertIn("B-001 (major)", msg)

    def test_gate_rejects_unknown_severity(self):
        run_dir = self._build_mixed_run()
        self.assertEqual(webtest.main(["gate", str(run_dir), "--fail-on-severity", "blocker"]), 2)

    def test_export_cases_csv_and_export_bugs_md(self):
        run_dir = self._build_mixed_run()
        csv_path = run_dir / "exports" / "cases.csv"
        self.assertEqual(webtest.main(["export-cases", str(run_dir), "--format", "testit-csv", "--out", str(csv_path)]), 0)
        csv_text = csv_path.read_text(encoding="utf-8")
        self.assertIn("External ID,Name,Priority,Type,Techniques", csv_text)
        self.assertIn("TC-001", csv_text)
        self.assertIn("failed", csv_text)

        tr_path = run_dir / "exports" / "bugs_tracker.md"
        gh_path = run_dir / "exports" / "bugs_github.md"
        self.assertEqual(webtest.main(["export-bugs", str(run_dir), "--format", "tracker-md", "--out", str(tr_path)]), 0)
        self.assertEqual(webtest.main(["export-bugs", str(run_dir), "--format", "github-md", "--out", str(gh_path)]), 0)
        tr_text = tr_path.read_text(encoding="utf-8")
        gh_text = gh_path.read_text(encoding="utf-8")
        self.assertIn("| Серьёзность | major |", tr_text)
        self.assertIn("os=Windows 11, browser=Chrome", tr_text)
        self.assertNotIn("secret_tok", tr_text)
        self.assertIn("suggested labels: bug, severity:major", gh_text)
        self.assertNotIn("secret_tok", gh_text)
        self.assertEqual(webtest.validate_run(run_dir)["errors"], [])

    def test_ci_workflow_exists_and_covers_both_os(self):
        wf = SKILL_DIR / ".github" / "workflows" / "ci.yml"
        self.assertTrue(wf.is_file())
        text = wf.read_text(encoding="utf-8")
        self.assertIn("ubuntu-latest", text)
        self.assertIn("windows-latest", text)
        self.assertIn("python -B scripts/ci_check.py", text)
        self.assertIn("browser-smoke", text)


class TestStage2Features(_TempDirTestCase):
    def test_case_traceability_fields_validated(self):
        self.assertEqual(cs.validate_case(valid_case(source="PRD §2.1", requirement_id="REQ-12")), [])
        for bad in ("", "   ", 123):
            with self.subTest(source=bad):
                errors = cs.validate_case(valid_case(source=bad))
                self.assertTrue(any("case.source" in err for err in errors))
        for bad in ("", "   ", ["REQ-1"]):
            with self.subTest(requirement_id=bad):
                errors = cs.validate_case(valid_case(requirement_id=bad))
                self.assertTrue(any("case.requirement_id" in err for err in errors))

    def test_plan_ignore_fields_validated(self):
        valid = valid_plan(
            ignore_hosts=["events.backtrace.io", "cdn.example.net"],
            ignore_console_patterns=[r"analytics\.js", "favicon.ico"],
        )
        self.assertEqual(cs.validate_plan(valid), [])
        for bad in ("events.backtrace.io", [""], ["   "], [123]):
            with self.subTest(ignore_hosts=bad):
                errors = cs.validate_plan(valid_plan(ignore_hosts=bad))
                self.assertTrue(any("plan.ignore_hosts" in err for err in errors))
        for bad in ("analytics", [""], ["   "], [42]):
            with self.subTest(ignore_console_patterns=bad):
                errors = cs.validate_plan(valid_plan(ignore_console_patterns=bad))
                self.assertTrue(any("plan.ignore_console_patterns" in err for err in errors))

    def test_traceability_rendered_in_md_json_and_csv(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["cases"][0]["source"] = "PRD §2.1"
        plan["cases"][0]["requirement_id"] = "REQ-12"
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        webtest.main(["result", str(run_dir), "TC-001", "passed", "--actual", "OK", "--evidence", str(shot)])
        webtest.main(["result", str(run_dir), "TC-002", "passed", "--actual", "OK", "--evidence", str(shot)])

        self.assertEqual(webtest.main(["report", str(run_dir), "--lang", "ru"]), 0)
        ru_md = (run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("Источник", ru_md)
        self.assertIn("PRD §2.1", ru_md)
        self.assertIn("Требование", ru_md)
        self.assertIn("REQ-12", ru_md)

        en_path = run_dir / "exports" / "report_en.md"
        self.assertEqual(webtest.main(["report", str(run_dir), "--lang", "en", "--out", str(en_path)]), 0)
        en_md = en_path.read_text(encoding="utf-8")
        self.assertIn("Source", en_md)
        self.assertIn("PRD §2.1", en_md)
        self.assertIn("Requirement", en_md)
        self.assertIn("REQ-12", en_md)

        self.assertEqual(webtest.main(["report", str(run_dir), "--format", "json"]), 0)
        data = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["cases"][0]["source"], "PRD §2.1")
        self.assertEqual(data["cases"][0]["requirement_id"], "REQ-12")
        self.assertIsNone(data["cases"][1]["source"])
        self.assertIsNone(data["cases"][1]["requirement_id"])

        csv_path = run_dir / "exports" / "cases.csv"
        self.assertEqual(webtest.main(["export-cases", str(run_dir), "--format", "testit-csv", "--out", str(csv_path)]), 0)
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(
            rows[0],
            [
                "External ID", "Name", "Priority", "Type", "Techniques",
                "Preconditions", "Steps", "Expected Result", "Status",
                "Source", "Requirement ID",
            ],
        )
        self.assertEqual(rows[1][-2:], ["PRD §2.1", "REQ-12"])
        self.assertEqual(rows[2][-2:], ["", ""])

    def test_filter_noise_lines_hosts_regex_and_invalid_regex(self):
        raw = "\n".join([
            "[ERROR] https://EVENTS.BACKTRACE.IO/api/submit 401",
            "[debug] heartbeat ok",
            "literal [unclosed token noise",
            "[ERROR] checkout submit returned 500",
        ])
        self.assertEqual(webtest.filter_noise_lines(raw), (raw, 0))
        filtered, removed = webtest.filter_noise_lines(
            raw,
            ignore_hosts=["events.backtrace.io"],
            ignore_console_patterns=[r"\[debug\]\s+heartbeat", "[unclosed"],
        )
        self.assertEqual(removed, 3)
        self.assertEqual(filtered, "[ERROR] checkout submit returned 500")

    def test_batch_assertions_save_log_and_filter_noise(self):
        run_dir = make_run(self.tmp_path)
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan["ignore_hosts"] = ["events.backtrace.io"]
        plan["ignore_console_patterns"] = [r"third-party ping"]
        (run_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

        steps_file = self.tmp_path / "steps.json"
        steps_file.write_text(
            json.dumps([
                {
                    "id": "console_ok",
                    "args": ["console"],
                    "expect_contains": "real app error",
                    "expect_regex": r"status=50\d",
                    "save_log": "console_check.log",
                },
                {
                    "id": "assert_fail",
                    "args": ["eval", "1"],
                    "expect_contains": ["missing_token"],
                    "expect_regex": "[unclosed",
                },
                {"id": "after_fail", "args": ["eval", "2"]},
            ]),
            encoding="utf-8",
        )

        def fake_run_cli(args, **_kwargs):
            if "console" in args:
                stdout = (
                    "[ERROR] https://events.backtrace.io/api 401\n"
                    "third-party ping ok\n"
                    "[ERROR] real app error status=503\n"
                    "Authorization: Bearer super_secret_tok\n"
                )
                return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")
            return subprocess.CompletedProcess(args, 0, stdout="actual output\n", stderr="")

        out = io.StringIO()
        with mock.patch.object(pw, "run_cli", side_effect=fake_run_cli):
            with contextlib.redirect_stdout(out):
                code = webtest.main(["batch", str(run_dir), str(steps_file), "--stop-on-error"])
        self.assertEqual(code, 1)
        results = json.loads(out.getvalue())
        self.assertEqual([item["id"] for item in results], ["console_ok", "assert_fail"])

        first = results[0]
        self.assertEqual(first["assertions"], {"passed": True, "errors": []})
        self.assertEqual(first["filtered_lines"], 2)
        self.assertEqual(first["log_file"], "evidence/logs/console_check.log")
        saved = (run_dir / "evidence" / "logs" / "console_check.log").read_text(encoding="utf-8")
        self.assertIn("real app error", saved)
        self.assertNotIn("events.backtrace.io", saved)
        self.assertNotIn("third-party ping", saved)
        self.assertNotIn("super_secret_tok", saved)

        second = results[1]
        self.assertFalse(second["assertions"]["passed"])
        self.assertEqual(len(second["assertions"]["errors"]), 2)

    def test_batch_save_log_rejects_path_traversal(self):
        run_dir = make_run(self.tmp_path)
        outside = self.tmp_path / "abs_escape.log"
        for label, bad_path in (("rel_escape", "../escape.log"), ("abs_escape", str(outside))):
            with self.subTest(save_log=label):
                steps_file = self.tmp_path / f"{label}.json"
                steps_file.write_text(
                    json.dumps([{"id": label, "args": ["eval", "1"], "save_log": bad_path}]),
                    encoding="utf-8",
                )

                def fake_run_cli(args, **_kwargs):
                    return subprocess.CompletedProcess(args, 0, stdout="data\n", stderr="")

                err = io.StringIO()
                with mock.patch.object(pw, "run_cli", side_effect=fake_run_cli):
                    with contextlib.redirect_stderr(err):
                        code = webtest.main(["batch", str(run_dir), str(steps_file)])
                self.assertEqual(code, 2)
                self.assertIn("save_log", err.getvalue())
        self.assertFalse((run_dir / "evidence" / "escape.log").exists())
        self.assertFalse(outside.exists())

    def test_prune_dry_run_keep_failed_only_and_delete(self):
        run_dir = make_run(self.tmp_path)
        shot = add_evidence(run_dir)
        raw_top = run_dir / "raw" / "page.yml"
        raw_nested = run_dir / "raw" / "nested" / "console.log"
        raw_nested.parent.mkdir(parents=True, exist_ok=True)
        raw_top.write_text("snapshot: ok\n", encoding="utf-8")
        raw_nested.write_text("console log\n", encoding="utf-8")

        webtest.main(["result", str(run_dir), "TC-001", "failed", "--actual", "Broken", "--evidence", str(shot)])
        webtest.main([
            "bug", str(run_dir), "--case", "TC-001", "--title", "Broken button",
            "--severity", "major", "--priority", "P1", "--step", "Click",
            "--expected", "Works", "--actual", "Broken", "--evidence", str(shot),
        ])

        keep_out = io.StringIO()
        with contextlib.redirect_stdout(keep_out):
            self.assertEqual(webtest.main(["prune", str(run_dir), "--keep-failed-only"]), 0)
        self.assertTrue(raw_top.is_file())
        self.assertTrue(raw_nested.is_file())
        self.assertIn("kept", keep_out.getvalue().lower())

        dry_out = io.StringIO()
        with contextlib.redirect_stdout(dry_out):
            self.assertEqual(webtest.main(["prune", str(run_dir), "--dry-run"]), 0)
        self.assertTrue(raw_top.is_file())
        self.assertTrue(raw_nested.is_file())
        self.assertIn("dry", dry_out.getvalue().lower())

        self.assertEqual(webtest.main(["prune", str(run_dir)]), 0)
        self.assertTrue((run_dir / "raw").is_dir())
        self.assertEqual(list((run_dir / "raw").iterdir()), [])
        self.assertEqual(webtest.validate_run(run_dir)["errors"], [])

    def test_cmd_doctor_prints_windows_npx_tip_only_on_win32_npx(self):
        def fake_run(cmd, **_kwargs):
            if cmd[0] == "node":
                return subprocess.CompletedProcess(cmd, 0, stdout="v26.1.0\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="0.1.27\n", stderr="")

        def run_doctor(platform_name: str, desc: str) -> str:
            out = io.StringIO()
            with mock.patch.object(webtest.sys, "platform", platform_name):
                with mock.patch.object(pw, "resolve_cli", return_value=(["npx.cmd", "--yes", pw.PINNED], desc)):
                    with mock.patch.object(webtest.subprocess, "run", side_effect=fake_run):
                        with mock.patch.object(pw.subprocess, "run", side_effect=fake_run):
                            with mock.patch.object(webtest, "_find_chrome", return_value="C:/Chrome/chrome.exe"):
                                with contextlib.redirect_stdout(out):
                                    rc = webtest.cmd_doctor(None)
            self.assertEqual(rc, 0)
            return out.getvalue()

        win_npx = run_doctor("win32", f"{pw.PINNED} via npx (C:/node/npx.cmd)")
        self.assertIn("[tip] Windows speed:", win_npx)
        self.assertIn("npm install -g @playwright/cli@0.1.27", win_npx)

        win_global = run_doctor("win32", "playwright-cli (C:/bin/playwright-cli.cmd)")
        self.assertNotIn("[tip] Windows speed:", win_global)

        linux_npx = run_doctor("linux", f"{pw.PINNED} via npx (/usr/bin/npx)")
        self.assertNotIn("[tip] Windows speed:", linux_npx)


    def test_cmd_doctor_node_lts_warning_and_minimum(self):
        def run_with_node(ver: str) -> tuple[int, str]:
            def fake_run(cmd, **_kwargs):
                if cmd[0] == "node":
                    return subprocess.CompletedProcess(cmd, 0, stdout=f"{ver}\n", stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="0.1.27\n", stderr="")

            out = io.StringIO()
            with mock.patch.object(pw, "resolve_cli", return_value=(["playwright-cli"], "playwright-cli")):
                with mock.patch.object(webtest.subprocess, "run", side_effect=fake_run):
                    with mock.patch.object(pw.subprocess, "run", side_effect=fake_run):
                        with mock.patch.object(webtest, "_find_chrome", return_value="C:/Chrome/chrome.exe"):
                            with contextlib.redirect_stdout(out):
                                rc = webtest.cmd_doctor(None)
            return rc, out.getvalue()

        rc20, out20 = run_with_node("v20.18.0")
        self.assertEqual(rc20, 1)
        self.assertIn("[FAIL] node v20.18.0", out20)
        self.assertIn("Node.js 22+", out20)

        rc22, out22 = run_with_node("v22.12.0")
        self.assertEqual(rc22, 0)
        self.assertIn("[warn] node v22.12.0", out22)
        self.assertIn("26+", out22)

        rc24, out24 = run_with_node("v24.0.0")
        self.assertEqual(rc24, 0)
        self.assertIn("[warn] node v24.0.0", out24)

        rc26, out26 = run_with_node("v26.1.0")
        self.assertEqual(rc26, 0)
        self.assertIn("[ok] node v26.1.0", out26)
        self.assertNotIn("[warn] node", out26)


class TestDiffAndCI(_TempDirTestCase):
    def _make_pair(self) -> tuple[Path, Path]:
        base = self.tmp_path / "base"
        curr = self.tmp_path / "curr"
        base.mkdir()
        curr.mkdir()
        webtest.main(["new", "--url", "https://example.com/", "--title", "Base", "--out", str(base)])
        webtest.main(["new", "--url", "https://example.com/", "--title", "Curr", "--out", str(curr)])
        run_a = next(base.iterdir())
        run_b = next(curr.iterdir())

        plan_a = valid_plan(
            run_id="run-a",
            cases=[
                valid_case(id="TC-001", title="Home loads"),
                valid_case(id="TC-002", title="Old broken sort"),
                valid_case(id="TC-003", title="Removed case"),
            ],
        )
        plan_a["design"][0]["cases"] = ["TC-001", "TC-002", "TC-003"]
        (run_a / "plan.json").write_text(json.dumps(plan_a), encoding="utf-8")

        plan_b = valid_plan(
            run_id="run-b",
            cases=[
                valid_case(id="TC-001", title="Home loads"),
                valid_case(id="TC-002", title="Old broken sort"),
                valid_case(id="TC-004", title="New checkout check"),
            ],
        )
        plan_b["design"][0]["cases"] = ["TC-001", "TC-002", "TC-004"]
        (run_b / "plan.json").write_text(json.dumps(plan_b), encoding="utf-8")

        shot_a = add_evidence(run_a)
        shot_b = add_evidence(run_b)
        webtest.main(["result", str(run_a), "TC-001", "passed", "--actual", "ok", "--evidence", str(shot_a)])
        webtest.main(["result", str(run_a), "TC-002", "failed", "--actual", "wrong", "--evidence", str(shot_a)])
        webtest.main(["bug", str(run_a), "--case", "TC-002", "--title", "Sort order wrong", "--severity", "minor", "--priority", "P2", "--step", "Sort", "--expected", "Asc", "--actual", "Raw"])
        webtest.main(["result", str(run_a), "TC-003", "passed", "--actual", "ok", "--evidence", str(shot_a)])

        webtest.main(["result", str(run_b), "TC-001", "failed", "--actual", "500", "--evidence", str(shot_b)])
        webtest.main(["bug", str(run_b), "--case", "TC-001", "--title", "Home returns 500", "--severity", "major", "--priority", "P1", "--step", "Open /", "--expected", "200", "--actual", "500"])
        webtest.main(["result", str(run_b), "TC-002", "passed", "--actual", "fixed", "--evidence", str(shot_b)])
        webtest.main(["result", str(run_b), "TC-004", "passed", "--actual", "ok", "--evidence", str(shot_b)])
        return run_a, run_b

    def test_diff_md_json_and_fail_on_regression(self):
        run_a, run_b = self._make_pair()
        md_out = run_b / "diff.md"
        json_out = run_b / "diff.json"

        rc_md = webtest.main(["diff", str(run_a), str(run_b), "--format", "md", "--out", str(md_out)])
        self.assertEqual(rc_md, 0)
        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("TC-001", md_text)
        self.assertIn("TC-002", md_text)
        self.assertIn("Home returns 500", md_text)
        self.assertIn("Sort order wrong", md_text)

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc_fail = webtest.main(["diff", str(run_a), str(run_b), "--format", "json", "--out", str(json_out), "--fail-on-regression"])
        self.assertEqual(rc_fail, 1)
        self.assertIn("DIFF FAIL:", err.getvalue())
        data = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertEqual([x["id"] for x in data["regressions"]], ["TC-001"])
        self.assertEqual([x["id"] for x in data["fixed"]], ["TC-002"])
        self.assertEqual([x["id"] for x in data["new_cases"]], ["TC-004"])
        self.assertEqual([x["id"] for x in data["removed_cases"]], ["TC-003"])
        self.assertEqual([b["title"] for b in data["new_bugs"]], ["Home returns 500"])
        self.assertEqual([b["title"] for b in data["resolved_bugs"]], ["Sort order wrong"])
        # diff.md and diff.json are allowed inside run_dir
        self.assertEqual(webtest.validate_run(run_b)["errors"], [])

    def test_diff_fail_on_regression_ignores_minor_new_bug_without_case_regression(self):
        run_a, run_b = self._make_pair()
        # Reset TC-001 to passed and downgrade new bug to minor; no regression should fail the gate.
        shot_b = add_evidence(run_b, name="TC-001_fix.png")
        webtest.main(["result", str(run_b), "TC-001", "passed", "--actual", "ok", "--evidence", str(shot_b)])
        bug_path = run_b / "bugs" / "B-001.json"
        bug = json.loads(bug_path.read_text(encoding="utf-8"))
        bug["severity"] = "minor"
        bug_path.write_text(json.dumps(bug), encoding="utf-8")
        self.assertEqual(webtest.main(["diff", str(run_a), str(run_b), "--fail-on-regression"]), 0)

    def test_ci_check_line_endings_catches_mismatches(self):
        import ci_check

        fake = self.tmp_path / "repo"
        (fake / "scripts").mkdir(parents=True)
        (fake / "scripts" / "ok.py").write_bytes(b"print('ok')\n")
        (fake / "scripts" / "bad.sh").write_bytes(b"echo hi\r\n")
        (fake / "scripts" / "bad.cmd").write_bytes(b"@echo off\n")
        (fake / "scripts" / "ok.ps1").write_bytes(b"Write-Host ok\r\n")
        errors = ci_check.check_line_endings(fake)
        self.assertTrue(any("bad.sh" in e for e in errors))
        self.assertTrue(any("bad.cmd" in e for e in errors))
        self.assertFalse(any("ok.py" in e for e in errors))
        self.assertFalse(any("ok.ps1" in e for e in errors))

    def test_ci_configs_setup_scripts_and_docs_exist(self):
        for rel in (
            ".github/workflows/ci.yml",
            ".gitlab-ci.yml",
            "Jenkinsfile",
            "scripts/ci_check.py",
            "scripts/setup.ps1",
            "scripts/setup.sh",
            "docs/ci-cd.md",
        ):
            self.assertTrue((SKILL_DIR / rel).is_file(), f"missing {rel}")
        for ci_file in (".github/workflows/ci.yml", ".gitlab-ci.yml", "Jenkinsfile"):
            text = (SKILL_DIR / ci_file).read_text(encoding="utf-8")
            self.assertIn("scripts/ci_check.py", text, f"{ci_file} must invoke scripts/ci_check.py")


class TestSyncBugs(_TempDirTestCase):
    def _make_run_with_bugs(self) -> Path:
        run_dir = make_run(self.tmp_path)
        webtest.main([
            "bug", str(run_dir), "--case", "TC-001", "--title", "Login broken",
            "--severity", "critical", "--priority", "P0", "--step", "Open /",
            "--expected", "Catalog opens", "--actual", "500 error",
            "--console-error", "Authorization: Bearer super_secret_jwt",
        ])
        webtest.main([
            "bug", str(run_dir), "--case", "TC-002", "--title", "Sort order wrong",
            "--severity", "minor", "--priority", "P2", "--step", "Sort",
            "--expected", "Asc", "--actual", "Raw",
        ])
        return run_dir

    def test_dry_run_all_providers_without_tokens_or_network(self):
        import sync as sync_mod

        run_dir = self._make_run_with_bugs()
        env = {
            "GITHUB_TOKEN": "",
            "YANDEX_TRACKER_TOKEN": "",
            "YANDEX_TRACKER_ORG_ID": "",
            "WEBTEST_SYNC_WEBHOOK_URL": "",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            with mock.patch.object(sync_mod.urllib.request, "urlopen", side_effect=AssertionError("must not hit network")):
                for provider, target in (
                    ("github", "org/repo"),
                    ("yandex-tracker", "QA"),
                    ("webhook", "https://tms.example.invalid/hook"),
                ):
                    with self.subTest(provider=provider):
                        out = io.StringIO()
                        with contextlib.redirect_stdout(out):
                            rc = webtest.main(["sync-bugs", str(run_dir), "--provider", provider, "--target", target, "--dry-run"])
                        self.assertEqual(rc, 0)
                        items = json.loads(out.getvalue())
                        self.assertEqual(len(items), 2)
                        self.assertTrue(all(x["status"] == "dry_run" for x in items))
                        self.assertNotIn("super_secret_jwt", out.getvalue())

    def test_sync_missing_token_fails_cleanly(self):
        run_dir = self._make_run_with_bugs()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": ""}, clear=False):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = webtest.main(["sync-bugs", str(run_dir), "--provider", "github", "--target", "org/repo", "--only", "B-001"])
        self.assertEqual(rc, 1)
        items = json.loads(out.getvalue())
        self.assertEqual(items[0]["status"], "error")
        self.assertIn("GITHUB_TOKEN", items[0]["error"])

    def test_sync_persists_state_skips_duplicates_and_respects_force(self):
        import sync as sync_mod

        run_dir = self._make_run_with_bugs()
        sent = []

        class FakeResp:
            status = 201

            def __init__(self, idx: int):
                self._idx = idx

            def read(self):
                return json.dumps({"html_url": f"https://github.com/org/repo/issues/{self._idx}", "number": self._idx}).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def fake_urlopen(req, timeout=30):
            sent.append(json.loads(req.data.decode("utf-8")))
            return FakeResp(100 + len(sent))

        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_fake_token"}, clear=False):
            with mock.patch.object(sync_mod.urllib.request, "urlopen", side_effect=fake_urlopen):
                out1 = io.StringIO()
                with contextlib.redirect_stdout(out1):
                    rc1 = webtest.main(["sync-bugs", str(run_dir), "--provider", "github", "--target", "org/repo", "--only", "B-001"])
                self.assertEqual(rc1, 0)
                self.assertEqual(len(sent), 1)
                self.assertNotIn("super_secret_jwt", json.dumps(sent[0]))

                out2 = io.StringIO()
                with contextlib.redirect_stdout(out2):
                    rc2 = webtest.main(["sync-bugs", str(run_dir), "--provider", "github", "--target", "org/repo", "--only", "B-001"])
                self.assertEqual(rc2, 0)
                self.assertEqual(len(sent), 1)
                self.assertEqual(json.loads(out2.getvalue())[0]["status"], "skipped")

                out3 = io.StringIO()
                with contextlib.redirect_stdout(out3):
                    rc3 = webtest.main(["sync-bugs", str(run_dir), "--provider", "github", "--target", "org/repo", "--only", "B-001", "--force"])
                self.assertEqual(rc3, 0)
                self.assertEqual(len(sent), 2)
                self.assertEqual(json.loads(out3.getvalue())[0]["status"], "synced")

        state_file = run_dir / "meta" / "sync-state.json"
        self.assertTrue(state_file.is_file())
        self.assertNotIn("ghp_fake_token", state_file.read_text(encoding="utf-8"))
        self.assertEqual(webtest.validate_run(run_dir)["errors"], [])

    def test_docker_and_en_docs_exist_and_pass_root_check(self):
        for rel in (
            "Dockerfile",
            "docker-compose.yml",
            ".dockerignore",
            "README.en.md",
            "docs/en/tester-guide.md",
            "docs/en/ci-cd.md",
            "scripts/sync.py",
        ):
            self.assertTrue((SKILL_DIR / rel).is_file(), f"missing {rel}")
        self.assertEqual(webtest.check_skill_root(SKILL_DIR), [])


class TestExpertReviewFixes(_TempDirTestCase):
    def test_redact_secrets_masks_known_token_prefixes(self):
        raw = (
            "ghp_1234567890abcdefghij1234567890\n"
            "github_pat_11ABCDEFG0123456789_abcdefghijkl\n"
            "AKIAIOSFODNN7EXAMPLE\n"
            "sk-proj_1234567890abcdefghij\n"
            "normal_identifier_12345"
        )
        redacted = webtest.redact_secrets(raw)
        self.assertNotIn("ghp_1234567890", redacted)
        self.assertNotIn("github_pat_11ABCDEFG", redacted)
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", redacted)
        self.assertNotIn("sk-proj_1234567890", redacted)
        self.assertIn("normal_identifier_12345", redacted)

    def test_sync_retries_transient_http_errors_with_backoff(self):
        import urllib.error

        import sync as sync_mod

        run_dir = make_run(self.tmp_path)
        webtest.main([
            "bug", str(run_dir), "--case", "TC-001", "--title", "Flaky sync",
            "--severity", "minor", "--priority", "P3", "--step", "Open /",
            "--expected", "OK", "--actual", "Fail",
        ])
        bugs = webtest._load_bugs(run_dir)
        attempts = {"n": 0}
        sleeps: list[float] = []

        class FakeResp:
            status = 201

            def read(self):
                return json.dumps({"html_url": "https://github.com/o/r/issues/7", "number": 7}).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def fake_urlopen(req, timeout=30):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", hdrs=None, fp=io.BytesIO(b"busy"))
            return FakeResp()

        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_fake_retry_token"}, clear=False):
            with mock.patch.object(sync_mod.urllib.request, "urlopen", side_effect=fake_urlopen):
                with mock.patch.object(sync_mod.time, "sleep", side_effect=sleeps.append):
                    results, rc = sync_mod.sync_bugs(
                        run_dir, bugs, provider="github", target="o/r", max_retries=2, retry_delay=0.25,
                    )
        self.assertEqual(rc, 0)
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(sleeps, [0.25, 0.5])
        self.assertEqual(results[0]["status"], "synced")

    def test_oss_files_dockerfile_user_and_clean_root(self):
        for rel in (
            "LICENSE",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
            "pyproject.toml",
            "docs/examples/sample-report.md",
            "scripts/security.py",
            "scripts/reporting.py",
        ):
            self.assertTrue((SKILL_DIR / rel).is_file(), f"missing {rel}")
        dockerfile = (SKILL_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER node", dockerfile)
        self.assertIn("chown=node:node", dockerfile)
        self.assertEqual(webtest.check_skill_root(SKILL_DIR), [])


class TestFinalWave(_TempDirTestCase):
    def test_eval_judge_dry_run_and_mocked_verdict(self):
        import eval_judge

        evals = eval_judge.load_evals(SKILL_DIR / "evals" / "evals.json")
        self.assertGreaterEqual(len(evals), 16)
        dry_res, dry_rc = eval_judge.evaluate_all(evals, {"1": "Sample output"}, dry_run=True, only={1})
        self.assertEqual(dry_rc, 0)
        self.assertEqual(dry_res[0]["status"], "dry_run")
        self.assertIn("Sample output", dry_res[0]["prompt"])

        # Missing API key returns error without hitting network
        err_res, err_rc = eval_judge.evaluate_all(evals, {"1": "Sample output"}, api_key="", only={1})
        self.assertEqual(err_rc, 1)
        self.assertEqual(err_res[0]["status"], "error")

        class FakeResp:
            def read(self):
                return json.dumps({
                    "choices": [{
                        "message": {
                            "content": json.dumps({
                                "passed": True,
                                "score": 95,
                                "summary": "All rubric items met",
                                "criteria": [],
                            })
                        }
                    }]
                }).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        with mock.patch.object(eval_judge.urllib.request, "urlopen", return_value=FakeResp()):
            ok_res, ok_rc = eval_judge.evaluate_all(evals, {"1": "Sample output"}, api_key="sk-fake", only={1})
        self.assertEqual(ok_rc, 0)
        self.assertEqual(ok_res[0]["status"], "passed")
        self.assertEqual(ok_res[0]["score"], 95)
        self.assertIn("All rubric items met", eval_judge.render_markdown(ok_res))

    def test_pull_bugs_dry_run_and_state_update(self):
        import sync as sync_mod

        run_dir = make_run(self.tmp_path)
        sync_state = run_dir / "meta" / "sync-state.json"
        sync_state.write_text(
            json.dumps({
                "github": {
                    "B-001": {"url": "https://github.com/org/repo/issues/42", "key": 42, "status_code": 201}
                }
            }),
            encoding="utf-8",
        )
        with mock.patch.object(sync_mod.urllib.request, "urlopen", side_effect=AssertionError("no network in dry-run")):
            out_dry = io.StringIO()
            with contextlib.redirect_stdout(out_dry):
                rc_dry = webtest.main(["pull-bugs", str(run_dir), "--provider", "github", "--dry-run"])
        self.assertEqual(rc_dry, 0)
        self.assertEqual(json.loads(out_dry.getvalue())[0]["status"], "dry_run")

        class FakeResp:
            status = 200

            def read(self):
                return json.dumps({"state": "closed", "closed_at": "2026-12-27T12:00:00Z"}).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_fake_pull"}, clear=False):
            with mock.patch.object(sync_mod.urllib.request, "urlopen", return_value=FakeResp()):
                out1 = io.StringIO()
                with contextlib.redirect_stdout(out1):
                    rc1 = webtest.main(["pull-bugs", str(run_dir), "--provider", "github"])
                out2 = io.StringIO()
                with contextlib.redirect_stdout(out2):
                    rc2 = webtest.main(["pull-bugs", str(run_dir), "--provider", "github"])
        self.assertEqual(rc1, 0)
        self.assertEqual(rc2, 0)
        self.assertEqual(json.loads(out1.getvalue())[0]["status"], "updated")
        self.assertEqual(json.loads(out2.getvalue())[0]["status"], "unchanged")
        saved = json.loads(sync_state.read_text(encoding="utf-8"))
        self.assertEqual(saved["github"]["B-001"]["remote_status"], "closed")
        self.assertEqual(saved["github"]["B-001"]["closed_at"], "2026-12-27T12:00:00Z")

    def test_dockerfile_pinned_digest_ci_jobs_and_en_references(self):
        dockerfile = (SKILL_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("node:26-bookworm-slim@sha256:", dockerfile)

        ci_yml = (SKILL_DIR / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("lint:", ci_yml)
        self.assertIn("docker-build:", ci_yml)

        for rel in (
            "docs/en/SKILL.en.md",
            "references/en/test-design.md",
            "references/en/artifacts.md",
            "references/en/playwright-cli.md",
            "references/en/saucedemo.md",
            "scripts/quality.py",
            "scripts/runner.py",
            "scripts/eval_judge.py",
        ):
            self.assertTrue((SKILL_DIR / rel).is_file(), f"missing {rel}")

        # Ensure only one canonical SKILL.md exists in the repository (prevent agent discovery confusion).
        skill_files = [
            p.relative_to(SKILL_DIR).as_posix()
            for p in SKILL_DIR.rglob("SKILL.md")
            if "web-test-runs" not in p.parts
        ]
        self.assertEqual(skill_files, ["SKILL.md"])


if __name__ == "__main__":
    unittest.main()
