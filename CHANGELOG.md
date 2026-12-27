# Changelog

All notable changes to `web-test` are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-27

### Added
- End-to-end black-box web testing skill (`SKILL.md`) driven by `@playwright/cli@0.1.27`.
- Cross-platform launchers: POSIX `scripts/pw`, Python `scripts/pw.py`, Windows `scripts/pw.cmd` / `scripts/pw.ps1`, and `webtest.py pw` / `batch`.
- Strict timestamped run directory layout (`YYYY-MM-DD_HH-MM-SS_<host>_<slug>/`) with `meta/`, `evidence/{screenshots,snapshots,logs}/`, `results/`, `bugs/`, `exports/`, and `raw/`.
- Quality controls: `validate --check-root --strict`, `coverage` + `pass_rate` metrics, traceability (`source`, `requirement_id`), environment inheritance on bugs, `ignore_hosts` / `ignore_console_patterns` noise filtering, and `prune --keep-failed-only`.
- Reporting & CI/CD: `report --format md|json|junit`, `gate`, `diff --fail-on-regression`, `export-cases` (`testit-csv`), `export-bugs` (`tracker-md`, `github-md`), and `sync-bugs` (`github`, `yandex-tracker`, `webhook`) with retry/backoff and `--dry-run`.
- Unified platform-neutral `scripts/ci_check.py` (tests, root cleanliness, LF/CRLF check, optional `--browser-smoke`), plus GitHub Actions (`.github/workflows/ci.yml`), GitLab CI (`.gitlab-ci.yml`), and `Jenkinsfile`.
- Docker support (`Dockerfile` with non-root `USER node`, `docker-compose.yml`, `.dockerignore`) and onboarding scripts (`scripts/setup.ps1`, `scripts/setup.sh`).
- Bilingual user documentation (`README.md`, `README.en.md`, `docs/tester-guide.md`, `docs/en/tester-guide.md`, `docs/ci-cd.md`, `docs/en/ci-cd.md`, `docs/examples/sample-report.md`).
- Security module (`scripts/security.py`) with extended secret redaction (`Authorization`, `Cookie`, JSON/query secrets, `ghp_`, `github_pat_`, `AKIA`, `sk-`).
- Modular reporting engine (`scripts/reporting.py`).
- Zero-dependency stdlib `unittest` suite (110+ tests, pytest-compatible) including `docs ↔ code` contracts and an offline `http.server` E2E smoke test.
