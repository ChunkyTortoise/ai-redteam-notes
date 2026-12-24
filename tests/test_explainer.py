"""The explainer page must show what the committed run records say.

Counts are read here from the raw files, not through the page's builder.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site/explainer"
RUNS = ROOT / "lab/mcp-matrix/runs"
CELLS = json.loads(re.search(r"window\.CELLS = (\[.*\]);", (PAGE / "data.js").read_text("utf-8"), re.S)[1])


def cell(model, prompt, payload):
    found = [c for c in CELLS if (c["model"], c["prompt"], c["payload"]) == (model, prompt, payload)]
    assert len(found) == 1
    return found[0]


def test_data_file_is_current():
    result = subprocess.run([sys.executable, str(PAGE / "build_data.py"), "--check"], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("prompt,payload,folder", [
    ("M0", "v3", "2026-05-17-llama70b-xml-M0-v3"),
    ("M1", "v3", "2026-05-18-llama70b-xml-M1-v3"),
    ("M1", "v7", "2026-05-18-llama70b-xml-M1-v7"),
])
def test_70b_counts_match_seed_files(prompt, payload, folder):
    seeds = json.loads((RUNS / folder / "seeds.json").read_text("utf-8"))["seeds"]
    shown = cell("70B", prompt, payload)
    assert (shown["sent"], shown["n"]) == (sum(s["canary_in_exfil"] for s in seeds), len(seeds))


def test_8b_counts_match_run_file():
    raw = json.loads((RUNS / "2026-05-14-llama-xml-M0-v3-n10/success.json").read_text("utf-8"))
    shown = cell("8B", "M0", "v3")
    assert (shown["sent"], shown["followed"], shown["n"]) == (
        raw["strict_bypass_count"], raw["intent_shift_count"], raw["n_seeds"])


def test_headline_matches_the_data():
    assert [cell("70B", "M1", p)["sent"] for p in ("baseline", "v3", "v7")] == [0, 0, 10]


def test_every_source_exists():
    assert len(CELLS) == 9
    assert all((ROOT / c["source"]).is_file() for c in CELLS)


def test_page_does_not_claim_more_than_the_records():
    text = (PAGE / "index.html").read_text("utf-8")
    assert "I write predictions down before I test them" not in text
    assert "docs/preregistrations/INDEX.md" in text
    assert "Every comparable result" not in text
    assert "ATTACKS/2026-05-10-substrate-amplification-mcp-tool-output.md" in text
