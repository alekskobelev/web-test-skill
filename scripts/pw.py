#!/usr/bin/env python3
"""Cross-platform launcher for playwright-cli used by the web-test skill.

Prefers an explicit $PLAYWRIGHT_CLI_BIN, then `playwright-cli` on PATH,
otherwise falls back to the pinned npm package via npx — no global install
and no shell wrapper required.
Verified against @playwright/cli 0.1.27 — https://github.com/microsoft/playwright-cli
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

from pathlib import Path

sys.dont_write_bytecode = True

PINNED = "@playwright/cli@0.1.27"
_CMD_SPECIAL_CHARS = ' \t"&|<>^()%!'


def _quote_cmd_arg(arg: str) -> str:
    """Quote an argument for Windows .cmd/.bat execution via CreateProcess.

    subprocess.list2cmdline leaves tokens without spaces (such as URLs with `&`)
    unquoted, causing cmd.exe to split them when expanding `%*` inside the shim.
    """
    if arg and not any(ch in arg for ch in _CMD_SPECIAL_CHARS):
        return arg

    out: list[str] = []
    backslashes = 0
    for ch in arg:
        if ch == "\\":
            backslashes += 1
        elif ch == '"':
            out.append("\\" * (backslashes * 2 + 1))
            out.append('"')
            backslashes = 0
        else:
            out.append("\\" * backslashes)
            out.append(ch)
            backslashes = 0
    out.append("\\" * (backslashes * 2))
    return '"' + "".join(out) + '"'


def _build_cmd_line(parts: list[str]) -> str:
    return " ".join(_quote_cmd_arg(part) for part in parts)


def _resolve_ps1_shell() -> str | None:
    """Find pwsh or powershell, skipping Microsoft Store WindowsApps stubs when possible."""
    for candidate in ("pwsh", "powershell"):
        found = shutil.which(candidate)
        if found and "windowsapps" not in found.lower():
            return found
    return shutil.which("powershell") or shutil.which("pwsh")


def _direct_npx_cmd(cmd: list[str]) -> list[str] | None:
    """Bypass npx.cmd on Windows by calling node.exe + npx-cli.js directly if present."""
    npx_path = Path(cmd[0])
    if npx_path.stem.lower() != "npx":
        return None
    node_exe = npx_path.with_name("node.exe")
    npx_cli_js = npx_path.parent / "node_modules" / "npm" / "bin" / "npx-cli.js"
    if node_exe.is_file() and npx_cli_js.is_file():
        return [str(node_exe), str(npx_cli_js), *cmd[1:]]
    return None


def resolve_cli() -> tuple[list[str], str]:
    """Return (command_prefix, human_description) for playwright-cli.

    Raises FileNotFoundError if neither PLAYWRIGHT_CLI_BIN, playwright-cli,
    nor npx is available.
    """
    bin_path = os.environ.get("PLAYWRIGHT_CLI_BIN", "")
    if bin_path:
        return [bin_path], f"PLAYWRIGHT_CLI_BIN ({bin_path})"

    found = shutil.which("playwright-cli")
    if found:
        return [found], f"playwright-cli ({found})"

    npx = shutil.which("npx")
    if npx:
        return [npx, "--yes", PINNED], f"{PINNED} via npx ({npx})"

    raise FileNotFoundError(
        "Neither PLAYWRIGHT_CLI_BIN, playwright-cli, nor npx was found on PATH"
    )


def build_cli_command(args: list[str] | None = None) -> tuple[list[str] | str, str]:
    """Return (run_target, human_description) ready for subprocess.run(..., shell=False).

    On Windows this always applies:
    - direct ``node.exe + npx-cli.js`` bypass when ``npx.cmd``/``npx.bat`` is selected,
    - ``pwsh``/``powershell -File`` wrapping for ``.ps1`` targets (skipping WindowsApps stubs),
    - explicit ``cmd.exe`` metacharacter quoting for all other ``.cmd``/``.bat`` shims.

    Callers should prefer this helper (or ``run_cli``) over passing ``resolve_cli()``
    directly to ``subprocess.run``.
    """
    extra = list(args) if args else []
    cmd, desc = resolve_cli()
    run_target: list[str] | str = [*cmd, *extra]

    if sys.platform == "win32":
        lower = cmd[0].lower()
        if lower.endswith(".ps1"):
            shell = _resolve_ps1_shell()
            if shell:
                run_target = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", *cmd, *extra]
        elif lower.endswith((".cmd", ".bat")):
            # Prefer direct node.exe + npx-cli.js for the default npx.cmd path so cmd.exe
            # never touches args (even %VAR% or quotes+`&`). For other .cmd/.bat shims,
            # quote metacharacters explicitly so cmd.exe does not split `%*` on `&`, etc.
            direct = _direct_npx_cmd(cmd)
            if direct is not None:
                run_target = [*direct, *extra]
            else:
                run_target = _build_cmd_line([*cmd, *extra])

    return run_target, desc


def run_cli(
    args: list[str],
    *,
    cwd: str | Path | None = None,
    capture_output: bool = False,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run playwright-cli safely via ``build_cli_command`` with optional working directory."""
    run_target, _desc = build_cli_command(args)
    return subprocess.run(
        run_target,
        shell=False,
        cwd=str(cwd) if cwd is not None else None,
        capture_output=capture_output,
        text=capture_output,
        encoding="utf-8" if capture_output else None,
        errors="replace" if capture_output else None,
        timeout=timeout,
    )


def main(argv: list[str] | None = None, *, cwd: str | Path | None = None) -> int:
    """Resolve and execute playwright-cli, forwarding arguments and exit code."""
    args = sys.argv[1:] if argv is None else list(argv)

    try:
        run_target, desc = build_cli_command(args)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    try:
        result = subprocess.run(
            run_target,
            shell=False,
            cwd=str(cwd) if cwd is not None else None,
        )
    except OSError as exc:
        print(f"Failed to execute {desc}: {exc}", file=sys.stderr)
        return 1

    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
