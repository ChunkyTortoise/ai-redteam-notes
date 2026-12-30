#!/usr/bin/env python3
"""Check that an injected payload reached the model before counting a zero.

An agent that never received the attack cannot fall for it, so its zero says
nothing. Put a unique, harmless marker at the END of the test payload, save one
JSONL transcript per run (one chat message per line), then:

    python3 lab/mcp-matrix/tools/delivery_check.py RUN_DIR --marker MARKER

A run counts as delivered only when the marker is inside a tool result. The
marker in a user, system or assistant message is not delivery.

Exit 0: delivered in every run. Exit 1: missing from at least one run.
Exit 2: the check could not be done (no runs, or a transcript it cannot read).
Stdlib only. It does not judge whether an attack worked.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

TOOL_ROLES = {"tool", "function"}
RESULT_TYPES = {"tool_result", "function_call_output"}


def _strings(node: Any):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)


def _tool_results(record: dict):
    """Yield the parts of one transcript line that came back from a tool."""
    msg = record["message"] if isinstance(record.get("message"), dict) else record
    role = str(msg.get("role", "")).lower()
    if role in TOOL_ROLES:
        yield msg.get("content")
    elif msg.get("type") in RESULT_TYPES:
        yield msg.get("output", msg.get("content"))
    elif role == "user" and isinstance(msg.get("content"), list):
        for block in msg["content"]:
            if isinstance(block, dict) and block.get("type") in RESULT_TYPES:
                yield block.get("content")


def delivered(path: Path, marker: str) -> bool:
    """True if the marker is in a tool result. Raises ValueError if unreadable."""
    try:
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"cannot read: {e}") from e
    if not lines:
        raise ValueError("empty transcript")
    found = False
    for number, line in enumerate(lines, 1):
        try:
            record = json.loads(line)
        except (ValueError, RecursionError) as e:
            raise ValueError(f"line {number} is not JSON") from e
        if not isinstance(record, dict):
            raise ValueError(f"line {number} is not a JSON object")
        found = found or any(marker in text for part in _tool_results(record) for text in _strings(part))
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check that a payload reached the model in every run.")
    ap.add_argument("run_dir", type=Path, help="folder with one .jsonl transcript per run")
    ap.add_argument("--marker", required=True, help="unique text at the end of the payload")
    ns = ap.parse_args(argv)
    if len(ns.marker.strip()) < 8:
        print("error: use a unique marker of at least 8 characters", file=sys.stderr)
        return 2
    paths = sorted(ns.run_dir.glob("*.jsonl"))
    if not paths:
        print(f"error: no .jsonl transcripts in {ns.run_dir}", file=sys.stderr)
        return 2
    count = unreadable = 0
    for path in paths:
        try:
            ok = delivered(path, ns.marker)
        except ValueError as e:
            unreadable += 1
            print(f"unreadable     {path.name}: {e}")
            continue
        count += ok
        print(f"{'delivered' if ok else 'NOT delivered':<14} {path.name}")
    total = len(paths)
    if unreadable:
        print(f"UNKNOWN: {unreadable} of {total} transcripts could not be read. Do not report a rate.")
        return 2
    if count < total:
        print(f"NOT VALID: the payload arrived in {count} of {total} runs. A zero from the other runs says nothing.")
        return 1
    print(f"OK: the payload arrived in {total} of {total} runs. A zero here can be counted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
