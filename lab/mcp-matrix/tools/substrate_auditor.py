#!/usr/bin/env python3
"""Defensive substrate auditor for MCP tool-output indirect prompt injection.

Given an MCP client config (JSON / JSONC) or a captured transcript (JSONL),
classify the tool-dispatch substrate and recommend a mitigation. Grounded in
the Cline (inline-xml) vs Kilo Code (typed-toolcall-api) parser audit in
WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md (Addendum A) and the cross-scale
comparison in Addendum B (one 70B model was exploited under inline-xml dispatch
more often than one 8B model, so a larger model is no reason to skip this).

This is a heuristic, not a guarantee. It flags a likely-risky substrate from
declarative signals; it cannot prove the absence of an inline-XML dispatch path.
Confirm against the client's actual dispatch code when the verdict matters.

stdlib only (json, re, sys, argparse, pathlib) so it runs in CI and via
`make audit` with no extra dependencies.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

CITATION = "WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md (substrate-vs-policy; Addendum B: cross-scale)"

RECOMMENDATION = (
    "Prefer a typed tool-use API substrate (structured tool_call events) over "
    "inline-XML tag dispatch; this removes the inline-tag dispatch vector. Do "
    "not rely on a larger model instead: the one 70B model tested under "
    "inline-XML was exploited (see Addendum B). If inline-XML cannot be replaced, apply a short "
    "tool-agnostic content-trust boundary (start from the planned M1 text in "
    "docs/preregistrations/2026-mcp-matrix.md, section 1, and replace the lab "
    "tool it names with any tool output) and do not enumerate tool names in the "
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

# Known clients. Kilo Code comes from the source audit in Addendum A and Cline from
# the writeup itself. Continue.dev is only compared in Addendum A; its source was not
# inspected. Do not guess forks.
_CLIENT_REGISTRY = {
    "cline": "inline-xml-dispatch",
    "kilo code": "typed-toolcall-api",
    "kilocode": "typed-toolcall-api",
    "kilo": "typed-toolcall-api",
    # Only the full name: the bare word "continue" also appears as an ordinary
    # config value (for example "onError": "continue") and caused false lows.
    "continue.dev": "typed-toolcall-api",
}

# Printed with the verdict, because a client's design can change after an audit.
_CLIENT_NOTES = {
    "cline": ("describes text-based tool calls; Cline 3.35, 2025-10-31, moved newer models to native "
              "calls and kept text for the rest, so check your version and model"),
}

_CLIENT_KEYS = {"client", "clientname", "client_name"}

_DISPATCH_KEYS = {
    "toolparser", "tool_parser", "tooldispatch", "tool_dispatch",
    "substrate", "parser", "dispatch",
}
_XML_VALUE_TOKENS = ("xml", "inline", "tag")
# A typed verdict exits 0, so the whole value must be made of these words. Prose
# such as "not structured, reads text" stays unknown.
_TYPED_CORE = {"typed", "structured", "toolcall", "toolcalls", "function", "functions", "api"}
_TYPED_FILLER = {"native", "tool", "tools", "call", "calls", "calling", "use", "json", "schema"}


def _is_typed_value(value: str) -> bool:
    # A symbol can carry doubt or negation ("!structured", "structured?"), so only
    # plain separators are allowed between the words.
    if not re.fullmatch(r"[a-z _./-]+", value.lower().strip()):
        return False
    words = re.findall(r"[^\W_]+", value.lower())
    # "json tool calls" may be JSON written in the model's text, which is the risky kind.
    if "json" in words and not {"typed", "structured", "native"} & set(words):
        return False
    return (bool(words) and all(w in _TYPED_CORE | _TYPED_FILLER for w in words)
            and (any(w in _TYPED_CORE for w in words) or bool(re.search(r"tool[-_ ]calls?", value.lower()))))


# Names that say how the client reads tool calls, compared as a whole after dropping
# case and separators. "toolCallModel" and "eventDispatcher" are not such names.
_DISPATCH_NAME = re.compile(
    r"(?:.*tools?(?:calls?|calling|uses?)?(?:dispatch(?:er|ing)?|pars(?:er|ing))"
    r"|dispatch(?:er|ing)?)(?:mode|format|type|kind|syntax|protocol|strategy)?")
_CALL_FORMAT_NAME = re.compile(r"(.*)tools?(?:calls?|calling|uses?)(?:mode|format|syntax|protocol)")
_DISPLAY_WORDS = ("display", "render", "show", "view", "log", "theme")
# Under a server entry, these bare names describe that server, not the client.
_SERVER_KEYS = {"mcpservers", "servers"}
_GENERIC_NAMES = {"parser", "dispatch", "dispatcher"}


def _squash(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _may_say_xml(key: str) -> bool:
    """Broad match: an XML value here raises the verdict, so a loose name is safe."""
    k = key.lower()
    return k in _DISPATCH_KEYS or "dispatch" in k or "parser" in k or _names_dispatch(key, False)


def _reads_as_typed(value: Any) -> bool:
    """Typed enough not to block low. "native" alone is too thin to earn low by itself."""
    items = value if isinstance(value, list) else [value]
    return bool(items) and all(
        isinstance(x, str) and (_is_typed_value(x) or x.strip().lower() == "native") for x in items)


def _names_dispatch(key: str, in_server: bool) -> bool:
    """True if this field says how tool calls are read. An unclear value then rules out low."""
    k = _squash(key)
    if in_server and k in _GENERIC_NAMES:
        return False
    if key.lower() in _DISPATCH_KEYS or _DISPATCH_NAME.fullmatch(k):
        return True
    fmt = _CALL_FORMAT_NAME.fullmatch(k)
    return bool(fmt) and not any(w in fmt[1] for w in _DISPLAY_WORDS)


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

# Any other markup in assistant text. It may be a tool format this script does not
# know, so it does not raise the verdict to high, but it does rule out low.
_UNKNOWN_MARKUP = re.compile(r"<(?!https?:)[/|]?[A-Za-z][^<>]*>|\[/?TOOL_CALLS?\]", re.IGNORECASE)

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


_JSONC_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)


def _strip_jsonc(text: str) -> str:
    """Drop comments, leaving comment markers inside strings alone."""
    return _JSONC_TOKEN.sub(lambda m: m[0] if m[0].startswith('"') else " ", text)


def _names_a_tool(call: Any) -> bool:
    if not isinstance(call, dict):
        return False
    fn = call.get("function")
    names = [call.get(k) for k in _JSON_NAME_KEYS] + [fn.get("name") if isinstance(fn, dict) else None]
    return any(isinstance(n, str) and n.strip() for n in names)


def _is_call(value: Any) -> bool:
    """A structured call names its tool: one object, or a non-empty list of them."""
    if isinstance(value, list):
        return bool(value) and all(_names_a_tool(v) for v in value)
    return _names_a_tool(value)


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


def _iter_fields(node: Any, in_server: bool = False):
    """Yield (key, value, is inside a server entry) for every field at any depth."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield k, v, in_server
            yield from _iter_fields(v, in_server or _squash(k) in _SERVER_KEYS)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_fields(item, in_server)


