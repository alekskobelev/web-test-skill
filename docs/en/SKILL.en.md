# web-test — Operational Playbook (EN)

**Language:** [RU](../../SKILL.md) | **EN**

> Note: This English copy lives at `docs/en/SKILL.en.md` so agents only discover one canonical `SKILL.md` at the skill root.

Runs one black-box web test cycle from request to report in a real browser via `@playwright/cli` (`<skill>` is the skill root directory).

## 1. Principles
1. **Black box:** act as a real user (clicks, typing, navigation). Use JS (`eval`, `run-code`) strictly to read state.
2. **Expected before actual:** record observable `expected` in `plan.json` before execution; never rewrite it retroactively.
3. **Atomicity:** one case = one verifiable assertion. Do not mix functional overflow checks with visual polish.
4. **Evidence seen:** open saved PNG screenshots via `Read` before assigning a verdict.
5. **Root cleanliness & honest status:** zero stray files in repo root; failures become bugs, impossible steps become `blocked`.

## 2. Quick Start
| Action | macOS / Linux | Windows 11 |
|---|---|---|
| Environment check | `sh <skill>/scripts/setup.sh` | `scripts\setup.ps1` |
| New run | `python3 <skill>/scripts/webtest.py new --url URL --title "Name"` | `python -B <skill>/scripts/webtest.py new --url URL --title "Name"` |
| Browser command | `<skill>/scripts/pw -s=webtest ...` | `python -B <skill>/scripts/webtest.py pw --run "<run_dir>" -s=webtest ...` |
| Batch run | `python3 <skill>/scripts/webtest.py batch "<run_dir>" steps.json` | `python -B <skill>/scripts/webtest.py batch "<run_dir>" steps.json` |
| Validate | `python3 <skill>/scripts/webtest.py validate "<run_dir>" --check-root --strict` | `python -B <skill>/scripts/webtest.py validate "<run_dir>" --check-root --strict` |
| Report | `python3 <skill>/scripts/webtest.py report "<run_dir>" --lang en [--format md\|json\|junit]` | `python -B <skill>/scripts/webtest.py report "<run_dir>" --lang en [--format md\|json\|junit]` |
| Gate / Diff | `webtest.py gate "<run_dir>" --max-failed 0` / `webtest.py diff A B --fail-on-regression` | same with `python -B` |
| Sync / Pull bugs | `webtest.py sync-bugs "<run_dir>" --provider github --dry-run` / `pull-bugs` | same with `python -B` |
| Prune `raw/` | `webtest.py prune "<run_dir>" --keep-failed-only` | same with `python -B` |

## 3. Stages 0–5 (Checklist & DoD)
- **Stage 0 — Setup:** `doctor` passes (Node ≥ 22 LTS, 26+ recommended, `playwright-cli`, Chrome); `new` creates `YYYY-MM-DD_HH-MM-SS_<host>_<slug>/` with `meta/cli.config.json`.
- **Stage 1 — Analysis:** classify `input_type` (`url`, `test_case`, `requirements`, `bug_report`, `checklist`); record `scope.in/out`, `assumptions`, `environment`. Read site dossier in `references/` if available. Pause only for real payments, missing credentials, or real user data.
- **Stage 2 — Test Design & Plan:** read `references/en/test-design.md`, write atomic cases in `plan.json` (optional `source`, `requirement_id`, `ignore_hosts`, `ignore_console_patterns`), verify `validate` = `OK`.
- **Stage 3 — Execute:** prefer `batch` (keeps one live browser session on Windows Job Object). Store screenshots in `evidence/screenshots/`, snapshots in `evidence/snapshots/`, logs in `evidence/logs/`. Inspect PNGs before recording `passed`/`failed`/`blocked`/`skipped`.
- **Stage 4 — Bugs:** 1 defect = 1 bug (`webtest.py bug`); environment inherits automatically from `plan.json`. Secrets are masked by `scripts/security.py`. Put third-party/antivirus noise in `observations.md`.
- **Stage 5 — Report & Hygiene:** `validate --check-root --strict` = `OK`, generate `report.md` (`--lang en`), optionally `report.json` / `report.junit.xml` / `gate` / `diff` / `prune`. Summarize counts (`Coverage`, `Pass rate`), bugs, and untested areas.

## 4. English References
- [references/en/test-design.md](../../references/en/test-design.md) — 17 test-design techniques, atomicity, priorities
- [references/en/artifacts.md](../../references/en/artifacts.md) — artifact layout, `batch`, `prune`, metrics, exports, `sync-bugs` / `pull-bugs`
- [references/en/playwright-cli.md](../../references/en/playwright-cli.md) — browser commands and Windows 11 / PowerShell tips
- [references/en/saucedemo.md](../../references/en/saucedemo.md) — starter dossier for `https://www.saucedemo.com/`
