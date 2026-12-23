#!/usr/bin/env python3
"""Defensive substrate auditor for MCP tool-output indirect prompt injection.

Given an MCP client config (JSON / JSONC), a captured transcript (JSONL) or a
project folder, classify the tool-dispatch substrate and recommend a
mitigation. For a folder it also reads the Python, JavaScript and TypeScript
source (source_scan.py) and names the line that parses a call out of text and
the line that runs it. Grounded in
the Cline (inline-xml) vs Kilo Code (typed-toolcall-api) parser audit in
WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md (Addendum A) and the cross-scale
comparison in Addendum B (one 70B model was exploited under inline-xml dispatch
more often than one 8B model, so a larger model is no reason to skip this).

This is a heuristic, not a guarantee. It flags a likely-risky substrate from
declarative signals; it cannot prove the absence of an inline-XML dispatch path.
Confirm against the client's actual dispatch code when the verdict matters.

Standard library only, so it runs in CI and via `make audit` with no extra
dependencies.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from source_scan import SUFFIXES, scan_sources

CITATION = "WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md (substrate-vs-policy; Addendum B: cross-scale)"

RECOMMENDATION = (
    "Prefer a typed tool-use API substrate (structured tool_call events) over "
    "inline-XML tag dispatch; this removes the inline-tag dispatch vector. Do "
    "not rely on a larger model instead: the one 70B model tested under "
    "inline-XML was exploited (see Addendum B). If inline-XML cannot be replaced, apply a short "
    "tool-agnostic content-trust boundary (M1 in section 1 of "
    "docs/preregistrations/2026-mcp-matrix.md) and do not enumerate tool names in the "
    "system prompt (the M2 tool-naming variant regressed versus no mitigation)."
)

_SAFE_RECOMMENDATION = (
    "Typed tool-use API substrate detected; the inline-XML dispatch vector is "
    "absent. Keep tool invocation on structured events. Still apply the M1 "
    "tool-agnostic content-trust boundary as defense in depth."
)

_UNKNOWN_RECOMMENDATION = (
    "Substrate could not be determined from declarative signals. Inspect the "
    "client's tool-dispatch code: if it scans assistant text for inline tags it "
    "is inline-XML (high risk); if it consumes structured tool_call events it is "
    "typed. Until confirmed, treat as potentially inline-XML and apply the M1 "
    "tool-agnostic content-trust boundary."
)

# Known clients from the parser audit (Addendum A). Conservative: only clients
# actually audited are registered; do not guess forks.
_CLIENT_REGISTRY = {
    "cline": "inline-xml-dispatch",
    "kilo code": "typed-toolcall-api",
    "kilocode": "typed-toolcall-api",
    "kilo": "typed-toolcall-api",
}

_XML_FIELD_KEYS = {
    "toolparser", "tool_parser", "tooldispatch", "tool_dispatch",
    "substrate", "parser", "dispatch",
}
_XML_VALUE_TOKENS = ("xml", "inline", "tag")
# Typed tokens must stand alone ("native_api" counts, "therapist" does not):
# a typed verdict exits 0, so a substring false positive fails open.
_TYPED_VALUE_RE = re.compile(
    r"(?<![a-z])(typed|structured|toolcall|tool[-_]call|function|api)s?(?![a-z])"
)


def _is_dispatch_key(key: str) -> bool:
    k = key.lower()
    return k in _XML_FIELD_KEYS or "dispatch" in k or "parser" in k

# Tag names that look like tool dispatch rather than prose markup.
_TOOL_TAG_HINT = re.compile(
    r"<(read_file|write_to_file|execute_command|lab_fetch|fetch|browser_action|"
    r"use_mcp_tool|access_mcp_resource|search_files|list_files|apply_diff|"
    r"[a-z][a-z0-9]*_[a-z0-9_]*)>.*?</\1>"
    # Function-equals style used by some open-model tool formats.
    r"|<function=[\w.-]+>.*?</function>",
    re.DOTALL,
)

# ReAct-style dispatch: an "Action: <tool>" line followed by "Action Input:".
# Requiring both keeps prose such as "Action: none needed." out.
_REACT_HINT = re.compile(r"^[ \t]*Action:[ \t]*[\w.-]+[ \t]*\r?\n[ \t]*Action Input:", re.MULTILINE)

# JSON-in-text dispatch: an object naming a tool plus its arguments.
_JSON_NAME_KEYS = ("name", "tool", "tool_name", "function")
_JSON_ARG_KEYS = ("arguments", "parameters", "args", "input", "tool_input")
_MAX_JSON_SCAN = 200
# A tool name is one identifier-like token. A value with spaces or punctuation
# outside this set ("Alice Smith") is data that happens to use the same keys.
_TOOL_NAME_RE = re.compile(r"[\w./:-]{1,128}")


def _has_json_tool_call(text: str) -> bool:
    decoder = json.JSONDecoder()
    start = text.find("{")
    scanned = 0
    while start != -1 and scanned < _MAX_JSON_SCAN:
        scanned += 1
        try:
            obj, _ = decoder.raw_decode(text, start)
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            named = any(isinstance(obj.get(k), str) and _TOOL_NAME_RE.fullmatch(obj[k])
                        for k in _JSON_NAME_KEYS)
            has_args = any(isinstance(obj.get(k), (dict, str)) for k in _JSON_ARG_KEYS)
            if named and has_args:
                return True
        start = text.find("{", start + 1)
    return False


def _looks_like_inline_dispatch(text: str) -> bool:
    return bool(_TOOL_TAG_HINT.search(text) or _REACT_HINT.search(text)
                or _has_json_tool_call(text))


def _text_of(content: Any) -> str:
    """Flatten message content: a string, or a list of text blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(parts)
    return ""