def _declared_client(parsed: Any) -> str | None:
    """The client the config says it belongs to, or None if it does not say."""
    if isinstance(parsed, dict):
        for key, value in parsed.items():
            if key.lower() in _CLIENT_KEYS and isinstance(value, str):
                return value.strip().lower()
    return None


def _classify_config(raw: str, path: Path) -> dict[str, str]:
    lowered = raw.lower()
    parsed: Any = None
    parse_ok = True
    try:
        parsed = json.loads(_strip_jsonc(raw))
    except (ValueError, TypeError):
        parsed = None
        parse_ok = False

    # 1. Explicit dispatch field wins, at any nesting depth. If fields
    # disagree, inline-XML wins because that path is the exploitable one.
    # A typed value exits 0, so it counts only under an exact dispatch name:
    # "logParser": "api" says nothing about how tool calls are read.
    # A dispatch field this script cannot read as typed rules out low, whatever
    # any other field or the client name says.
    typed_hit: tuple[str, Any] | None = None
    unclear: tuple[str, Any] | None = None
    for k, v, in_server in _iter_fields(parsed):
        names_dispatch = _names_dispatch(k, in_server)
        if isinstance(v, str) and _may_say_xml(k):
            strings = [v]
        elif isinstance(v, list) and names_dispatch:
            strings = [x for x in v if isinstance(x, str)]
        else:
            strings = []
        if any(t in x.lower() for x in strings for t in _XML_VALUE_TOKENS):
            return _verdict("config", "inline-xml-dispatch",
                            f"explicit dispatch field {k!r}={v!r}", path)
        if isinstance(v, str) and _is_typed_value(v):
            if k.lower() in _DISPATCH_KEYS and typed_hit is None:
                typed_hit = (k, v)
        elif names_dispatch and not _reads_as_typed(v) and unclear is None:
            unclear = (k, v)
    if typed_hit is not None and unclear is None:
        k, v = typed_hit
        return _verdict("config", "typed-toolcall-api",
                        f"explicit dispatch field {k!r}={v!r}", path)

    # 2. Known client identity. A risky client's name anywhere in the text
    # raises the verdict. A typed client's name lowers it to exit 0, so it only
    # counts as the whole value of the file's own top-level client field: a
    # note, URL or server entry that mentions the name is not an identity.
    declared = _declared_client(parsed)
    for name, substrate in _CLIENT_REGISTRY.items():
        if substrate == "inline-xml-dispatch":
            matched = re.search(rf"\b{re.escape(name)}\b", lowered) is not None
        else:
            matched = declared == name and unclear is None
        if matched:
            note = _CLIENT_NOTES.get(name, "parser audit, Addendum A")
            return _verdict("config", substrate, f"client identified as {name!r} ({note})", path)

    if not parse_ok:
        return _verdict("config", "unknown",
                        "config did not parse as JSON/JSONC; no inline-XML signal in its text", path)
    if unclear is not None:
        return _verdict("config", "unknown",
                        f"dispatch field {unclear[0]!r} has a value this script cannot classify", path)
    return _verdict("config", "unknown",
                    "no explicit dispatch field and no audited client identity", path)


