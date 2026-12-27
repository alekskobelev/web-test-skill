#!/usr/bin/env python3
"""Optional stdlib-only bug sync adapter for web-test runs.

Supports:
  - github         : GitHub Issues REST API (GITHUB_TOKEN)
  - yandex-tracker : Yandex Tracker v2 REST API (YANDEX_TRACKER_TOKEN + org header)
  - webhook        : Generic REST/webhook adapter for TestIT or custom TMS (WEBTEST_SYNC_WEBHOOK_URL)

All credentials are read strictly from environment variables and never persisted or printed.
Use --dry-run to preview requests without network access or tokens.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

sys.dont_write_bytecode = True

PROVIDERS = ("github", "yandex-tracker", "webhook")
SYNC_STATE_REL = Path("meta") / "sync-state.json"
RETRYABLE_HTTP_CODES = frozenset({429, 500, 502, 503, 504})


def _load_state(run_dir: Path) -> dict:
    path = run_dir / SYNC_STATE_REL
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(run_dir: Path, state: dict) -> None:
    path = run_dir / SYNC_STATE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _bug_markdown(bug: dict, redact: Callable[[str], str], *, ru: bool = False) -> str:
    lines: list[str] = []
    if ru:
        lines.append(f"**Серьёзность:** {bug['severity']} | **Приоритет:** {bug['priority']} | **Тип:** {bug['type']}")
        if bug.get("case_id"):
            lines.append(f"**Кейс:** `{bug['case_id']}`")
        if bug.get("environment"):
            lines.append(f"**Окружение:** {bug['environment']}")
        if bug.get("reproducibility"):
            lines.append(f"**Воспроизводимость:** {bug['reproducibility']}")
        lines.append("")
        if bug.get("preconditions"):
            lines += ["**Предусловия:**", bug["preconditions"], ""]
        lines.append("**Шаги воспроизведения:**")
        lines += [f"{idx}. {step}" for idx, step in enumerate(bug.get("steps") or [], 1)]
        lines += ["", f"**Ожидаемый результат:** {bug['expected']}", f"**Фактический результат:** {bug['actual']}"]
    else:
        lines.append(f"**Severity:** `{bug['severity']}` | **Priority:** `{bug['priority']}` | **Type:** `{bug['type']}`")
        if bug.get("case_id"):
            lines.append(f"**Case:** `{bug['case_id']}`")
        if bug.get("environment"):
            lines.append(f"**Environment:** {bug['environment']}")
        if bug.get("reproducibility"):
            lines.append(f"**Reproducibility:** {bug['reproducibility']}")
        lines.append("")
        if bug.get("preconditions"):
            lines += ["### Preconditions", bug["preconditions"], ""]
        lines.append("### Steps to Reproduce")
        lines += [f"{idx}. {step}" for idx, step in enumerate(bug.get("steps") or [], 1)]
        lines += ["", "### Expected Behavior", bug["expected"], "", "### Actual Behavior", bug["actual"]]
    if bug.get("console_errors"):
        lines += ["", "**Ошибки консоли:**" if ru else "### Console Errors"]
        for line in bug["console_errors"]:
            lines.append(f"- `{redact(line)}`")
    if bug.get("evidence"):
        lines += ["", "**Доказательства:**" if ru else "### Evidence"]
        for item in bug["evidence"]:
            lines.append(f"- `{item}`")
    return "\n".join(lines).rstrip() + "\n"


def _build_request(
    provider: str,
    target: str,
    bug: dict,
    redact: Callable[[str], str],
    *,
    dry_run: bool,
) -> tuple[str, dict[str, str], dict]:
    if provider == "github":
        if "/" not in target:
            raise ValueError("GitHub --target must be in 'owner/repo' format")
        url = f"https://api.github.com/repos/{target}/issues"
        token = os.environ.get("GITHUB_TOKEN", "")
        if not token and not dry_run:
            raise RuntimeError("GITHUB_TOKEN environment variable is required")
        headers = {
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "web-test-skill",
            "Authorization": f"Bearer {token or '***'}",
        }
        payload = {
            "title": f"[{bug['id']}] {bug['title']}",
            "body": _bug_markdown(bug, redact, ru=False),
            "labels": ["bug", f"severity:{bug['severity']}", f"priority:{bug['priority']}"],
        }
        return url, headers, payload

    if provider == "yandex-tracker":
        if not target:
            raise ValueError("Yandex Tracker --target must be a queue key (e.g. 'QA')")
        url = "https://api.tracker.yandex.net/v2/issues/"
        token = os.environ.get("YANDEX_TRACKER_TOKEN", "")
        org_id = os.environ.get("YANDEX_TRACKER_ORG_ID", "")
        cloud_org_id = os.environ.get("YANDEX_TRACKER_CLOUD_ORG_ID", "")
        if not dry_run:
            if not token:
                raise RuntimeError("YANDEX_TRACKER_TOKEN environment variable is required")
            if not (org_id or cloud_org_id):
                raise RuntimeError("Set YANDEX_TRACKER_ORG_ID or YANDEX_TRACKER_CLOUD_ORG_ID")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"OAuth {token or '***'}",
        }
        if org_id or (dry_run and not cloud_org_id):
            headers["X-Org-ID"] = org_id or "<YANDEX_TRACKER_ORG_ID>"
        else:
            headers["X-Cloud-Org-ID"] = cloud_org_id
        payload = {
            "queue": target,
            "summary": f"[{bug['id']}] {bug['title']}",
            "description": _bug_markdown(bug, redact, ru=True),
            "type": "bug",
        }
        return url, headers, payload

    if provider == "webhook":
        url = target or os.environ.get("WEBTEST_SYNC_WEBHOOK_URL", "")
        if not url and not dry_run:
            raise RuntimeError("Provide webhook URL via --target or WEBTEST_SYNC_WEBHOOK_URL")
        if not url:
            url = "https://example.invalid/webhook/testit"
        token = os.environ.get("WEBTEST_SYNC_WEBHOOK_TOKEN", "")
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        safe_bug = dict(bug)
        if safe_bug.get("console_errors"):
            safe_bug["console_errors"] = [redact(line) for line in safe_bug["console_errors"]]
        payload = {
            "source": "web-test",
            "event": "bug_sync",
            "bug": safe_bug,
        }
        return url, headers, payload

    raise ValueError(f"Unsupported provider: {provider}")


def _redact_headers(headers: dict[str, str]) -> dict[str, str]:
    masked = dict(headers)
    for key in list(masked):
        if key.lower() in ("authorization", "cookie", "x-api-key"):
            scheme = masked[key].split(" ", 1)[0] if " " in masked[key] else ""
            masked[key] = f"{scheme} ***".strip()
    return masked


def _send_with_retry(
    req: urllib.request.Request,
    *,
    timeout: float,
    max_retries: int,
    retry_delay: float,
) -> tuple[int, str]:
    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_resp = resp.read().decode("utf-8", errors="replace")
                return getattr(resp, "status", 200), raw_resp
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_HTTP_CODES and attempt < max_retries:
                time.sleep(retry_delay * (2 ** attempt))
                attempt += 1
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < max_retries:
                time.sleep(retry_delay * (2 ** attempt))
                attempt += 1
                continue
            raise


def sync_bugs(
    run_dir: Path,
    bugs: dict[str, dict],
    *,
    provider: str,
    target: str,
    dry_run: bool = False,
    force: bool = False,
    only: set[str] | None = None,
    redact: Callable[[str], str] = lambda s: s,
    timeout: float = 30.0,
    max_retries: int = 2,
    retry_delay: float = 0.5,
) -> tuple[list[dict], int]:
    """Sync selected bugs to an external tracker or print dry-run previews.

    Returns (results_list, exit_code).
    """
    state = _load_state(run_dir)
    provider_state = state.setdefault(provider, {})
    results: list[dict] = []
    exit_code = 0

    for bug_id in sorted(bugs):
        if only and bug_id not in only:
            continue
        bug = bugs[bug_id]
        existing = provider_state.get(bug_id)
        if existing and not force:
            results.append({
                "bug_id": bug_id,
                "status": "skipped",
                "reason": "already synced",
                "remote": existing,
            })
            continue

        try:
            url, headers, payload = _build_request(provider, target, bug, redact, dry_run=dry_run)
        except (ValueError, RuntimeError) as exc:
            results.append({"bug_id": bug_id, "status": "error", "error": redact(str(exc))})
            exit_code = 1
            continue

        if dry_run:
            results.append({
                "bug_id": bug_id,
                "status": "dry_run",
                "provider": provider,
                "url": url,
                "headers": _redact_headers(headers),
                "payload": payload,
            })
            continue

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            status_code, raw_resp = _send_with_retry(
                req, timeout=timeout, max_retries=max_retries, retry_delay=retry_delay,
            )
            parsed = json.loads(raw_resp) if raw_resp.strip() else {}
            remote = {
                "url": parsed.get("html_url") or parsed.get("url") or parsed.get("self") or "",
                "key": parsed.get("key") or parsed.get("number") or parsed.get("id") or "",
                "status_code": status_code,
            }
            provider_state[bug_id] = remote
            results.append({"bug_id": bug_id, "status": "synced", "remote": remote})
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            results.append({
                "bug_id": bug_id,
                "status": "error",
                "error": redact(f"HTTP {exc.code}: {detail}"),
            })
            exit_code = 1
        except (urllib.error.URLError, OSError, ValueError) as exc:
            results.append({"bug_id": bug_id, "status": "error", "error": redact(str(exc))})
            exit_code = 1

    if not dry_run and any(item["status"] == "synced" for item in results):
        _save_state(run_dir, state)

    return results, exit_code


def _build_pull_request(
    provider: str,
    remote: dict,
    *,
    dry_run: bool,
) -> tuple[str, dict[str, str]]:
    if provider == "github":
        url = remote.get("url", "")
        if "github.com/" in url and "/issues/" in url:
            repo_and_num = url.split("github.com/", 1)[1].split("?", 1)[0]
            api_url = f"https://api.github.com/repos/{repo_and_num}"
        else:
            raise ValueError(f"Cannot derive GitHub API URL from {url!r}")
        token = os.environ.get("GITHUB_TOKEN", "")
        if not token and not dry_run:
            raise RuntimeError("GITHUB_TOKEN environment variable is required")
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "web-test-skill",
            "Authorization": f"Bearer {token or '***'}",
        }
        return api_url, headers

    if provider == "yandex-tracker":
        key = str(remote.get("key") or "").strip()
        if not key:
            raise ValueError("Missing Yandex Tracker issue key in meta/sync-state.json")
        api_url = f"https://api.tracker.yandex.net/v2/issues/{key}"
        token = os.environ.get("YANDEX_TRACKER_TOKEN", "")
        org_id = os.environ.get("YANDEX_TRACKER_ORG_ID", "")
        cloud_org_id = os.environ.get("YANDEX_TRACKER_CLOUD_ORG_ID", "")
        if not dry_run:
            if not token:
                raise RuntimeError("YANDEX_TRACKER_TOKEN environment variable is required")
            if not (org_id or cloud_org_id):
                raise RuntimeError("Set YANDEX_TRACKER_ORG_ID or YANDEX_TRACKER_CLOUD_ORG_ID")
        headers = {"Authorization": f"OAuth {token or '***'}"}
        if org_id or (dry_run and not cloud_org_id):
            headers["X-Org-ID"] = org_id or "<YANDEX_TRACKER_ORG_ID>"
        else:
            headers["X-Cloud-Org-ID"] = cloud_org_id
        return api_url, headers

    raise ValueError(f"pull-bugs does not support provider: {provider}")


def _extract_remote_status(provider: str, parsed: dict) -> tuple[str, str | None]:
    if provider == "github":
        return str(parsed.get("state") or "unknown"), parsed.get("closed_at")
    status_obj = parsed.get("status") or {}
    status_key = status_obj.get("key") if isinstance(status_obj, dict) else str(status_obj or "unknown")
    return str(status_key), parsed.get("resolvedAt") or parsed.get("updatedAt")


def pull_bugs(
    run_dir: Path,
    *,
    provider: str,
    dry_run: bool = False,
    only: set[str] | None = None,
    redact: Callable[[str], str] = lambda s: s,
    timeout: float = 30.0,
    max_retries: int = 2,
    retry_delay: float = 0.5,
) -> tuple[list[dict], int]:
    """Fetch remote statuses for previously synced bugs and update meta/sync-state.json."""
    state = _load_state(run_dir)
    provider_state = state.get(provider)
    if not isinstance(provider_state, dict) or not provider_state:
        return [], 0

    results: list[dict] = []
    exit_code = 0
    changed = False
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    for bug_id in sorted(provider_state):
        if only and bug_id not in only:
            continue
        remote = provider_state[bug_id]
        try:
            url, headers = _build_pull_request(provider, remote, dry_run=dry_run)
        except (ValueError, RuntimeError) as exc:
            results.append({"bug_id": bug_id, "status": "error", "error": redact(str(exc))})
            exit_code = 1
            continue

        if dry_run:
            results.append({
                "bug_id": bug_id,
                "status": "dry_run",
                "provider": provider,
                "url": url,
                "headers": _redact_headers(headers),
            })
            continue

        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            _code, raw_resp = _send_with_retry(
                req, timeout=timeout, max_retries=max_retries, retry_delay=retry_delay,
            )
            parsed = json.loads(raw_resp) if raw_resp.strip() else {}
            new_status, closed_at = _extract_remote_status(provider, parsed)
            prev_status = remote.get("remote_status")
            remote["remote_status"] = new_status
            if closed_at:
                remote["closed_at"] = closed_at
            remote["last_pulled_at"] = now_iso
            changed = True
            results.append({
                "bug_id": bug_id,
                "status": "updated" if prev_status != new_status else "unchanged",
                "from_status": prev_status,
                "remote_status": new_status,
                "closed_at": closed_at,
            })
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            results.append({"bug_id": bug_id, "status": "error", "error": redact(f"HTTP {exc.code}: {detail}")})
            exit_code = 1
        except (urllib.error.URLError, OSError, ValueError) as exc:
            results.append({"bug_id": bug_id, "status": "error", "error": redact(str(exc))})
            exit_code = 1

    if not dry_run and changed:
        _save_state(run_dir, state)

    return results, exit_code
