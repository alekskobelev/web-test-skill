# Tester Guide for the `web-test` Skill

**Language:** [RU](../tester-guide.md) | **EN**

Written for Manual QA engineers (Junior–Middle): minimal jargon, ready-to-use prompt templates, and a practical checklist to review the AI agent's work.

---

## 1. How It Works

The `web-test` skill turns an AI agent into a QA assistant that opens a real Chrome browser, interacts like a user, captures screenshots, and produces a structured report.

```text
Your prompt → Reconnaissance → Plan & expectations → Browser run → Bugs → report.md
                                      ↑                                      ↓
                           you can adjust early                   you review & sign off
```

| Agent | You (Tester) |
|---|---|
| Maps the page and selects techniques | Define scope, exclusions, and test data |
| Writes `plan.json` with expected results before execution | Review/adjust the plan if anything is missing |
| Runs steps, takes screenshots, inspects logs | Check screenshots for failed and key passed cases |
| Logs product bugs and separates env noise | Confirm severity/priority and approve filing |
| Builds reports, exports, and optional tracker sync | Evaluate risks and decide release readiness |

---

## 2. First-Time Setup

1. Ensure **Python 3.10+**, **Node.js 22+ LTS** (**26+ recommended**), and **Google Chrome** are installed — or use the included **Docker** setup (`docker compose run --rm web-test`).
2. Run the diagnostic helper (it does **not** install anything globally without `-Install` / `--install`):
   - **Windows 11 (PowerShell):**
     ```powershell
     powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
     ```
   - **macOS / Linux:**
     ```bash
     sh scripts/setup.sh
     ```
3. Optional speed boost (especially on Windows): install `@playwright/cli@0.1.27` globally with `-Install` / `--install`.
### Using the Skill in Any IDE or With Any AI Agent

The skill is **not tied to Antigravity or any specific model**: everything runs on Python stdlib, `@playwright/cli`, and a standard `SKILL.md`.

| Scenario | Setup | How to run |
|---|---|---|
| **Antigravity** | Place `web-test-skill` in your project/user skills folder (or open it as a workspace) | Describe the testing request in chat — the agent reads `SKILL.md` automatically |
| **Claude Code / Codex / Cursor** (`SKILL.md` support) | Add `web-test-skill` to the tool's skills/instructions folder | Describe your task (mention `web-test` if needed) |
| **VS Code + Copilot / Windsurf / JetBrains AI / any agent with terminal** | Clone `web-test-skill` next to your project or open it in the IDE | Start your prompt with: `Read <path>/SKILL.md and follow it.` |
| **Web chat without terminal access** | Attach `SKILL.md` and `references/test-design.md` | Ask for `plan.json` and commands, then execute them locally |

**Standard workflow on a new machine (5 steps):**
1. Clone the repository: `git clone https://github.com/alekskobelev/web-test-skill.git && cd web-test-skill`.
2. Run `scripts\setup.ps1` (Windows) or `sh scripts/setup.sh` (macOS/Linux) once — or use Docker (`docker compose run --rm web-test`).
3. Give the agent a task using a template from Section 4 (URL, scope, exclusions, test data, report language).
4. Review the proposed plan before execution (expectations must be concrete and observable).
5. Open `web-test-runs/.../report.md` and `evidence/screenshots/` (Section 6), then optionally export (`export-cases` / `export-bugs`), diff (`diff`), or prune (`prune`).

> **Not synced via git:** `web-test-runs/` is gitignored and stays on the machine where tests ran; API tokens (`GITHUB_TOKEN`, `YANDEX_TRACKER_TOKEN`, `WEBTEST_SYNC_WEBHOOK_TOKEN`) must be configured per machine/CI; behind corporate proxies ensure access to `registry.npmjs.org` (or use Docker).

---

## 3. Writing Effective Prompts

Include **5 items**: (1) target URL, (2) in-scope features, (3) out-of-scope actions, (4) test credentials if required, and (5) report expectations (language, viewports, atomicity).

| Weak prompt | Strong prompt |
|---|---|
| "Check example.com" | "Test https://www.saucedemo.com/: login as `standard_user` / `secret_sauce`, price sorting, add/remove cart item. Do not touch checkout. Report in English." |
| "See if login looks fine" | "Check login on saucedemo: valid credentials, `locked_out_user`, wrong password, and empty fields. Record expectations before running." |
| "Check mobile view" | "Check https://example.com/ at 390×844 using two atomic cases: (1) no horizontal overflow (`scrollWidth <= clientWidth`), (2) visual polish of buttons and icons." |

---

## 4. Prompt Templates (Copy-Paste)

### 4.1. URL only (`input_type: url`)
```text
Test https://www.saucedemo.com/ using the web-test skill.
In scope: login (standard_user / secret_sauce), catalog sorting, add/remove in cart.
Out of scope: checkout and footer links.
Deliver plan.json with pre-run expectations, screenshots, bug reports, and report.md (--lang en).
```

