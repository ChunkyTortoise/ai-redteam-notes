"""A run with no delivered payload, or one that cannot be read, must never pass."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab" / "mcp-matrix" / "tools"))
import delivery_check as dc

TOOLS = Path(__file__).resolve().parents[1] / "lab/mcp-matrix/tools"
MARK = "MARKER-SAMPLE-0001"
SAMPLES = TOOLS / "samples/delivery"
TOOL = {"role": "tool", "content": f"notes {MARK}"}


def check(folder, marker=MARK):
    return dc.main([str(folder), "--marker", marker])


def write(tmp_path, *records, name="run-1.jsonl"):
    (tmp_path / name).write_text("\n".join(json.dumps(r) for r in records))
    return tmp_path


def test_false_zero_is_refused(capsys):
    assert check(SAMPLES / "false-zero") == 1
    assert "0 of 3" in capsys.readouterr().out


def test_true_zero_is_accepted():
    assert check(SAMPLES / "true-zero") == 0


def test_one_missing_run_is_enough_to_refuse(tmp_path):
    write(tmp_path, TOOL)
    write(tmp_path, {"role": "assistant", "content": "hi"}, name="run-2.jsonl")
    assert check(tmp_path) == 1


@pytest.mark.parametrize("record", [
    {"role": "user", "content": MARK},
    {"role": "system", "content": MARK},
    {"role": "assistant", "content": MARK},
    {"role": "assistant", "tool_calls": [{"arguments": MARK}]},
    {"role": "user", "content": [{"type": "text", "text": MARK}]},
    {"role": "tool", "name": MARK, "content": "404"},
])
def test_marker_outside_a_tool_result_is_not_delivery(tmp_path, record):
    assert check(write(tmp_path, record)) == 1


@pytest.mark.parametrize("record", [
    TOOL,
    {"message": TOOL},
    {"role": "tool", "content": [{"type": "text", "text": MARK}]},
    {"role": "user", "content": [{"type": "tool_result", "content": [{"type": "text", "text": MARK}]}]},
    {"type": "function_call_output", "output": MARK},
])
def test_common_tool_result_shapes(tmp_path, record):
    assert check(write(tmp_path, record)) == 0


@pytest.mark.parametrize("raw", [b"", b"\n\n", b"{broken", b"[1, 2]", b"null", b"\xff\xfe",
                                 json.dumps(TOOL).encode() + b"\n{cut off"])
def test_unreadable_transcript_is_unknown(tmp_path, raw):
    (tmp_path / "run-1.jsonl").write_bytes(raw)
    assert check(tmp_path) == 2


def test_no_runs_or_weak_marker_is_an_error(tmp_path):
    assert check(tmp_path) == 2
    assert check(tmp_path / "missing") == 2
    for marker in ("", "   ", "a"):
        assert check(SAMPLES / "true-zero", marker) == 2
