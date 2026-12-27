# SauceDemo (`https://www.saucedemo.com/`) — Starter Dossier

**Language:** [RU](../saucedemo.md) | **EN**

Verified 24.12.2026 (`playwright-cli` 0.1.27, Chrome, `1280×720`). Starter map, not an oracle — record expectations before execution.

## Accounts (password: `secret_sauce`)
`standard_user`, `locked_out_user`, `problem_user`, `performance_glitch_user`, `error_user`, `visual_user`.

## Observed Behavior
- `standard_user`: login → `/inventory.html` (~1.8 s); all 4 sort options work properly.
- `locked_out_user`: stays on `/` with error `Epic sadface: Sorry, this user has been locked out.` (expected account behavior).
- `problem_user`: sort options do not reorder items; all 6 product images use `sl-404-Cq1a9k9X.jpg` (distinct `alt` text).
- `performance_glitch_user`: login succeeds in ~6 s vs ~1.8 s for `standard_user`.
- `error_user`: changing sort opens `alert` `"Sorting is broken! This error has been reported to Backtrace."` (close via `dialog-accept`/`dialog-dismiss`).
- `visual_user`: prices mismatch nominal values and change on each sort.

## Console Noise
- `[ERROR] 401 (Unauthorized)` on `events.backtrace.io/...` — third-party telemetry, add to `ignore_hosts` or `observations.md` (not a product bug).