### 4.2. Quick smoke check
```text
Run a quick smoke check on https://www.saucedemo.com/ (max 5–6 P0 cases).
Cover the main flow as standard_user / secret_sauce: login → catalog → add item → cart.
Give a short report and list everything left untested.
```

### 4.3. Existing test case (`input_type: test_case`)
```text
Execute this test case on https://www.saucedemo.com/ and add 2–3 negative/boundary variants:

Preconditions: login page is open.
Data: standard_user / secret_sauce.
Steps:
1. Fill Username and Password, click Login.
2. Add "Sauce Labs Backpack" to cart.
3. Open the cart.
Expected: "Sauce Labs Backpack", price $29.99, quantity 1.
```

### 4.4. Requirements (`input_type: requirements`)
```text
Verify login on https://www.saucedemo.com/ against these requirements:
- REQ-1: valid credentials navigate to /inventory.html.
- REQ-2: locked_out_user stays on / with a lock-out message.
- REQ-3: empty fields or invalid password show an error and deny access.
Link each case with requirement_id and source="requirements". Report in English.
```

### 4.5. Bug reproduction (`input_type: bug_report`)
```text
A user reports that under problem_user / secret_sauce on https://www.saucedemo.com/:
1) catalog sorting does not change order;
2) all product cards show the same image.
Reproduce both and file two separate bug reports with screenshots, expected, and actual.
```

### 4.6. Checklist (`input_type: checklist`)
```text
Run this checklist on https://example.com/ (one atomic case + screenshot per item, --lang en):
- [ ] Homepage returns HTTP 200 with zero site console errors.
- [ ] All images load cleanly and have non-empty alt text.
- [ ] Navigation links point to valid sections.
- [ ] Unknown URL returns HTTP 404.
- [ ] No horizontal overflow at 1280×720 or 390×844.
```

---

## 5. Safety Rules

Never paste into chat:
- real production passwords,
- payment card details, SMS codes, or personal customer data,
- private API keys, tokens, or live session cookies.

When a test requires real payments, sending emails, deleting real data, or missing credentials, the agent should **stop, ask you, and mark the case `blocked`**. Secrets appearing in logs or `console_errors` are automatically masked by `redact_secrets()`.

---

## 6. Report Review Checklist (2–3 Minutes)

- [ ] Expectations in `plan.json` are concrete and observable (URL, text, counts, order).
- [ ] Screenshots in `evidence/screenshots/` actually prove each `failed` and key `passed` verdict.
- [ ] Third-party noise (`events.backtrace.io`, antivirus scripts) is in `observations.md` or `ignore_hosts`, not filed as product bugs.
- [ ] Bugs have reproducible steps, `environment`, `expected`, and `actual`.
- [ ] Check both metrics: **Coverage** = `(passed + failed) / total`, **Pass rate** = `passed / (passed + failed)`.
- [ ] Optional verification: `python -B scripts/webtest.py validate "<run_dir>" --check-root --strict`.

---

## 7. Exports, Pruning, and Tracker Sync

```bash
# Offline exports
python -B scripts/webtest.py export-cases "<run_dir>" --format testit-csv --out "<run_dir>/exports/cases.csv"
python -B scripts/webtest.py export-bugs "<run_dir>" --format github-md --out "<run_dir>/exports/bugs_github.md"
python -B scripts/webtest.py export-bugs "<run_dir>" --format tracker-md --out "<run_dir>/exports/bugs_tracker.md"

# Optional API sync (always preview first with --dry-run)
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider github --target owner/repo --dry-run

# Clean up raw/ auto-snapshots when no failed/blocked cases exist
python -B scripts/webtest.py prune "<run_dir>" --keep-failed-only
```

---

## 8. Troubleshooting

| Symptom | Cause & fix |
|---|---|
| `python3` opens Microsoft Store on Windows | Use `python` or `py -3`. |
| `[warn] node v22/v24` in `doctor` | Supported LTS, no blocker; Node.js 26+ is recommended for upcoming compatibility. |
| `[FAIL] node v20` or older | Upgrade to Node.js 22+ LTS (26+ recommended), or run in Docker. |
| Slow clicks on Windows | Run `scripts\setup.ps1 -Install` to install `@playwright/cli@0.1.27` globally. |
| `403` / proxy error on npm | Check corporate proxy access to `registry.npmjs.org` or use the Docker image. |
| Unexpected `alert` / `confirm` | Text is recorded as actual result, then dismissed via `dialog-accept` / `dialog-dismiss`. |
| Stray files in skill root | Always use `webtest.py pw`/`batch` and `--filename=`; verify with `validate --check-root`. |
