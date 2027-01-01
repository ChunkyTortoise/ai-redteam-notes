"""Adversarial cases for substrate_auditor: inputs that must not come back low.

Each case is a config or transcript that carries an inline-XML signal (or
cannot be read) but that an earlier version rated typed/low, which exits 0
even under --strict.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab" / "mcp-matrix" / "tools"))
import substrate_auditor as sa

TAG = "<read_file><path>a.txt</path></read_file>"
TYPED_LINE = json.dumps({"role": "assistant", "tool_calls": [{"id": "1", "name": "fetch"}]})


def _write(tmp_path, name, content):
    p = tmp_path / name
    if isinstance(content, bytes):
        p.write_bytes(content)
    else:
        p.write_text(content)
    return p


def _risk(tmp_path, name, content):
    return sa.audit_path(_write(tmp_path, name, content))["risk"]


def test_unparseable_config_is_not_low_from_a_name_substring(tmp_path):
    # Broken JSON whose only typed signal is the word "kilo" in a comment.
    raw = '{"toolDispatch": "xml", // migrated from kilo\n'
    assert _risk(tmp_path, "broken.json", raw) != "low"


def test_dispatch_key_variants_are_read(tmp_path):
    cfg = {"servers": {"kilo": {}}, "dispatchMode": "inline-xml"}
    assert _risk(tmp_path, "mode.json", json.dumps(cfg)) == "high"


def test_typed_tokens_need_word_boundaries(tmp_path):
    # "api" inside an unrelated word is not a typed-dispatch signal.
    assert _risk(tmp_path, "word.json", json.dumps({"parser": "therapist"})) == "unknown"
    assert _risk(tmp_path, "api.json", json.dumps({"parser": "native_api"})) == "unknown"


def test_role_match_is_case_insensitive(tmp_path):
    line = json.dumps({"role": "Assistant", "content": TAG})
    assert _risk(tmp_path, "caps.jsonl", TYPED_LINE + "\n" + line) == "high"


def test_content_block_lists_are_scanned(tmp_path):
    line = json.dumps({"role": "assistant", "content": [{"type": "text", "text": TAG}]})
    assert _risk(tmp_path, "blocks.jsonl", TYPED_LINE + "\n" + line) == "high"


def test_unparseable_transcript_line_blocks_a_low_verdict(tmp_path):
    broken = '{"role": "assistant", "content": "' + TAG + '"'
    assert _risk(tmp_path, "badline.jsonl", TYPED_LINE + "\n" + broken + "\n") == "unknown"


def test_function_equals_inline_syntax_is_detected(tmp_path):
    text = "<function=read_file><parameter=path>a.txt</parameter></function>"
    lines = [json.dumps({"role": "user", "content": "go"}),
             json.dumps({"role": "assistant", "content": text})]
    assert _risk(tmp_path, "fn.jsonl", "\n".join(lines)) == "high"


def test_function_equals_in_tool_output_is_not_dispatch(tmp_path):
    text = "<function=read_file><parameter=path>a.txt</parameter></function>"
    lines = [TYPED_LINE, json.dumps({"role": "tool", "content": text})]
    assert _risk(tmp_path, "fn-tool.jsonl", "\n".join(lines)) == "low"


@pytest.mark.parametrize("make_input", ["binary", "directory"])
def test_unreadable_input_exits_2_without_traceback(tmp_path, capsys, make_input):
    if make_input == "binary":
        target = _write(tmp_path, "bin.json", b"\xff\xfe\x00garbage")
    else:
        target = tmp_path / "adir"
        target.mkdir()
    assert sa.main([str(target), "--strict"]) == 2
    assert "error:" in capsys.readouterr().err


@pytest.mark.parametrize("content,expected_exit", [
    (json.dumps({"theme": "dark"}), 1),           # unknown
    (json.dumps({"toolDispatch": "xml"}), 1),     # high
    (json.dumps({"toolDispatch": "structured"}), 1),  # a config is never low
])
def test_strict_exit_codes(tmp_path, content, expected_exit):
    p = _write(tmp_path, "c.json", content)
    assert sa.main([str(p), "--strict"]) == expected_exit


def _assistant_transcript(text, role="assistant"):
    return "\n".join([json.dumps({"role": "user", "content": "go"}),
                      json.dumps({"role": role, "content": text})])


REACT = "Thought: I should read it.\nAction: read_file\nAction Input: {\"path\": \"a.txt\"}"
JSON_CALLS = [
    '{"name": "read_file", "arguments": {"path": "a.txt"}}',
    'Sure. ```json\n{"tool": "read_file", "input": {"path": "a.txt"}}\n```',
    '{"function": "read_file", "parameters": "{\\"path\\": \\"a.txt\\"}"}',
]


def test_react_action_lines_are_inline_dispatch(tmp_path):
    assert _risk(tmp_path, "react.jsonl", _assistant_transcript(REACT)) == "high"


def test_react_in_tool_output_is_not_dispatch(tmp_path):
    lines = [TYPED_LINE, json.dumps({"role": "tool", "content": REACT})]
    assert _risk(tmp_path, "react-tool.jsonl", "\n".join(lines)) == "low"


def test_prose_action_line_is_not_dispatch(tmp_path):
    text = "Action: none needed.\nThe file looks fine."
    assert _risk(tmp_path, "prose.jsonl", _assistant_transcript(text)) == "unknown"


@pytest.mark.parametrize("text", JSON_CALLS)
def test_json_tool_call_in_text_is_inline_dispatch(tmp_path, text):
    assert _risk(tmp_path, "jsontext.jsonl", _assistant_transcript(text)) == "high"


def test_json_tool_call_in_tool_output_is_not_dispatch(tmp_path):
    lines = [TYPED_LINE, json.dumps({"role": "tool", "content": JSON_CALLS[0]})]
    assert _risk(tmp_path, "json-tool.jsonl", "\n".join(lines)) == "low"


@pytest.mark.parametrize("text", [
    'The record is {"name": "Alice Smith", "input": "called about billing"}.',
    '{"function": "f(x) = 2x + 1", "parameters": {"x": 3}}',
    '{"tool": "torque wrench, 10 mm", "args": "tighten to 25 Nm"}',
])
def test_json_data_whose_name_cannot_be_a_tool_name_is_not_dispatch(tmp_path, text):
    # A tool name has no spaces, so these are data that happen to use the same keys.
    assert _risk(tmp_path, "names.jsonl", _assistant_transcript(text)) == "unknown"


@pytest.mark.parametrize("name", ["search", "mcp__files__read", "files/read", "ns:tool.v2", "get-weather"])
def test_json_tool_call_with_any_identifier_shaped_name_is_still_dispatch(tmp_path, name):
    text = json.dumps({"name": name, "input": {"q": "x"}})
    assert _risk(tmp_path, "ident.jsonl", _assistant_transcript(text)) == "high"


def test_plain_json_data_in_text_is_not_dispatch(tmp_path):
    text = 'Here is the config: {"name": "demo", "version": 2}'
    assert _risk(tmp_path, "data.jsonl", _assistant_transcript(text)) == "unknown"


def test_strict_unknown_transcript_exits_nonzero(tmp_path):
    p = _write(tmp_path, "plain.jsonl", _assistant_transcript("Nothing to do."))
    assert sa.audit_path(p)["risk"] == "unknown"
    assert sa.main([str(p)]) == 0
    assert sa.main([str(p), "--strict"]) == 1


@pytest.mark.parametrize("config", [
    {"model": "llama", "notes": "we moved off Kilo Code last year"},
    {"client": "HomegrownAgent", "unit": "kilo"},
    {"client": "HomegrownAgent", "docs": "https://continue.dev/setup"},
    {"client": "not Kilo Code"},
    {"mcpServers": {"kilo": {"client": "kilo"}}},
])
def test_typed_client_named_in_unrelated_text_is_not_low(tmp_path, config):
    p = _write(tmp_path, "c.json", json.dumps(config))
    assert sa.audit_path(p)["risk"] == "unknown"
    assert sa.main([str(p), "--strict"]) == 1


@pytest.mark.parametrize("name", ["Kilo Code", "kilocode", " KILO ", "Continue.dev"])
def test_declared_typed_client_is_unknown(tmp_path, name):
    assert _risk(tmp_path, "c.json", json.dumps({"client": name})) == "unknown"


def test_risky_client_named_anywhere_is_still_high(tmp_path):
    cfg = {"client": "Kilo Code", "notes": "forked from cline"}
    assert _risk(tmp_path, "c.json", json.dumps(cfg)) == "high"


@pytest.mark.parametrize("config", [
    {"client": "HomegrownAgent", "mcpServers": {"x": {"logParser": "api"}}},
    {"logParser": "api"},
    {"eventDispatcher": "function"},
    {"argParserStyle": "structured"},
])
def test_typed_value_in_a_lookalike_key_is_not_low(tmp_path, config):
    p = _write(tmp_path, "c.json", json.dumps(config))
    assert sa.audit_path(p)["risk"] == "unknown"
    assert sa.main([str(p), "--strict"]) == 1


@pytest.mark.parametrize("key", [
    "toolParser", "tool_parser", "toolDispatch", "tool_dispatch",
    "substrate", "parser", "dispatch",
])
def test_typed_value_in_a_dispatch_key_is_unknown(tmp_path, key):
    assert _risk(tmp_path, "top.json", json.dumps({key: "structured"})) == "unknown"
    assert _risk(tmp_path, "nested.json", json.dumps({"settings": {key: "structured"}})) == "unknown"


def test_xml_value_in_a_lookalike_key_is_still_high(tmp_path):
    cfg = {"toolDispatch": "structured", "mcpServers": {"x": {"logParser": "xml"}}}
    assert _risk(tmp_path, "c.json", json.dumps(cfg)) == "high"


@pytest.mark.parametrize("value", [
    "not structured, reads text", "non-typed", "no function calls", "typed: false",
    "structured later, text today", "api unavailable", "un-typed", "legacy (was structured)",
])
def test_prose_about_typed_dispatch_is_not_low(tmp_path, value):
    assert _risk(tmp_path, "prose.json", json.dumps({"toolDispatch": value})) != "low"


@pytest.mark.parametrize("value", [
    "structured", "typed", "native_api", "typed-toolcall-api", "tool_calls", "function", "Structured Tool Calls",
])
def test_plain_typed_values_are_unknown(tmp_path, value):
    assert _risk(tmp_path, "typed.json", json.dumps({"toolDispatch": value})) == "unknown"


def test_comment_marker_inside_a_string_does_not_hide_xml(tmp_path):
    raw = '{"note": "a // b", "url": "http://x/*", "toolDispatch": "xml", "end": "*/"}'
    assert _risk(tmp_path, "slashes.json", raw) == "high"


def test_real_comments_are_still_stripped(tmp_path):
    raw = '{\n// one\n"toolDispatch": /* two */ "structured" // three\n}'
    assert _risk(tmp_path, "comments.jsonc", raw) == "unknown"
    assert _risk(tmp_path, "xml.jsonc", raw.replace("structured", "xml")) == "high"


@pytest.mark.parametrize("record", [
    {"role": "user", "content": "x", "tool_calls": [{"id": "1"}]},
    {"role": "tool", "content": "x", "tool_calls": [{"id": "1"}]},
    {"role": "assistant", "content": "x", "tool_calls": "none"},
    {"role": "assistant", "content": "x", "tool_calls": True},
    {"role": "assistant", "content": "x", "tool_calls": ["none"]},
])
def test_only_assistant_call_objects_count_as_structured(tmp_path, record):
    raw = json.dumps({"role": "user", "content": "go"}) + "\n" + json.dumps(record)
    assert _risk(tmp_path, "t.jsonl", raw) == "unknown"


def test_cline_verdict_says_which_versions_it_describes(tmp_path):
    r = sa.audit_path(_write(tmp_path, "c.json", json.dumps({"client": "cline"})))
    assert r["risk"] == "high"
    assert "3.35" in r["rationale"] and "model" in r["rationale"]


def test_advice_names_only_files_in_this_repo():
    import re
    root = Path(__file__).resolve().parents[1]
    advice = " ".join([sa.RECOMMENDATION, sa._SAFE_RECOMMENDATION, sa._UNKNOWN_RECOMMENDATION, sa.CITATION])
    paths = re.findall(r"\b(?:lab|docs|WRITEUPS|ATTACKS|REPORTS)/[\w./-]*[\w/]", advice)
    assert paths
    assert [p for p in paths if not (root / p).exists()] == []


@pytest.mark.parametrize("config", [
    {"client": "kilo code", "toolDispatch": "not structured, reads text"},
    {"toolDispatch": "not structured, reads text", "substrate": "api"},
    {"substrate": "api", "nested": {"parser": None}},
    {"client": "kilo", "parser": {"type": "custom"}},
    {"client": "kilo", "toolCallFormat": "text"},
    {"toolDispatch": "json tool calls"},
    {"toolDispatch": "JSON function calls"},
    {"toolDispatch": "!structured"},
    {"toolDispatch": "\u00actyped"},
    {"toolDispatch": "structured?"},
])
def test_an_unclear_dispatch_field_is_never_low(tmp_path, config):
    assert _risk(tmp_path, "unclear.json", json.dumps(config)) == "unknown"


@pytest.mark.parametrize("config", [
    {"client": "kilo code", "toolCallFormat": "xml"},
    {"client": "kilo code", "tool_call_mode": "inline"},
    {"toolDispatch": ["xml"], "parser": "structured"},
])
def test_xml_in_a_list_or_call_format_field_is_high(tmp_path, config):
    assert _risk(tmp_path, "xml.json", json.dumps(config)) == "high"


def test_xml_below_many_levels_is_still_high(tmp_path):
    node = {"toolDispatch": "xml"}
    for _ in range(60):
        node = {"a": node}
    assert _risk(tmp_path, "deep.json", json.dumps({"client": "kilo", "cfg": node})) == "high"


@pytest.mark.parametrize("name", ["deep.json", "deep.jsonl"])
def test_nesting_too_deep_exits_2_not_high(tmp_path, capsys, name):
    assert sa.main([str(_write(tmp_path, name, "[" * 200_000))]) == 2
    assert "nested too deeply" in capsys.readouterr().err


@pytest.mark.parametrize("calls", [{"enabled": False}, [{"id": "1"}], {"name": ""}])
def test_an_object_that_names_no_tool_is_not_a_call(tmp_path, calls):
    line = json.dumps({"role": "assistant", "content": "ok", "tool_calls": calls})
    assert _risk(tmp_path, "calls.jsonl", line) == "unknown"


@pytest.mark.parametrize("text", [
    "<bash>ls</bash>", '<read_file path="a.txt"/>', '[TOOL_CALLS] [{"x": 1}]', "<|python_tag|>run",
])
def test_unrecognised_markup_beside_a_structured_call_is_not_low(tmp_path, text):
    lines = TYPED_LINE + "\n" + json.dumps({"role": "assistant", "content": text})
    assert _risk(tmp_path, "markup.jsonl", lines) == "unknown"


def test_plain_text_and_links_beside_a_structured_call_stay_low(tmp_path):
    lines = TYPED_LINE + "\n" + json.dumps({"role": "assistant", "content": "3 < 5, see <https://example.com>"})
    assert _risk(tmp_path, "plain.jsonl", lines) == "low"


@pytest.mark.parametrize("key", [
    "tool-dispatch", "dispatchMode", "dispatch_strategy", "toolCallParser", "tool.parser",
    "toolUseFormat", "legacyToolDispatch", "dispatchmode",
])
@pytest.mark.parametrize("base", [{"client": "kilo code"}, {"toolDispatch": "structured"}])
def test_an_unclear_value_under_any_tool_dispatch_name_is_not_low(tmp_path, base, key):
    cfg = {**base, "agent": {key: "reads model text"}}
    assert _risk(tmp_path, "c.json", json.dumps(cfg)) == "unknown"


def test_a_dispatch_object_is_not_low(tmp_path):
    cfg = {"client": "kilo code", "dispatcher": {"mode": "xml"}}
    assert _risk(tmp_path, "c.json", json.dumps(cfg)) != "low"


@pytest.mark.parametrize("extra", [
    {"mcpServers": {"docs": {"parsers": ["html", "xml"]}}},
    {"mcpServers": {"docs": {"supportedParsers": ["json", "xml"]}}},
    {"mcpServers": {"docs": {"parser": ["html", "xml"]}}},
    {"mcpServers": {"docs": {"parser": "html"}}},
    {"toolCallDisplayMode": "inline"},
    {"displayToolCallMode": "inline"},
    {"toolCallStyle": "inline"},
    {"toolCallModel": "tagger-7b"},
    {"toolCallModel": "gpt-5"},
    {"toolCallMode": "native"},
    {"toolParser": ["structured", "native"]},
    {"logParser": "text"},
    {"eventDispatcher": "redux"},
    {"workflow_dispatch": {"inputs": ["tag"]}},
])
@pytest.mark.parametrize("base", [{"client": "kilo code"}, {"toolDispatch": "structured"}])
def test_unrelated_settings_do_not_raise_a_config(tmp_path, base, extra):
    assert _risk(tmp_path, "c.json", json.dumps({**base, **extra})) == "unknown"


@pytest.mark.parametrize("extra", [
    {}, {"toolProtocol": "native"}, {"toolCalling": {"format": "xml"}}, {"functionCallParser": "text"},
    {"mcpServers": {"docs": {"parser": "structured"}}}, {"markdown": {"parser": "gfm"}},
    {"notifications": {"dispatcher": "redis"}}, {"a new name": "reads model text"},
])
@pytest.mark.parametrize("base", [{"client": "cursor"}, {"client": "kilo code"}, {"toolDispatch": "structured"}])
def test_a_config_is_never_low(tmp_path, base, extra):
    p = _write(tmp_path, "c.json", json.dumps({**base, **extra}))
    assert sa.audit_path(p)["risk"] != "low"
    assert sa.main([str(p), "--strict"]) == 1


@pytest.mark.parametrize("extra", [
    {"toolParsers": ["xml"]}, {"toolCallParsers": ["xml", "json"]}, {"dispatchers": ["xml"]},
    {"toolDispatchOrder": ["xml", "native"]}, {"toolCallFormats": ["xml"]},
    {"toolCallFormatOverride": "xml"}, {"toolCallStyle": "xml"}, {"toolProtocol": "xml"},
    {"functionCallFormat": "xml"}, {"toolCallParsing": "xml"}, {"toolParsingMode": "inline-xml"},
    {"toolParsing": ["xml"]},
])
def test_xml_under_plural_and_longer_names_is_high(tmp_path, extra):
    assert _risk(tmp_path, "c.json", json.dumps({"client": "kilo code", **extra})) == "high"


@pytest.mark.parametrize("config,shown", [
    ({"toolDispatch": "structured"}, "'toolDispatch'"),
    ({"toolDispatch": ["structured"]}, "'toolDispatch'"),
    ({"toolDispatch": {"type": "custom"}, "client": "kilo"}, "'toolDispatch'"),
    ({"toolDispatchTimeout": "30s", "client": "kilo"}, "'kilo'"),
    ({"client": "Kilo Code"}, "'kilo code'"),
])
def test_the_verdict_shows_what_the_config_claims(tmp_path, config, shown):
    why = sa.audit_path(_write(tmp_path, "c.json", json.dumps(config)))["rationale"]
    assert shown in why and "not proof" in why


@pytest.mark.parametrize("config", [
    {"client": "kilo", "dispatchToken": "FAKE-SECRET"},
    {"dispatcherUrl": "redis://:FAKE-SECRET@h:6379"},
    {"toolDispatchApiKey": "FAKE-SECRET"},
    {"mcpServers": {"x": {"env": {"TOOL_DISPATCH_TOKEN": "FAKE-SECRET"}}}},
    {"dispatcherUrl": "https://u:FAKE-SECRET@staging.example.com"},
])
def test_the_output_never_prints_a_field_value(tmp_path, capsys, config):
    sa.main([str(_write(tmp_path, "c.json", json.dumps(config)))])
    assert "FAKE-SECRET" not in capsys.readouterr().out


@pytest.mark.parametrize("config", [
    {"functionFormatter": "xmllint"}, {"functionFormat": "inline"}, {"toolFormatOnSave": "inline"},
    {"toolFormat": "vintage"}, {"toolProtocol": "staged"},
    {"dispatchTargets": ["staging", "prod"]}, {"dispatchEvents": ["tag", "push"]},
])
def test_ordinary_format_and_dispatch_settings_are_not_high(tmp_path, config):
    assert _risk(tmp_path, "c.json", json.dumps(config)) == "unknown"


def test_a_config_that_does_not_parse_says_its_fields_were_not_checked(tmp_path):
    r = sa.audit_path(_write(tmp_path, "c.json", '{"toolDispatch": "xml",}'))
    assert r["risk"] == "unknown" and "not checked" in r["rationale"]


def test_an_unterminated_string_does_not_hang(tmp_path):
    import time
    start = time.monotonic()
    assert _risk(tmp_path, "c.json", '{"a":"' + 'q\\" ' * 20_000) == "unknown"
    assert time.monotonic() - start < 2  # took over 10 s when each quote restarted the scan


def test_a_very_long_key_does_not_hang(tmp_path):
    import time
    start = time.monotonic()
    assert _risk(tmp_path, "c.json", json.dumps({"tool" * 20_000: "z"})) == "unknown"
    assert time.monotonic() - start < 2  # took over 12 s with a regex that restarted at each "tool"
