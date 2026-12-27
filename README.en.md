# web-test

[![CI](https://github.com/alekskobelev/web-test-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/alekskobelev/web-test-skill/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)
![Node.js 22+ LTS](https://img.shields.io/badge/Node.js-22%2B%20LTS%20%7C%2026%2B%20rec-339933.svg)

**Language:** [RU](README.md) | **EN**

An end-to-end black-box web testing skill driven by **`@playwright/cli` 0.1.27** in a real browser — from request analysis and test design to screenshots, bug reports, CI gates, and tracker sync.

> **For testers:** start with [docs/en/tester-guide.md](docs/en/tester-guide.md) — plain-language walkthrough, copy-paste prompt templates, and report review checklist.
> **For AI agents:** the operational playbook is in [SKILL.md](SKILL.md).

## Capabilities

- Opens sites in real headless Chrome and acts as a user (clicks, forms, navigation, mobile viewport, print media).
- Applies test-design techniques (`smoke`, `decision_table`, `boundary_value`, `state_transition`, `error_guessing`, `accessibility`, `security`, `performance`, etc.) and **records expected results before execution**.
- Stores artifacts in a strict timestamped layout (`evidence/screenshots/`, `evidence/snapshots/`, `evidence/logs/`).
- Writes bug reports, bidirectionally links them to failed cases, and automatically redacts secrets (`Authorization`, `Cookie`, `token`, `password`, `api_key`).
- Validates run integrity, quality warnings, and root cleanliness (`validate --check-root --strict`).
- Generates `Markdown` (`ru`/`en`), `JSON`, and `JUnit XML` reports; exports cases to TestIT CSV and bugs to Yandex Tracker / GitHub Issues; supports optional API sync (`sync-bugs`) with `--dry-run` and idempotency.

## Requirements

- **Python 3.10+** (stdlib only, no `pip install`)
- **Node.js 22+ LTS** (**26+ recommended** — `doctor` and `setup` warn on 22–25)
- **Google Chrome** (or use Docker below)

> On **Windows 11**, use `python` or `py` (`python3` is often a Microsoft Store stub). Git Bash / `sh` is not required — the skill ships `scripts/pw.py`, `scripts/pw.cmd`, `scripts/pw.ps1`, and `webtest.py pw` / `batch`.

## Quick Setup

```bash
# macOS / Linux (diagnostics only; add --install to install @playwright/cli@0.1.27 globally)
sh scripts/setup.sh

# Windows 11 PowerShell (diagnostics only; add -Install to install @playwright/cli@0.1.27 globally)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
```

## Running in Docker (Zero Local Setup)

For restricted corporate machines without local Python, Node.js, or Chrome:

```bash
# Build once and verify environment
docker compose build
docker compose run --rm web-test

# Run CI checks inside Docker (runs are persisted in ./web-test-runs/)
docker compose run --rm web-test python3 -B scripts/ci_check.py
```

Pass sync tokens via environment variables (`GITHUB_TOKEN`, `YANDEX_TRACKER_TOKEN`, `YANDEX_TRACKER_ORG_ID`, `WEBTEST_SYNC_WEBHOOK_URL`) — never hardcode them.

## Connecting the Skill

The skill directory is self-contained (`SKILL.md`, `scripts/`, `references/`):

- **Antigravity:** place `web-test/` in your project or user skills directory (or open it as a workspace). Describe your testing request in chat.
- **Claude Code / Codex / Cursor / VS Code / JetBrains AI & other agents:** add `web-test/` to the skills folder or start your prompt with `Read <path>/SKILL.md and follow it.` See the full multi-IDE matrix (including terminal-less web chats) in [docs/en/tester-guide.md](docs/en/tester-guide.md#using-the-skill-in-any-ide-or-with-any-ai-agent).

## 3-Step Quick Start

1. Confirm `scripts/setup.ps1` / `scripts/setup.sh` (or `webtest.py doctor`) passes.
2. Give the agent a clear task:
   ```text
   Test https://www.saucedemo.com/ using the web-test skill:
   check login as standard_user, price sorting, and adding an item to the cart.
   Deliver an English report with screenshots and a bug list.
   ```
3. Open the generated report:
   ```text
   web-test-runs/YYYY-MM-DD_HH-MM-SS_<host>_<slug>/report.md
   ```

## Run Directory Layout

```text
web-test-runs/YYYY-MM-DD_HH-MM-SS_<host>_<slug>/
├── plan.json                 # test plan, techniques, atomic cases, pre-run expectations
├── observations.md           # environment noise & non-bug notes
├── report.md                 # human-readable report (--lang ru|en)
├── report.json               # optional machine-readable report
├── report.junit.xml          # optional JUnit XML for CI/CD
├── diff.md / diff.json       # optional regression diff vs a baseline run
├── meta/
│   ├── cli.config.json       # playwright-cli config (outputDir -> raw/)
│   └── sync-state.json       # idempotency state for sync-bugs
├── results/TC-001.json       # per-case verdict
├── bugs/B-001.json           # bug reports
├── evidence/
│   ├── screenshots/          # *.png
│   ├── snapshots/            # *.yml / *.yaml
│   └── logs/                 # *.log / *.txt / *.json
├── exports/                  # optional CSV / Markdown exports
└── raw/                      # auto-snapshots and cwd for pw/batch
```

## AQA, CI/CD, and Tracker Sync

```bash
# Machine-readable reports
python -B scripts/webtest.py report "<run_dir>" --format json
python -B scripts/webtest.py report "<run_dir>" --format junit

# Quality gate and regression diff
python -B scripts/webtest.py gate "<run_dir>" --max-failed 0 --min-coverage 90 --fail-on-severity critical,major
python -B scripts/webtest.py diff "<prev_run_dir>" "<run_dir>" --format md --out "<run_dir>/diff.md" --fail-on-regression

# Export (offline files)
python -B scripts/webtest.py export-cases "<run_dir>" --format testit-csv --out "<run_dir>/exports/cases.csv"
python -B scripts/webtest.py export-bugs "<run_dir>" --format github-md --out "<run_dir>/exports/bugs_github.md"

# Optional REST API sync (preview safely with --dry-run)
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider github --target owner/repo --dry-run
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider yandex-tracker --target QA --dry-run
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider webhook --target https://tms.example.com/hook --dry-run

# Unified platform-neutral CI check (GitHub Actions, GitLab CI, Jenkins)
python -B scripts/ci_check.py
```

## Documentation

| File | Audience | Contents |
|---|---|---|
| [docs/en/tester-guide.md](docs/en/tester-guide.md) | Manual QA | Guide, prompt templates, report checklist, troubleshooting |
| [docs/examples/sample-report.md](docs/examples/sample-report.md) | Everyone | Sample anonymized test report (RU) |
| [docs/en/ci-cd.md](docs/en/ci-cd.md) | AQA / DevOps | `ci_check.py`, GitHub/GitLab/Jenkins, Docker, `sync-bugs`, standalone repo setup |
| [SKILL.md](SKILL.md) | AI agent | Operational playbook (Stages 0–5, DoD, root cleanliness rules) |
| [references/test-design.md](references/test-design.md) | Agent & QA | 17 test-design techniques, atomicity rule, priorities |
| [references/artifacts.md](references/artifacts.md) | Agent & AQA | Artifact schemas, `batch`, `prune`, metrics, exports |
| [references/playwright-cli.md](references/playwright-cli.md) | Agent & AQA | Browser commands and Windows 11 / PowerShell tips |
| [references/saucedemo.md](references/saucedemo.md) | Agent & QA | Starter dossier for `https://www.saucedemo.com/` |
