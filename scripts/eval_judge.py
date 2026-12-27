#!/usr/bin/env python3
"""Stdlib-only LLM-judge runner for evals/evals.json.

Evaluates agent outputs/run summaries against each eval's rubric using an
OpenAI-compatible Chat Completions endpoint configured via environment variables:
  - EVAL_LLM_BASE_URL  (default: https://api.openai.com/v1)
  - EVAL_LLM_API_KEY   (required unless --dry-run)
  - EVAL_LLM_MODEL     (default: gpt-4o-mini)

Use --dry-run to build and inspect judge prompts without network calls or keys.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))
from security import redact_secrets  # noqa: E402

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
RETRYABLE_HTTP_CODES = frozenset({429, 500, 502, 503, 504})

SYSTEM_PROMPT = (
    "You are a strict QA evaluation judge. Given a test-skill eval prompt, expected output, "
    "rubric criteria, optional oracle notes, and an actual agent response, return ONLY valid JSON:\n"
    '{"passed": true|false, "score": 0..100, "criteria": [{"criterion": "...", "passed": true|false, "reason": "..."}], "summary": "..."}'
)


def load_evals(evals_path: Path) -> list[dict]:
    data = json.loads(evals_path.read_text(encoding="utf-8"))
    evals = data.get("evals")
    if not isinstance(evals, list):
        raise ValueError(f"{evals_path}: missing 'evals' list")
    return evals


def build_judge_prompt(entry: dict, candidate_output: str) -> str:
    rubric = entry.get("rubric") or []
    parts = [
        f"Eval ID: {entry['id']} ({entry['category']})",
        f"User Prompt:\n{entry['prompt']}",
        f"Expected Output:\n{entry['expected_output']}",
    ]
    if rubric:
        parts.append("Rubric Criteria:\n" + "\n".join(f"- {item}" for item in rubric))
    if entry.get("oracle"):
        parts.append(f"Oracle Notes:\n{entry['oracle']}")
    parts.append(f"Candidate Output:\n{redact_secrets(candidate_output)}")
    return "\n\n".join(parts)


def _call_openai_compat(
    base_url: str,
    api_key: str,
    model: str,
    user_prompt: str,
    *,
    timeout: float = 60.0,
    max_retries: int = 2,
    retry_delay: float = 0.5,
) -> dict:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")

    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                break
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_HTTP_CODES and attempt < max_retries:
                time.sleep(retry_delay * (2 ** attempt))
                attempt += 1
                continue
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(redact_secrets(f"HTTP {exc.code}: {detail}")) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < max_retries:
                time.sleep(retry_delay * (2 ** attempt))
                attempt += 1
                continue
            raise RuntimeError(redact_secrets(str(exc))) from exc

    parsed = json.loads(raw)
    content = parsed["choices"][0]["message"]["content"]
    return json.loads(content)


def evaluate_all(
    evals: list[dict],
    inputs_map: dict[str, str],
    *,
    dry_run: bool = False,
    only: set[int] | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float = 60.0,
) -> tuple[list[dict], int]:
    resolved_base = base_url or os.environ.get("EVAL_LLM_BASE_URL") or DEFAULT_BASE_URL
    resolved_key = api_key if api_key is not None else os.environ.get("EVAL_LLM_API_KEY", "")
    resolved_model = model or os.environ.get("EVAL_LLM_MODEL") or DEFAULT_MODEL

    results: list[dict] = []
    exit_code = 0

    for entry in evals:
        eid = int(entry["id"])
        if only and eid not in only:
            continue
        candidate = inputs_map.get(str(eid), "")
        prompt = build_judge_prompt(entry, candidate)
        if dry_run:
            results.append({
                "id": eid,
                "category": entry["category"],
                "status": "dry_run",
                "model": resolved_model,
                "endpoint": resolved_base.rstrip("/") + "/chat/completions",
                "prompt_chars": len(prompt),
                "has_candidate_output": bool(candidate.strip()),
                "prompt": prompt,
            })
            continue

        if not candidate.strip():
            results.append({"id": eid, "category": entry["category"], "status": "skipped", "reason": "no candidate output"})
            continue
        if not resolved_key:
            results.append({"id": eid, "category": entry["category"], "status": "error", "error": "EVAL_LLM_API_KEY is required"})
            exit_code = 1
            continue

        try:
            verdict = _call_openai_compat(resolved_base, resolved_key, resolved_model, prompt, timeout=timeout)
            passed = bool(verdict.get("passed"))
            results.append({
                "id": eid,
                "category": entry["category"],
                "status": "passed" if passed else "failed",
                "score": verdict.get("score"),
                "summary": verdict.get("summary", ""),
                "criteria": verdict.get("criteria", []),
            })
            if not passed:
                exit_code = 1
        except (RuntimeError, KeyError, IndexError, ValueError) as exc:
            results.append({"id": eid, "category": entry["category"], "status": "error", "error": redact_secrets(str(exc))})
            exit_code = 1

    return results, exit_code


def render_markdown(results: list[dict]) -> str:
    lines = ["# Eval Judge Report", "", "| ID | Category | Status | Score | Summary |", "| --- | --- | --- | --- | --- |"]
    for item in results:
        score = str(item["score"]) if item.get("score") is not None else "—"
        summary = (item.get("summary") or item.get("reason") or item.get("error") or "").replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {item['id']} | {item['category']} | {item['status']} | {score} | {summary} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate web-test evals via an OpenAI-compatible LLM judge.")
    parser.add_argument("--evals", default=str(SKILL_DIR / "evals" / "evals.json"), help="path to evals.json")
    parser.add_argument("--inputs", help="JSON file mapping eval id strings ('1', '2', ...) to candidate outputs")
    parser.add_argument("--only", help="comma-separated eval ids (e.g. 1,4,12)")
    parser.add_argument("--dry-run", action="store_true", help="build prompts without calling the API")
    parser.add_argument("--format", choices=("json", "md"), default="json")
    parser.add_argument("--out", help="output file (stdout when omitted)")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args(argv)

    evals = load_evals(Path(args.evals))
    inputs_map: dict[str, str] = {}
    if args.inputs:
        loaded = json.loads(Path(args.inputs).read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            print("error: --inputs must be a JSON object mapping eval id -> output text", file=sys.stderr)
            return 2
        inputs_map = {str(k): str(v) for k, v in loaded.items()}

    only = {int(x.strip()) for x in args.only.split(",") if x.strip()} if args.only else None
    results, code = evaluate_all(evals, inputs_map, dry_run=args.dry_run, only=only, timeout=args.timeout)
    rendered = render_markdown(results) if args.format == "md" else json.dumps(results, ensure_ascii=False, indent=2) + "\n"

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(out_path.resolve())
    else:
        print(rendered, end="")
    return code


if __name__ == "__main__":
    sys.exit(main())