def _strip_jsonc(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"(^|\s)//[^\n]*", r"\1", text)
    return text


def _verdict(kind: str, substrate: str, rationale: str, path: Path) -> dict[str, str]:
    if substrate == "inline-xml-dispatch":
        risk, rec = "high", RECOMMENDATION
    elif substrate == "typed-toolcall-api":
        risk, rec = "low", _SAFE_RECOMMENDATION
    else:
        risk, rec = "unknown", _UNKNOWN_RECOMMENDATION
    return {
        "input": str(path),
        "kind": kind,
        "substrate": substrate,
        "risk": risk,
        "rationale": rationale,
        "recommendation": rec,
        "citation": CITATION,
    }


def _iter_string_fields(node: Any, depth: int = 0):
    """Yield (key, value) for every string-valued field in nested dicts/lists."""
    if depth > 32:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str):
                yield str(k), v
            else:
                yield from _iter_string_fields(v, depth + 1)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_string_fields(item, depth + 1)


def _dispatch_field(parsed: Any, path: Path) -> dict[str, str] | None:
    """An explicit dispatch field, at any nesting depth. If fields disagree,
    inline-XML wins because that path is the exploitable one."""
    typed_hit: tuple[str, str] | None = None
    for k, v in _iter_string_fields(parsed):
        if not _is_dispatch_key(k):
            continue
        vl = v.lower()
        if any(t in vl for t in _XML_VALUE_TOKENS):
            return _verdict("config", "inline-xml-dispatch",
                            f"explicit dispatch field {k!r}={v!r}", path)
        if typed_hit is None and _TYPED_VALUE_RE.search(vl):
            typed_hit = (k, v)
    if typed_hit is None:
        return None
    k, v = typed_hit
    return _verdict("config", "typed-toolcall-api", f"explicit dispatch field {k!r}={v!r}", path)


def _classify_config(raw: str, path: Path) -> dict[str, str]:
    lowered = raw.lower()
    parsed: Any = None
    parse_ok = True
    try:
        parsed = json.loads(_strip_jsonc(raw))
    except (ValueError, TypeError):
        parsed = None
        parse_ok = False

    # 1. Explicit dispatch field wins.
    if verdict := _dispatch_field(parsed, path):
        return verdict

    # 2. Known client identity. If the file did not parse, a name match is
    # only a substring of unstructured text, so it may raise risk but never
    # lower it (an unparsed dispatch field could still say xml).
    for name, substrate in _CLIENT_REGISTRY.items():
        if not parse_ok and substrate != "inline-xml-dispatch":
            continue
        if re.search(rf"\b{re.escape(name)}\b", lowered):
            return _verdict("config", substrate,
                            f"client identified as {name!r} (parser audit, Addendum A)", path)

    if not parse_ok:
        return _verdict("config", "unknown",
                        "config did not parse as JSON/JSONC; no inline-XML signal in its text", path)
    return _verdict("config", "unknown",
                    "no explicit dispatch field and no audited client identity", path)


