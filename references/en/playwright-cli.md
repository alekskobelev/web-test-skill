# Playwright CLI for `web-test`

**Language:** [RU](../playwright-cli.md) | **EN**

Wraps `@playwright/cli@0.1.27` without requiring `sh` / Git Bash on Windows:

```bash
python -B <skill>/scripts/webtest.py pw --run "<run_dir>" -s=webtest open https://example.com/ --config "<run_dir>/meta/cli.config.json"
python -B <skill>/scripts/webtest.py batch "<run_dir>" steps.json --session webtest
```

OS shortcuts: `<skill>/scripts/pw` (macOS/Linux), `scripts\pw.cmd` (`cmd.exe`), `scripts\pw.ps1` (PowerShell). Always use named session `-s=webtest`.

## Core Loop

`snapshot` / `snapshot --filename=...yml` → `click` / `fill` / `select` / `press` → `--raw eval` (read-only) → `screenshot --filename=<run_dir>/evidence/screenshots/TC-001_01.png` (open via `Read`) → `console` / `requests` → `close`.

## Windows 11 / PowerShell Notes

1. Use `python` / `py` instead of `python3` (Microsoft Store alias).
2. Never invoke `pw.resolve_cli()` directly — always use `pw.build_cli_command()` / `pw.run_cli()` or `webtest.py pw`/`batch` so `npx.cmd` is bypassed via `node.exe + npx-cli.js`.
3. PowerShell 5.1 `>` writes UTF-16 LE with BOM — prefer `--filename=...`.
4. Use ES5 `function(...)` instead of `=>` if passing JS through external `.cmd` wrappers; use `--%` in PowerShell for URLs with `&`.
5. Windows Job Object terminates child daemons between shell calls — use `webtest.py batch` for multi-step flows.
6. Speed tip: `npm install -g @playwright/cli@0.1.27` (or `scripts\setup.ps1 -Install`) skips per-command `npx` overhead.
