"""Offline end-to-end integration smoke test for the full webtest.py pipeline.

Uses only Python stdlib (http.server on 127.0.0.1:0 + urllib.request) inside a
TemporaryDirectory, so it requires zero internet access and leaves no files in the repo.

Run from the skill directory:
  python -B -m unittest tests/test_integration_smoke.py -v
"""
import contextlib
import csv
import http.server
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import pw  # noqa: E402
import webtest  # noqa: E402

FIXTURE_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Offline Fixture Shop</title></head>
<body>
  <h1>Catalog</h1>
  <img src="/static/missing.png" alt="Broken hero">
  <a href="/checkout">Go to checkout</a>
  <script>console.error("app boom: checkout unavailable");</script>
</body>
</html>
"""


class _FixtureHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/":
            body = FIXTURE_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = b"Not Found"
        self.send_response(404)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A002
        return


def _fetch_status_and_body(url: str) -> tuple[int, str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        with exc:
            return exc.code, exc.read().decode("utf-8", errors="replace")


class TestIntegrationSmoke(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def test_full_offline_pipeline(self):
        runs_root = self.tmp_path / "runs"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(
                webtest.main(["new", "--url", f"{self.base_url}/", "--title", "Offline Smoke", "--out", str(runs_root)]),
                0,
            )
        run_dir = next(path for path in runs_root.iterdir() if path.is_dir())

        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        plan.update({
            "scope": {"in": ["catalog", "broken asset check"], "out": ["payments"]},
            "environment": {"os": "local", "server": "http.server"},
            "ignore_hosts": ["events.backtrace.io"],
            "ignore_console_patterns": [r"favicon\.ico"],
            "design": [{"technique": "smoke", "applied_to": "fixture shop", "cases": ["TC-001", "TC-002"]}],
            "cases": [
                {
                    "id": "TC-001",
                    "title": "Catalog page renders heading",
                    "priority": "P0",
                    "technique": ["smoke"],
                    "type": "functional",
                    "source": "fixture_spec",
                    "requirement_id": "REQ-01",
                    "preconditions": ["Local fixture server is running"],
                    "data": {},
                    "steps": [{"action": "Open /", "expected": "HTTP 200 and heading Catalog is visible"}],
                    "expected": "GET / returns HTTP 200 with heading <h1>Catalog</h1>",
                },
                {
                    "id": "TC-002",
                    "title": "Broken image and checkout route",
                    "priority": "P1",
                    "technique": ["smoke"],
                    "type": "functional",
                    "source": "fixture_spec",
                    "requirement_id": "REQ-02",
                    "preconditions": ["Local fixture server is running"],
                    "data": {},
                    "steps": [{"action": "Load /static/missing.png and open /checkout"}],
                    "expected": "Asset /static/missing.png and route /checkout return HTTP 200",
                },
            ],
        })
        (run_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

        # Seed screenshot artifacts and a raw file for prune testing.
        shot_ok = run_dir / "evidence" / "screenshots" / "TC-001_home.png"
        shot_fail = run_dir / "evidence" / "screenshots" / "TC-002_404.png"
        shot_ok.write_bytes(b"\x89PNG home")
        shot_fail.write_bytes(b"\x89PNG 404")
        raw_snapshot = run_dir / "raw" / "snapshot-001.yml"
        raw_nested = run_dir / "raw" / "sub" / "trace.log"
        raw_nested.parent.mkdir(parents=True, exist_ok=True)
        raw_snapshot.write_text("- heading Catalog\n", encoding="utf-8")
        raw_nested.write_text("raw trace\n", encoding="utf-8")

        steps_file = self.tmp_path / "batch_steps.json"
        steps_file.write_text(
            json.dumps([
                {
                    "id": "open_home",
                    "args": ["open", f"{self.base_url}/"],
                    "expect_contains": "<h1>Catalog</h1>",
                    "save_log": "home.log",
                },
                {
                    "id": "check_console",
                    "args": ["console"],
                    "expect_regex": r"app boom",
                    "save_log": "console.log",
                },
                {
                    "id": "check_broken_assets",
                    "args": ["requests"],
                    "save_log": "requests.log",
                },
            ]),
            encoding="utf-8",
        )

        def fake_run_cli(args, *, cwd=None, capture_output=False, timeout=None):
            self.assertEqual(Path(cwd), (run_dir / "raw").resolve())
            if "open" in args:
                status, body = _fetch_status_and_body(f"{self.base_url}/")
                return subprocess.CompletedProcess(args, 0, stdout=f"HTTP {status}\n{body}", stderr="")
            if "console" in args:
                lines = [
                    "[ERROR] https://events.backtrace.io/api/telemetry 401",
                    "[WARNING] /favicon.ico 404",
                    '[ERROR] app boom: checkout unavailable (Authorization: Bearer leak_token_123)',
                ]
                return subprocess.CompletedProcess(args, 0, stdout="\n".join(lines) + "\n", stderr="")
            if "requests" in args:
                img_status, _ = _fetch_status_and_body(f"{self.base_url}/static/missing.png")
                chk_status, _ = _fetch_status_and_body(f"{self.base_url}/checkout")
                lines = [
                    f"GET {self.base_url}/static/missing.png -> {img_status}",
                    f"GET {self.base_url}/checkout -> {chk_status}",
                ]
                return subprocess.CompletedProcess(args, 0, stdout="\n".join(lines) + "\n", stderr="")
            return subprocess.CompletedProcess(args, 0, stdout="closed\n", stderr="")

        batch_out = io.StringIO()
        with mock.patch.object(pw, "run_cli", side_effect=fake_run_cli):
            with contextlib.redirect_stdout(batch_out):
                self.assertEqual(webtest.main(["batch", str(run_dir), str(steps_file)]), 0)
        batch_results = json.loads(batch_out.getvalue())
        self.assertEqual(batch_results[0]["assertions"], {"passed": True, "errors": []})
        self.assertEqual(batch_results[1]["filtered_lines"], 2)
        console_log = run_dir / "evidence" / "logs" / "console.log"
        requests_log = run_dir / "evidence" / "logs" / "requests.log"
        console_text = console_log.read_text(encoding="utf-8")
        self.assertIn("app boom", console_text)
        self.assertNotIn("events.backtrace.io", console_text)
        self.assertNotIn("favicon.ico", console_text)
        self.assertNotIn("leak_token_123", console_text)
        requests_text = requests_log.read_text(encoding="utf-8")
        self.assertIn("-> 404", requests_text)

        # Record results and bug report.
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                webtest.main([
                    "result", str(run_dir), "TC-001", "passed",
                    "--actual", "GET / returned HTTP 200 with heading Catalog",
                    "--evidence", str(shot_ok), str(run_dir / "evidence" / "logs" / "home.log"),
                ]),
                0,
            )
            self.assertEqual(
                webtest.main([
                    "result", str(run_dir), "TC-002", "failed",
                    "--actual", "/static/missing.png and /checkout returned HTTP 404",
                    "--evidence", str(shot_fail), str(console_log), str(requests_log),
                ]),
                0,
            )
            self.assertEqual(
                webtest.main([
                    "bug", str(run_dir), "--case", "TC-002",
                    "--title", "Fixture shop: missing image and checkout route return 404",
                    "--severity", "major", "--priority", "P1", "--type", "functional",
                    "--step", "Open /", "--step", "Follow /checkout link",
                    "--expected", "Image loads and checkout page opens with HTTP 200",
                    "--actual", "Both /static/missing.png and /checkout return HTTP 404",
                    "--evidence", str(shot_fail), str(requests_log),
                    "--console-error", "app boom: Authorization: Bearer leak_token_123",
                ]),
                0,
            )

        # Strict validation including skill root check must pass cleanly.
        val_out = io.StringIO()
        val_err = io.StringIO()
        with contextlib.redirect_stdout(val_out), contextlib.redirect_stderr(val_err):
            self.assertEqual(webtest.main(["validate", str(run_dir), "--check-root", "--strict"]), 0)
        self.assertIn("OK:", val_out.getvalue())

        # Render md (ru/en), json, junit reports.
        en_report = run_dir / "exports" / "report_en.md"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(webtest.main(["report", str(run_dir), "--format", "md", "--lang", "ru"]), 0)
            self.assertEqual(webtest.main(["report", str(run_dir), "--format", "md", "--lang", "en", "--out", str(en_report)]), 0)
            self.assertEqual(webtest.main(["report", str(run_dir), "--format", "json"]), 0)
            self.assertEqual(webtest.main(["report", str(run_dir), "--format", "junit"]), 0)

        md_text = (run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("REQ-01", md_text)
        self.assertIn("REQ-02", md_text)
        self.assertNotIn("leak_token_123", md_text)
        self.assertIn("# Test report:", en_report.read_text(encoding="utf-8"))

        json_data = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(json_data["summary"]["total"], 2)
        self.assertEqual(json_data["summary"]["passed"], 1)
        self.assertEqual(json_data["summary"]["failed"], 1)
        self.assertEqual(json_data["cases"][0]["requirement_id"], "REQ-01")
        self.assertEqual(json_data["cases"][1]["source"], "fixture_spec")
        self.assertNotIn("leak_token_123", json.dumps(json_data))

        junit_root = ET.fromstring((run_dir / "report.junit.xml").read_text(encoding="utf-8"))
        self.assertEqual(junit_root.attrib["tests"], "2")
        self.assertEqual(junit_root.attrib["failures"], "1")

        # Quality gate: pass within threshold, fail when stricter.
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                webtest.main([
                    "gate", str(run_dir),
                    "--max-failed", "1", "--min-coverage", "100", "--min-pass-rate", "50",
                    "--fail-on-severity", "critical",
                ]),
                0,
            )
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(webtest.main(["gate", str(run_dir), "--max-failed", "0"]), 1)

        # Export cases (CSV) and bugs (tracker-md + github-md).
        csv_path = run_dir / "exports" / "cases.csv"
        tr_path = run_dir / "exports" / "bugs_tracker.md"
        gh_path = run_dir / "exports" / "bugs_github.md"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(webtest.main(["export-cases", str(run_dir), "--format", "testit-csv", "--out", str(csv_path)]), 0)
            self.assertEqual(webtest.main(["export-bugs", str(run_dir), "--format", "tracker-md", "--out", str(tr_path)]), 0)
            self.assertEqual(webtest.main(["export-bugs", str(run_dir), "--format", "github-md", "--out", str(gh_path)]), 0)

        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0][-2:], ["Source", "Requirement ID"])
        self.assertEqual(rows[1][-2:], ["fixture_spec", "REQ-01"])
        self.assertEqual(rows[2][-2:], ["fixture_spec", "REQ-02"])
        self.assertNotIn("leak_token_123", tr_path.read_text(encoding="utf-8"))
        self.assertNotIn("leak_token_123", gh_path.read_text(encoding="utf-8"))

        # Prune policy: keep when failed exists, preview on dry-run, clean otherwise.
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(webtest.main(["prune", str(run_dir), "--keep-failed-only"]), 0)
        self.assertTrue(raw_snapshot.is_file())
        self.assertTrue(raw_nested.is_file())

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(webtest.main(["prune", str(run_dir), "--dry-run"]), 0)
        self.assertTrue(raw_snapshot.is_file())
        self.assertTrue(raw_nested.is_file())

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(webtest.main(["prune", str(run_dir)]), 0)
        self.assertTrue((run_dir / "raw").is_dir())
        self.assertEqual(list((run_dir / "raw").iterdir()), [])

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(webtest.main(["validate", str(run_dir), "--check-root"]), 0)


if __name__ == "__main__":
    unittest.main()