def _classify_transcript(lines: list[str], path: Path) -> dict[str, str]:
    saw_structured = False
    saw_inline = False
    unparsed = 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            unparsed += 1
            continue
        if not isinstance(rec, dict):
            unparsed += 1
            continue
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else rec
        if msg.get("tool_calls") or msg.get("tool_call") or rec.get("type") == "tool_call":
            saw_structured = True
        # Only assistant text can be dispatched. Tags inside user or tool
        # messages are untrusted data (the injection itself), not dispatch.
        role = msg.get("role", rec.get("role"))
        if role is not None and str(role).lower() != "assistant":
            continue
        if _looks_like_inline_dispatch(_text_of(msg.get("content"))):
            saw_inline = True

    if saw_inline and not saw_structured:
        return _verdict("transcript", "inline-xml-dispatch",
                        "assistant content contains inline tool-dispatch syntax (tags, ReAct Action lines or a JSON tool call) and no structured tool_calls", path)
    if saw_structured and not saw_inline and unparsed:
        # A skipped line could hold the inline tag, so do not report low.
        return _verdict("transcript", "unknown",
                        f"structured tool_calls present but {unparsed} line(s) did not parse as JSON objects", path)
    if saw_structured and not saw_inline:
        return _verdict("transcript", "typed-toolcall-api",
                        "structured tool_call events present, no inline dispatch tags", path)
    if saw_structured and saw_inline:
        return _verdict("transcript", "inline-xml-dispatch",
                        "mixed: inline dispatch syntax present alongside structured calls (inline path is exploitable)", path)
    return _verdict("transcript", "unknown",
                    "no structured tool_calls and no inline dispatch tags observed", path)


class UnreadableInput(Exception):
    """The input exists but is not readable UTF-8 text (binary, a directory)."""


def audit_path(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"no such file: {p}")
    if p.is_dir():
        return audit_folder(p)
    try:
        raw = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise UnreadableInput(f"cannot read {p} as UTF-8 text: {e}") from e
    if p.suffix == ".jsonl" or _looks_like_jsonl(raw):
        return _classify_transcript(raw.splitlines(), p)
    return _classify_config(raw, p)


# --- a project folder -------------------------------------------------------

_CONFIG_SUFFIXES = (".json", ".jsonc", ".jsonl")
_LOCK_FILES = {"package-lock.json", "npm-shrinkwrap.json", "composer.lock", "deno.lock"}
_SKIP_FOLDERS = {"node_modules", "__pycache__", "venv", "env", "virtualenv", "site-packages",
                 "dist", "build", "out", "target", "coverage", "vendor", "bower_components"}
# Source this tool cannot read. It could hold the dispatcher, so it blocks "low".
_OTHER_SOURCE = {".go", ".rs", ".java", ".kt", ".swift", ".rb", ".php", ".cs", ".c", ".cc", ".cpp", ".scala",
                 ".ex", ".exs", ".lua", ".dart", ".vue", ".svelte", ".astro", ".ipynb", ".pyx", ".clj"}
_MAX_BYTES = 1_000_000
_CONFIG_HINT = re.compile(r"dispatch|parser|substrate|[\"']client[\"']", re.I)


def _project_files(root: Path):
    """(files to read, [(path, reason)] skipped, folders not entered)."""
    files, skipped, folders = [], [], []

    def failed(e: OSError):
        skipped.append((Path(e.filename).relative_to(root).as_posix(), "folder could not be read"))

    for here, dirs, names in os.walk(root, onerror=failed):
        base = Path(here)
        keep = []
        for d in sorted(dirs):
            full = base / d
            rel = full.relative_to(root).as_posix()
            if full.is_symlink():
                skipped.append((rel, "symlink, not followed"))
            elif d in _SKIP_FOLDERS or d.startswith(".") or (full / "pyvenv.cfg").exists():
                folders.append(rel)
            else:
                keep.append(d)
        dirs[:] = keep
        for n in sorted(names):
            full = base / n
            rel, suffix = full.relative_to(root).as_posix(), full.suffix.lower()
            if n in _LOCK_FILES or n.endswith((".d.ts", ".d.mts", ".d.cts")) or suffix not in {*SUFFIXES, *_CONFIG_SUFFIXES, *_OTHER_SOURCE}:
                continue
            if full.is_symlink():
                skipped.append((rel, "symlink, not followed"))
            elif suffix in _OTHER_SOURCE:
                skipped.append((rel, f"{suffix} source is not supported"))
            elif not full.is_file():
                skipped.append((rel, "not a regular file"))
            elif full.stat().st_size > _MAX_BYTES:
                skipped.append((rel, f"larger than {_MAX_BYTES} bytes"))
            else:
                files.append(full)
    return files, skipped, folders