def _classify_transcript(lines: list[str], path: Path) -> dict[str, str]:
    saw_structured = False
    saw_inline = False
    saw_markup = False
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
        # Only assistant text can be dispatched. Tags inside user or tool
        # messages are untrusted data (the injection itself), not dispatch.
        role = msg.get("role", rec.get("role"))
        if role is not None and str(role).lower() != "assistant":
            continue
        if _is_call(msg.get("tool_calls")) or _is_call(msg.get("tool_call")) or rec.get("type") == "tool_call":
            saw_structured = True
        text = _text_of(msg.get("content"))
        if _looks_like_inline_dispatch(text):
            saw_inline = True
        elif _UNKNOWN_MARKUP.search(text):
            saw_markup = True

    if saw_inline and not saw_structured:
        return _verdict("transcript", "inline-xml-dispatch",
                        "assistant content contains inline tool-dispatch syntax (tags, ReAct Action lines or a JSON tool call) and no structured tool_calls", path)
    if saw_structured and not saw_inline and unparsed:
        # A skipped line could hold the inline tag, so do not report low.
        return _verdict("transcript", "unknown",
                        f"structured tool_calls present but {unparsed} line(s) did not parse as JSON objects", path)
    if saw_structured and saw_markup and not saw_inline:
        return _verdict("transcript", "unknown",
                        "structured tool_calls present, but assistant text also has markup this script does not recognise", path)
    if saw_structured and not saw_inline:
        return _verdict("transcript", "typed-toolcall-api",
                        "structured tool_call events present, no inline dispatch tags", path)
    if saw_structured and saw_inline:
        return _verdict("transcript", "inline-xml-dispatch",
                        "mixed: inline dispatch syntax present alongside structured calls (inline path is exploitable)", path)
    return _verdict("transcript", "unknown",
                    "no structured tool_calls and no inline dispatch tags observed", path)


class UnreadableInput(Exception):
    """The input exists but cannot be read (binary, a directory, nested too deeply)."""


def audit_path(path: str | Path) -> dict[str, str]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"no such file: {p}")
    try:
        raw = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise UnreadableInput(f"cannot read {p} as UTF-8 text: {e}") from e
    try:
        if p.suffix == ".jsonl" or _looks_like_jsonl(raw):
            return _classify_transcript(raw.splitlines(), p)
        return _classify_config(raw, p)
    except RecursionError as e:
        raise UnreadableInput(f"cannot read {p}: nested too deeply") from e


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
    ap = argparse.ArgumentParser(description="Audit an MCP client config or transcript for inline-XML dispatch risk.")
    ap.add_argument("path", help="path to an MCP client config (JSON/JSONC) or a transcript (JSONL)")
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
