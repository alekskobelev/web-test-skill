# Run Artifacts

**Language:** [RU](../artifacts.md) | **EN**

```text
<runs_root>/                               # ./web-test-runs (or $WEBTEST_RUNS_DIR / --out)
└── YYYY-MM-DD_HH-MM-SS_<host>_<slug>/
    ├── plan.json                          # plan, techniques, atomic cases, optional ignore_hosts / ignore_console_patterns
    ├── observations.md                    # optional env noise & non-bug notes
    ├── report.md / report.json / report.junit.xml
    ├── diff.md / diff.json                # optional regression diff output
    ├── meta/
    │   ├── cli.config.json                # playwright-cli config (outputDir -> ../raw)
    │   └── sync-state.json                # idempotency & pulled remote statuses
    ├── results/TC-001.json
    ├── bugs/B-001.json
    ├── evidence/{screenshots,snapshots,logs}/
    ├── exports/                           # TestIT CSV, tracker/GitHub Markdown
    └── raw/                               # auto-snapshots and cwd for pw/batch
```

## Key Commands

- `result <run> <TC-ID> <passed|failed|blocked|skipped> --actual ... --evidence ...`
- `bug <run> --case <TC-ID> --severity <critical|major|minor|trivial> --priority <P0..P3> --title ... --step ... --expected ... --actual ... [--environment ...]` (auto-inherits `plan.environment` when omitted).
- `batch <run> <steps.json>` — runs steps in one live session (`expect_contains`, `expect_regex`, `save_log` under `evidence/logs/`, `filter_noise`).
- `prune <run> [--keep-failed-only] [--dry-run]` — cleans `raw/`.
- `report <run> [--lang ru|en] [--format md|json|junit]`
- `gate <run> [--max-failed N] [--max-blocked N] [--min-coverage P] [--min-pass-rate P] [--fail-on-severity ...]`
- `diff <run_a> <run_b> [--format md|json] [--out FILE] [--fail-on-regression]`
- `export-cases <run> --format testit-csv` / `export-bugs <run> --format tracker-md|github-md`
- `sync-bugs <run> --provider github|yandex-tracker|webhook [--dry-run] [--force] [--only ...]`
- `pull-bugs <run> --provider github|yandex-tracker [--dry-run] [--only ...]`

Metrics: `Coverage = (passed + failed) / total`, `Pass rate = passed / (passed + failed)`.
Optional case traceability fields: `source`, `requirement_id` (rendered in `report.md`, `report.json`, and appended as `Source,Requirement ID` in CSV).