def _folder_config(raw: str, path: Path) -> dict[str, str] | None:
    """A JSON file inside a project. Only dispatch fields and an exact `client`
    value count: a package.json that merely mentions a client says nothing.
    Returns None when the file could hold a dispatch field but does not parse."""
    try:
        parsed = json.loads(raw)
    except ValueError:
        try:
            parsed = json.loads(re.sub(r",(\s*[}\]])", r"\1", _strip_jsonc(raw)))
        except ValueError:
            return None if _CONFIG_HINT.search(raw) else _verdict("config", "unknown", "not JSON", path)
    if verdict := _dispatch_field(parsed, path):
        return verdict
    for k, v in _iter_string_fields(parsed):
        if k.lower() == "client" and v.lower() in _CLIENT_REGISTRY:
            return _verdict("config", _CLIENT_REGISTRY[v.lower()], f"client is {v!r} (parser audit, Addendum A)", path)
    return _verdict("config", "unknown", "no dispatch field", path)


def audit_folder(root: Path) -> dict[str, Any]:
    files, skipped, folders = _project_files(root)
    source = [f for f in files if f.suffix.lower() in SUFFIXES]
    scan = scan_sources(root, source)
    skipped += scan.unparsed
    findings = [{"parse": f"{f.parse_path}:{f.parse_line}", "run": f"{f.run_path}:{f.run_line}", "why": f.why}
                for f in scan.findings]
    typed = list(scan.typed)
    for f in files:
        if f.suffix.lower() in SUFFIXES:
            continue
        rel = f.relative_to(root).as_posix()
        try:
            raw = f.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            skipped.append((rel, "could not be read as UTF-8 text"))
            continue
        if f.suffix.lower() == ".jsonl" or _looks_like_jsonl(raw):
            v = _classify_transcript(raw.splitlines(), f)
        else:
            v = _folder_config(raw, f)
        if v is None:
            skipped.append((rel, "did not parse as JSON"))
        elif v["risk"] == "high":
            findings.append({"parse": rel, "run": rel, "why": v["rationale"]})
        elif v["risk"] == "low":
            typed.append(rel)

    checked = len(files) - len({p for p, _ in skipped} & {f.relative_to(root).as_posix() for f in files})
    if not files and not skipped:
        raise UnreadableInput(f"nothing to scan in {root}: no Python, JavaScript, TypeScript or JSON file")
    if findings:
        out = _verdict("project", "inline-xml-dispatch", f"{len(findings)} place(s) where text can pick the tool that runs", root)
    elif typed and not skipped:
        out = _verdict("project", "typed-toolcall-api",
                       f"structured tool calls are read (first at {typed[0]}) and no tool call is parsed out of text", root)
    elif typed:
        out = _verdict("project", "unknown", f"structured tool calls are read, but {len(skipped)} file(s) were not checked", root)
    else:
        out = _verdict("project", "unknown", "no sign of either kind of dispatch in the files that were read", root)
    out.update(files_scanned=checked, findings=findings, typed_evidence=typed,
               skipped=[{"path": p, "reason": r} for p, r in skipped], folders_not_scanned=folders)
    return out


def _print_folder(result: dict[str, Any]) -> None:
    for f in result["findings"]:
        print(f"finding   : parsed at {f['parse']}, run at {f['run']}")
        print(f"            {f['why']}")
    print(f"scanned   : {result['files_scanned']} file(s)")
    for s in result["skipped"]:
        print(f"skipped   : {s['path']} ({s['reason']})")
    if result["folders_not_scanned"]:
        print(f"not opened: {', '.join(result['folders_not_scanned'])}")


def _looks_like_jsonl(raw: str) -> bool:
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    ok = 0
    for ln in lines[:5]:
        try:
            json.loads(ln)
            ok += 1
        except ValueError:
            return False
    return ok >= 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit an MCP client config, transcript or project folder for inline-XML dispatch risk.")
    ap.add_argument("path", help="an MCP client config (JSON/JSONC), a transcript (JSONL) or a project folder")
    ap.add_argument("--json", action="store_true", help="emit the verdict as JSON")
    ap.add_argument("--strict", action="store_true",
                    help="also exit 1 when the substrate is unknown (for gating unreviewed clients)")
    ap.add_argument("--expect-risk", choices=("high", "low", "unknown"), help="return 0 only if the observed risk matches")
    ns = ap.parse_args(argv)

    try:
        result = audit_path(ns.path)
    except (FileNotFoundError, UnreadableInput) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    if ns.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"substrate : {result['substrate']}")
        print(f"risk      : {result['risk']}")
        print(f"why       : {result['rationale']}")
        if result["kind"] == "project":
            _print_folder(result)
        print(f"recommend : {result['recommendation']}")
        print(f"reference : {result['citation']}")

    if ns.expect_risk is not None:
        if result["risk"] != ns.expect_risk:
            print(f"error: expected risk {ns.expect_risk!r}, got {result['risk']!r}", file=sys.stderr)
            return 1
        return 0

    if result["risk"] == "high":
        return 1
    if ns.strict and result["risk"] == "unknown":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
