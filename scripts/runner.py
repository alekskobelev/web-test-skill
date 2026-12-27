"""Batch playwright-cli execution and raw/ retention helpers."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from quality import load_plan as _load_plan
from security import filter_noise_lines, redact_secrets


def _load_results(run_dir: Path) -> dict:
    out: dict = {}
    for path in sorted((run_dir / "results").glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("case_id"), str):
            out[data["case_id"]] = data
    return out

def _fail(message: str, usage: bool = False) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2 if usage else 1


def _has_session_flag(cmd_args: list[str]) -> bool:
    for token in cmd_args:
        if token == "-s" or token == "--session" or token.startswith("-s=") or token.startswith("--session="):
            return True
    return False


def _is_log_command(step_args: list[str]) -> bool:
    """Return True if step_args invokes playwright-cli's console or requests subcommand."""
    skip_next = False
    for token in step_args:
        if skip_next:
            skip_next = False
            continue
        if token in ("-s", "--session", "--config"):
            skip_next = True
            continue
        if token.startswith("-"):
            continue
        return token in ("console", "requests")
    return False


def _resolve_save_log(run_dir: Path, rel_path: str) -> Path:
    """Resolve a relative save_log path strictly under <run_dir>/evidence/logs/."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("save_log must be a non-empty relative path")
    raw = rel_path.strip()
    if Path(raw).is_absolute() or re.match(r"^[A-Za-z]:", raw):
        raise ValueError(f"save_log must be relative (got {rel_path!r})")
    parts = Path(raw.replace("\\", "/")).parts
    if ".." in parts:
        raise ValueError(f"save_log must not contain '..' traversal (got {rel_path!r})")
    logs_root = (run_dir / "evidence" / "logs").resolve()
    if len(parts) >= 2 and parts[0] == "evidence" and parts[1] == "logs":
        target = (run_dir / Path(*parts)).resolve()
    else:
        target = (logs_root / Path(*parts)).resolve()
    try:
        target.relative_to(logs_root)
    except ValueError:
        raise ValueError(f"save_log escapes evidence/logs/: {rel_path!r}")
    if target == logs_root:
        raise ValueError(f"save_log must name a file inside evidence/logs/: {rel_path!r}")
    return target


def cmd_batch(args) -> int:
    """Execute a JSON list of playwright-cli steps in one process with cwd=<run_dir>/raw."""
    run_dir = Path(args.run).resolve()
    raw_dir = run_dir / "raw"
    if not run_dir.is_dir():
        return _fail(f"run directory not found: {run_dir}", usage=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    try:
        payload = sys.stdin.read() if args.steps == "-" else Path(args.steps).read_text(encoding="utf-8")
        steps = json.loads(payload)
    except (OSError, ValueError) as exc:
        return _fail(f"cannot read batch steps JSON: {exc}", usage=True)

    if not isinstance(steps, list):
        return _fail("batch steps JSON must be a list of command arrays or {id?, args, raw?} objects", usage=True)

    plan, _ = _load_plan(run_dir)
    ignore_hosts = plan.get("ignore_hosts") if isinstance(plan.get("ignore_hosts"), list) else []
    ignore_console_patterns = (
        plan.get("ignore_console_patterns")
        if isinstance(plan.get("ignore_console_patterns"), list)
        else []
    )
    has_noise_rules = bool(ignore_hosts or ignore_console_patterns)

    try:
        import pw
    except ImportError as exc:
        return _fail(f"cannot import scripts/pw.py: {exc}")

    session_flag = f"-s={args.session}"
    results: list[dict] = []
    failed = False

    try:
        for idx, step in enumerate(steps, 1):
            step_id = f"step-{idx:02d}"
            raw_mode = False
            expect_contains = None
            expect_regex = None
            save_log_target: Path | None = None
            filter_noise_flag: bool | None = None
            if isinstance(step, list) and all(isinstance(item, str) for item in step):
                step_args = list(step)
            elif isinstance(step, dict) and isinstance(step.get("args"), list) and all(
                isinstance(item, str) for item in step["args"]
            ):
                step_id = str(step.get("id") or step_id)
                step_args = list(step["args"])
                raw_mode = bool(step.get("raw", False))
                if "expect_contains" in step and step["expect_contains"] is not None:
                    ec = step["expect_contains"]
                    if not (isinstance(ec, str) or (isinstance(ec, list) and all(isinstance(x, str) for x in ec))):
                        return _fail(f"batch step {idx}: expect_contains must be str or list[str]", usage=True)
                    expect_contains = ec
                if "expect_regex" in step and step["expect_regex"] is not None:
                    er = step["expect_regex"]
                    if not isinstance(er, str):
                        return _fail(f"batch step {idx}: expect_regex must be str", usage=True)
                    expect_regex = er
                if "save_log" in step and step["save_log"] is not None:
                    try:
                        save_log_target = _resolve_save_log(run_dir, step["save_log"])
                    except ValueError as exc:
                        return _fail(f"batch step {idx}: {exc}", usage=True)
                if "filter_noise" in step and step["filter_noise"] is not None:
                    filter_noise_flag = bool(step["filter_noise"])
            else:
                return _fail(f"batch step {idx}: expected list[str] or {{id?, args: list[str], raw?}}", usage=True)

            full_args = list(step_args)
            if not _has_session_flag(full_args):
                full_args.insert(0, session_flag)
            if raw_mode and "--raw" not in full_args:
                full_args.insert(1 if full_args[0].startswith("-s") else 0, "--raw")

            should_filter = (
                filter_noise_flag
                if filter_noise_flag is not None
                else (has_noise_rules and _is_log_command(step_args))
            )

            try:
                proc = pw.run_cli(full_args, cwd=raw_dir, capture_output=True, timeout=args.timeout)
                stdout_text = redact_secrets(proc.stdout.strip())
                stderr_text = redact_secrets(proc.stderr.strip())
                returncode = proc.returncode
            except (FileNotFoundError, OSError, subprocess.SubprocessError) as exc:
                stdout_text = ""
                stderr_text = redact_secrets(str(exc))
                returncode = 1

            removed_count = 0
            if should_filter and has_noise_rules and stdout_text:
                stdout_text, removed_count = filter_noise_lines(
                    stdout_text, ignore_hosts, ignore_console_patterns,
                )

            entry: dict = {
                "id": step_id,
                "args": step_args,
                "returncode": returncode,
                "stdout": stdout_text,
                "stderr": stderr_text,
            }
            if removed_count > 0:
                entry["filtered_lines"] = removed_count

            if save_log_target is not None:
                save_log_target.parent.mkdir(parents=True, exist_ok=True)
                log_body = stdout_text
                if stderr_text:
                    log_body = f"{log_body}\n\n[stderr]\n{stderr_text}" if log_body else stderr_text
                save_log_target.write_text(log_body + ("\n" if log_body else ""), encoding="utf-8")
                entry["log_file"] = save_log_target.relative_to(run_dir).as_posix()

            assertion_errors: list[str] = []
            if expect_contains is not None or expect_regex is not None:
                if expect_contains is not None:
                    needles = [expect_contains] if isinstance(expect_contains, str) else list(expect_contains)
                    for needle in needles:
                        if needle not in stdout_text:
                            assertion_errors.append(f"expected stdout to contain {needle!r}")
                if expect_regex is not None:
                    try:
                        if re.search(expect_regex, stdout_text) is None:
                            assertion_errors.append(f"expected stdout to match regex {expect_regex!r}")
                    except re.error as exc:
                        assertion_errors.append(f"invalid expect_regex {expect_regex!r}: {exc}")
                entry["assertions"] = {"passed": not assertion_errors, "errors": assertion_errors}

            results.append(entry)
            if entry["returncode"] != 0 or assertion_errors:
                failed = True
                if args.stop_on_error:
                    break
    finally:
        if not args.keep_open:
            try:
                pw.run_cli([session_flag, "close"], cwd=raw_dir, capture_output=True, timeout=30)
            except (FileNotFoundError, OSError, subprocess.SubprocessError):
                pass

    rendered = json.dumps(results, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(out_path.resolve())
    else:
        print(rendered, end="")
    return 1 if failed else 0


def cmd_prune(args) -> int:
    """Remove temporary files inside <run_dir>/raw/ according to retention flags."""
    run_dir = Path(args.run)
    if not run_dir.is_dir():
        return _fail(f"run directory not found: {run_dir}", usage=True)
    raw_dir = run_dir / "raw"
    if not raw_dir.is_dir():
        print("raw/ is empty (0 file(s), 0 bytes)")
        return 0
    if args.keep_failed_only:
        results = _load_results(run_dir)
        flagged = sorted(
            cid for cid, res in results.items()
            if res.get("status") in ("failed", "blocked")
        )
        if flagged:
            print(f"kept raw/: run has failed/blocked cases ({', '.join(flagged)})")
            return 0
    entries = [p for p in raw_dir.rglob("*") if p.is_file() or p.is_symlink()]
    total_bytes = 0
    for p in entries:
        try:
            total_bytes += p.lstat().st_size
        except OSError:
            pass
    if args.dry_run:
        print(f"dry-run: would remove {len(entries)} file(s) ({total_bytes} bytes) from raw/")
        return 0
    removed = 0
    for p in entries:
        p.unlink()
        removed += 1
    for sub in sorted((p for p in raw_dir.rglob("*") if p.is_dir() and not p.is_symlink()), key=lambda p: len(p.parts), reverse=True):
        try:
            sub.rmdir()
        except OSError:
            pass
    print(f"pruned {removed} file(s) ({total_bytes} bytes) from raw/")
    return 0

