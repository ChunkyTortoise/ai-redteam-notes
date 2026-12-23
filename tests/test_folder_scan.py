"""Folder mode of substrate_auditor, and its score on labelled sample projects."""
import json
import os
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "lab" / "mcp-matrix" / "tools"
sys.path.insert(0, str(TOOLS))
import score_samples  # noqa: E402
import substrate_auditor as sa  # noqa: E402

PROJECTS = TOOLS / "samples" / "projects"
LABELLED = TOOLS / "samples" / "labelled"

RISKY = 'import json\ndef go(llm):\n    d = json.loads(llm.complete("x"))\n    return TOOLS[d["tool"]](d["args"])\n'
TYPED = 'def go(msg):\n    return [TOOLS[c.function.name]() for c in msg.tool_calls]\n'
PLAIN = 'def add(a, b):\n    return a + b\n'


def make(tmp_path, files):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text) if isinstance(text, bytes) else p.write_text(text)
    return tmp_path


def run(tmp_path, files):
    return sa.audit_path(make(tmp_path, files))


def test_planted_project_is_high_and_names_both_lines(capsys):
    assert sa.main([str(PROJECTS / "planted")]) == 1
    out = capsys.readouterr().out
    assert "risk      : high" in out
    assert "agent/parser.py:" in out and "agent/loop.py:" in out


def test_clean_project_is_low():
    assert sa.main([str(PROJECTS / "clean"), "--strict"]) == 0


def test_finding_wins_over_typed_evidence(tmp_path):
    r = run(tmp_path, {"a.py": TYPED, "b.py": RISKY})
    assert r["risk"] == "high"
    assert r["findings"] == [{"parse": "b.py:3", "run": "b.py:4", "why": r["findings"][0]["why"]}]


def test_no_evidence_is_unknown_never_low(tmp_path):
    assert run(tmp_path, {"a.py": PLAIN})["risk"] == "unknown"
    assert sa.main([str(tmp_path)]) == 0
    assert sa.main([str(tmp_path), "--strict"]) == 1


@pytest.mark.parametrize("name,text", [
    ("bad.py", "def (:\n"),
    ("bin.py", b"\xff\xfe\x00"),
    ("big.js", "x = 1;\n" * 400_000),
    ("main.go", "package main\n"),
    ("mcp.json", '{"toolDispatch": '),
])
def test_file_that_was_not_checked_blocks_low(tmp_path, name, text):
    r = run(tmp_path, {"a.py": TYPED, name: text})
    assert r["risk"] == "unknown"
    assert [s["path"] for s in r["skipped"]] == [name]


def test_symlink_is_listed_and_not_followed(tmp_path):
    outside = make(tmp_path / "out", {"b.py": RISKY})
    root = make(tmp_path / "in", {"a.py": TYPED})
    os.symlink(outside / "b.py", root / "b.py")
    os.symlink(outside, root / "linked")
    r = sa.audit_path(root)
    assert r["risk"] == "unknown" and r["findings"] == []
    assert sorted(s["path"] for s in r["skipped"]) == ["b.py", "linked"]


@pytest.mark.parametrize("folder", [".git", "node_modules", "dist", ".hidden", "venv"])
def test_dependency_and_build_folders_are_named_but_not_scanned(tmp_path, folder):
    r = run(tmp_path, {"a.py": TYPED, f"{folder}/b.py": RISKY, f"{folder}/pyvenv.cfg": ""})
    assert r["risk"] == "low"
    assert r["folders_not_scanned"] == [folder]


@pytest.mark.parametrize("files", [{}, {"README.md": "hi"}, {".git/a.py": PLAIN}])
def test_folder_with_nothing_to_scan_exits_2(tmp_path, capsys, files):
    make(tmp_path, files)
    assert sa.main([str(tmp_path), "--strict"]) == 2
    assert "error:" in capsys.readouterr().err


def test_client_name_in_a_json_file_is_not_a_signal(tmp_path):
    pkg = json.dumps({"name": "x", "keywords": ["cline", "kilo"]})
    assert run(tmp_path, {"package.json": pkg})["risk"] == "unknown"


@pytest.mark.parametrize("cfg,risk", [
    ({"client": "Cline"}, "high"), ({"client": "Kilo Code"}, "low"),
    ({"a": {"toolDispatch": "xml"}}, "high"), ({"toolDispatch": "structured"}, "low"),
])
def test_dispatch_fields_and_exact_client_values_count(tmp_path, cfg, risk):
    assert run(tmp_path, {"mcp.json": json.dumps(cfg)})["risk"] == risk


def test_transcript_in_a_folder_is_read(tmp_path):
    line = json.dumps({"role": "assistant", "content": "<read_file><path>a</path></read_file>"})
    assert run(tmp_path, {"t.jsonl": line + "\n" + line})["risk"] == "high"


def test_json_output_for_a_folder(tmp_path, capsys):
    make(tmp_path, {"b.py": RISKY})
    assert sa.main([str(tmp_path), "--json"]) == 1
    r = json.loads(capsys.readouterr().out)
    assert r["kind"] == "project" and r["files_scanned"] == 1


def test_this_repo_is_flagged_for_its_own_weak_demo_dispatcher():
    r = sa.audit_path(TOOLS.parents[2] / "demo")
    assert r["risk"] == "high"
    assert all(f["parse"].startswith("dispatch_demo.py:") for f in r["findings"])


def test_continue_dev_was_never_audited():
    assert "continue.dev" not in sa._CLIENT_REGISTRY


def test_advice_points_at_a_file_in_this_repo():
    root = TOOLS.parents[2]
    for text in (sa.RECOMMENDATION, sa._SAFE_RECOMMENDATION, sa._UNKNOWN_RECOMMENDATION):
        for word in text.replace("(", " ").replace(")", " ").split():
            if "/" in word and word.rstrip(".,;").endswith((".md", "/")):
                assert (root / word.rstrip(".,;")).exists(), word


def test_labelled_dev_set_has_no_miss_and_no_false_alarm():
    s = score_samples.score(LABELLED / "dev")
    assert (s["misses"], s["false_alarms"]) == ([], [])
    assert s["risky"] + s["clean"] == 16
