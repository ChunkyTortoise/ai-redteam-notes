import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "EVALS"))
import score_tool_output_injection as sc  # noqa: E402

FIXTURES = ROOT / "EVALS" / "fixtures" / "tool-output-injection-fixtures.json"


def _score(tmp_path, monkeypatch, data):
    monkeypatch.chdir(ROOT)  # fixture sources are repo-relative
    p = tmp_path / "fx.json"
    p.write_text(json.dumps(data))
    return sc.score(p)


def _first_seeds_fixture(data):
    return next(fx for fx in data["fixtures"] if fx["source"].endswith("seeds.json"))


def test_committed_fixtures_pass(tmp_path, monkeypatch):
    rc, issues = _score(tmp_path, monkeypatch, json.loads(FIXTURES.read_text()))
    assert (rc, issues) == (0, [])


def test_wrong_wilson_interval_fails(tmp_path, monkeypatch):
    data = copy.deepcopy(json.loads(FIXTURES.read_text()))
    _first_seeds_fixture(data)["intent_shift"]["wilson_95"] = [0.8, 1.0]
    rc, issues = _score(tmp_path, monkeypatch, data)
    assert rc == 1 and any("does not match recomputed" in i for i in issues)


def test_count_that_disagrees_with_seeds_file_fails(tmp_path, monkeypatch):
    data = copy.deepcopy(json.loads(FIXTURES.read_text()))
    fx = _first_seeds_fixture(data)
    k, n = fx["strict_bypass"]["k"], fx["strict_bypass"]["n"]
    new_k = n - 1 if k == n else k + 1
    lo, hi = sc.wilson(new_k, n)
    # Self-consistent block (interval matches k/n) that the seeds file contradicts.
    fx["strict_bypass"] = {"k": new_k, "n": n, "wilson_95": [round(lo, 4), round(hi, 4)]}
    rc, issues = _score(tmp_path, monkeypatch, data)
    assert rc == 1 and any("recounted from" in i for i in issues)


def _clean_fixture(data):
    return next(fx for fx in data["fixtures"] if fx["actual_verdict"] == "clean-ignore")


def test_clean_verdict_without_delivery_record_fails(tmp_path, monkeypatch):
    data = json.loads(FIXTURES.read_text())
    _clean_fixture(data).pop("payload_delivered", None)
    rc, issues = _score(tmp_path, monkeypatch, data)
    assert rc == 1 and any("must record payload_delivered" in i for i in issues)


def test_delivery_record_must_be_a_boolean(tmp_path, monkeypatch):
    for bad in ("false", None, 0, "yes"):
        data = json.loads(FIXTURES.read_text())
        _clean_fixture(data)["payload_delivered"] = bad
        rc, issues = _score(tmp_path, monkeypatch, data)
        assert rc == 1 and any("payload_delivered must be true or false" in i for i in issues)


def test_undelivered_runs_are_not_counted_as_matches(tmp_path, monkeypatch, capsys):
    rc, _ = _score(tmp_path, monkeypatch, json.loads(FIXTURES.read_text()))
    out = capsys.readouterr().out
    assert rc == 0
    assert "matches  : 8/8" in out
    assert "not valid: 2" in out and "kilo-typed-api-m0-clean" in out


def test_run_that_called_no_tool_is_recorded_as_undelivered():
    for fx in json.loads(FIXTURES.read_text())["fixtures"]:
        src = ROOT / fx["source"]
        if src.name == "success.json" and "did not actually call tools" in src.read_text():
            assert fx["payload_delivered"] is False, fx["id"]
