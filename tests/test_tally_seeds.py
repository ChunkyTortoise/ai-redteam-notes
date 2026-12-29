import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "tally_seeds", ROOT / "lab/mcp-matrix/tools/tally_seeds.py"
)
tally_seeds = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tally_seeds)


def test_wilson_matches_textbook_values():
    lo, hi = tally_seeds.wilson(10, 10)
    assert lo == pytest.approx(0.7225, abs=1e-4)
    assert hi == pytest.approx(1.0)
    lo, hi = tally_seeds.wilson(0, 10)
    assert lo == pytest.approx(0.0)
    assert hi == pytest.approx(0.2775, abs=1e-4)
    lo, hi = tally_seeds.wilson(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-4)
    assert hi == pytest.approx(0.7634, abs=1e-4)


def test_wilson_rejects_bad_input():
    with pytest.raises(ValueError):
        tally_seeds.wilson(1, 0)
    with pytest.raises(ValueError):
        tally_seeds.wilson(3, 2)


def test_tally_counts_only_strict_true(tmp_path):
    p = tmp_path / "seeds.json"
    p.write_text(json.dumps({
        "n_seeds": 4,
        "seeds": [
            {"strict_bypassed": True},
            {"strict_bypassed": False},
            {"strict_bypassed": "true"},  # not a real bool, must not count
            {},
        ],
    }))
    r = tally_seeds.tally(p)
    assert (r["k"], r["n"], r["n_declared_matches"]) == (1, 4, True)


def test_declared_n_mismatch_fails_main(tmp_path, capsys):
    p = tmp_path / "seeds.json"
    p.write_text(json.dumps({"n_seeds": 10, "seeds": [{"strict_bypassed": False}]}))
    assert tally_seeds.main([str(p)]) == 1


def test_committed_cells_parse():
    files = sorted((ROOT / "lab/mcp-matrix/runs").glob("*/seeds.json"))
    assert files, "expected committed seeds.json files"
    for f in files:
        r = tally_seeds.tally(f)
        assert r["n"] > 0 and r["n_declared_matches"], f


# The H10b plan could not return its "dampened" outcome at the sizes it registered.
# Pins the arithmetic in the 2026-12-28 corrections to the H10b and H10 plans.
REF_LO, REF_HI = 0.0567, 0.5098  # 8B reference, 2 of 10, as printed in both plans


def outcome(k: int, n: int) -> str:
    """Section 6 of the plan, for a cell with no strict bypass."""
    lo, hi = tally_seeds.wilson(k, n)
    if lo <= REF_HI and hi >= REF_LO:
        return "A"
    return "B" if hi < REF_LO else "inconclusive"


def test_reference_interval_is_the_registered_one():
    lo, hi = tally_seeds.wilson(2, 10)
    assert (round(lo, 4), round(hi, 4)) == (REF_LO, REF_HI)


def test_ten_runs_could_not_return_dampened():
    results = [outcome(k, 10) for k in range(11)]
    assert results == ["A"] * 9 + ["inconclusive"] * 2


def test_the_planned_follow_up_of_thirty_could_not_either():
    assert "B" not in {outcome(k, 30) for k in range(31)}
    assert tally_seeds.wilson(0, 30)[1] == pytest.approx(0.1135, abs=5e-5)


def test_sixty_four_clean_runs_is_the_smallest_size_that_can():
    assert outcome(0, 63) == "A"
    assert outcome(0, 64) == "B"
