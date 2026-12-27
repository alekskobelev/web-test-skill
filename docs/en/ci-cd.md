# CI/CD, Docker, Tracker Sync, and Standalone Repo Setup

**Language:** [RU](../ci-cd.md) | **EN**

`web-test` is CI-agnostic: all checks live in **[scripts/ci_check.py](../../scripts/ci_check.py)**, and configs for **GitHub Actions**, **GitLab CI**, and **Jenkins** are thin wrappers around it.

---

## 1. Platform-Neutral Check (`scripts/ci_check.py`)

```bash
# Default fast gate: unittest + root cleanliness + line endings (.gitattributes)
python -B scripts/ci_check.py

# Optional real headless Chrome smoke test against a local HTML fixture
python -B scripts/ci_check.py --skip-tests --browser-smoke
```

## 2. CI Templates

| Platform | File | Push / PR | Optional `browser-smoke` |
|---|---|---|---|
| **GitHub Actions** | [.github/workflows/ci.yml](../../.github/workflows/ci.yml) | `ubuntu-latest` + `windows-latest` × Python `3.12`/`3.13` | `workflow_dispatch` (`browser_smoke=true`) + weekly `schedule` |
| **GitLab CI** | [.gitlab-ci.yml](../../.gitlab-ci.yml) | `unit_linux` (`python:3.12-slim`) + optional `unit_windows` | `schedule` or `manual` |
| **Jenkins** | [Jenkinsfile](../../Jenkinsfile) | Declarative `Check (Tests, Root, EOL)` (`sh` / `bat`) | Boolean parameter `BROWSER_SMOKE=true` |

## 3. Running in Docker

```bash
docker compose build
docker compose run --rm web-test                                   # runs doctor
docker compose run --rm web-test python3 -B scripts/ci_check.py    # runs full check
```

Runs are persisted on the host via the `./web-test-runs:/app/web-test-runs` bind mount.

## 4. Quality Gate, Regression Diff, and Tracker Sync

```bash
# Reports for CI dashboards
python -B scripts/webtest.py report "<run_dir>" --format junit
python -B scripts/webtest.py report "<run_dir>" --format json

# Quality gate (exit 1 on breach)
python -B scripts/webtest.py gate "<run_dir>" \
  --max-failed 0 --min-coverage 90 --fail-on-severity critical,major

# Regression diff (exit 1 on new failures or new critical/major bugs)
python -B scripts/webtest.py diff "<prev_run_dir>" "<run_dir>" \
  --format md --out "<run_dir>/diff.md" --fail-on-regression

# Optional bug sync (stdlib urllib.request, tokens strictly via env vars)
# Providers: github (GITHUB_TOKEN), yandex-tracker (YANDEX_TRACKER_TOKEN + YANDEX_TRACKER_ORG_ID),
#            webhook (WEBTEST_SYNC_WEBHOOK_URL, optional WEBTEST_SYNC_WEBHOOK_TOKEN for TestIT/custom REST)
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider github --target owner/repo --dry-run
```

Idempotency is stored in `<run_dir>/meta/sync-state.json`; re-runs skip already synced bugs unless `--force` is passed.

## 5. Moving `web-test/` Into a Standalone Git Repository

```bash
cd /path/to/web-test
git init -b main
git status                  # confirm web-test-runs/ and __pycache__/ are ignored
git add .
git commit -m "feat: initial web-test skill"
python -B scripts/ci_check.py

# GitHub:
git remote add origin https://github.com/<org>/<repo>.git && git push -u origin main

# GitLab:
git remote add origin https://gitlab.com/<group>/<repo>.git && git push -u origin main

# Jenkins:
# Create a Pipeline job -> "Pipeline script from SCM" -> Script Path: Jenkinsfile
```
