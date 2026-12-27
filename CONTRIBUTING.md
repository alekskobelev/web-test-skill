# Contributing

Thank you for contributing to `web-test`!

## Guidelines

1. **Zero runtime dependencies:** keep all code in `scripts/` strictly Python 3.10+ standard library.
2. **Line endings:** follow `.gitattributes` (`LF` for `.py`, `.md`, `.yml`, `.json`, `.sh`, `scripts/pw`, `Dockerfile`; `CRLF` for `.cmd`, `.ps1`).
3. **Contracts:** when adding/renaming a test-design technique, keep `scripts/case_structure.py` (`TECHNIQUES`) and `references/test-design.md` in sync — the test suite enforces this.
4. **Root cleanliness:** never commit run artifacts (`web-test-runs/`) or bytecode caches (`__pycache__/`).

## Before Opening a PR

Run the unified CI check:

```bash
python -B scripts/ci_check.py
```

If you changed `scripts/pw.py`, `scripts/webtest.py`, or docs, make sure `evals/evals.json` and both RU/EN user guides remain accurate.
