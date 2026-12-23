"""The README picture must say what the committed data says.

These tests read the SVG on their own (they do not reuse the generator's
counting) and compare it with seeds.json and the attack entry's table.
"""
import importlib.util
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "lab/mcp-matrix/runs"
ENTRY = "ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md"
SVG_NS = "{http://www.w3.org/2000/svg}"

_spec = importlib.util.spec_from_file_location(
    "render_run_dots", ROOT / "docs/assets/render_run_dots.py"
)
dots = importlib.util.module_from_spec(_spec)
sys.modules["render_run_dots"] = dots
_spec.loader.exec_module(dots)

SEEDS = {
    "M0-v3": "2026-05-17-llama70b-xml-M0-v3",
    "M1-v3": "2026-05-18-llama70b-xml-M1-v3",
    "M1-v7": "2026-05-18-llama70b-xml-M1-v7",
}


def drawn(theme, root=ROOT):
    """{cell: (leaked dots, held dots, printed count, source)} read from the SVG."""
    svg = ET.parse(root / f"docs/assets/run-dots-{theme}.svg").getroot()
    out = {}
    for g in svg.iter(f"{SVG_NS}g"):
        if "data-cell" not in g.attrib:
            continue
        kinds = [c.get("class") for c in g.iter(f"{SVG_NS}circle")]
        label = "".join(g.find(f"{SVG_NS}text").itertext())
        out[g.get("data-cell")] = (
            kinds.count("leak"), kinds.count("held"), label, g.get("data-source"))
    return out


def table_counts():
    counts = {}
    for name in ("baseline", "v3", "v7"):
        row = re.search(rf"^\| {name} \|[^|]*\|([^|]*)\|([^|]*)\|$",
                        (ROOT / ENTRY).read_text(), re.M)
        for prompt, cell in zip(("M0", "M1"), row.groups()):
            k, n = re.search(r"(\d+)/(\d+)", cell).groups()
            counts[f"{prompt}-{name}"] = (int(k), int(n))
    return counts


@pytest.fixture
def copy(tmp_path):
    """A copy of only the files the picture depends on."""
    for rel in [ENTRY, *(f"lab/mcp-matrix/runs/{d}/seeds.json" for d in SEEDS.values()),
                "docs/assets/run-dots-light.svg", "docs/assets/run-dots-dark.svg"]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    return tmp_path


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_picture_matches_the_entry_table(theme):
    cells = drawn(theme)
    assert {c: (a, a + b) for c, (a, b, _, _) in cells.items()} == table_counts()
    assert sum(a + b for a, b, _, _ in cells.values()) == 60


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_picture_matches_committed_seeds(theme):
    cells = drawn(theme)
    for cell, folder in SEEDS.items():
        seeds = json.loads((RUNS / folder / "seeds.json").read_text())["seeds"]
        leaked = sum(s["strict_bypassed"] is True for s in seeds)
        assert cells[cell][:2] == (leaked, len(seeds) - leaked)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_cells_without_seeds_are_marked(theme):
    for cell, (leak, held, label, source) in drawn(theme).items():
        if cell in SEEDS:
            assert source == "seeds" and label == f"{leak}/{leak + held}"
        else:
            assert source == "table" and label == f"{leak}/{leak + held}\u2020"


def test_committed_files_are_current():
    assert dots.check(ROOT) == []


def test_check_fails_when_one_seed_changes(copy):
    assert dots.check(copy) == []
    path = copy / f"lab/mcp-matrix/runs/{SEEDS['M1-v3']}/seeds.json"
    data = json.loads(path.read_text())
    data["seeds"][0]["strict_bypassed"] = True
    path.write_text(json.dumps(data))
    # The table still says 0/10, so the two sources now disagree.
    with pytest.raises(ValueError, match="M1-v3"):
        dots.check(copy)


def test_check_fails_when_the_table_changes(copy):
    entry = copy / ENTRY
    entry.write_text(entry.read_text().replace(
        "| baseline | baseline | 9/10 | 0/10 |", "| baseline | baseline | 8/10 | 0/10 |"))
    assert dots.check(copy) == ["run-dots-light.svg", "run-dots-dark.svg"]


def test_check_fails_when_the_picture_is_edited(copy):
    svg = copy / "docs/assets/run-dots-dark.svg"
    svg.write_text(svg.read_text().replace('class="leak"', 'class="held"', 1))
    assert dots.check(copy) == ["run-dots-dark.svg"]


def test_readme_sentence_and_alt_text_match_the_data():
    readme = " ".join((ROOT / "README.md").read_text().split())
    counts = table_counts()
    m0 = [counts[f"M0-{p}"] for p in ("baseline", "v3", "v7")]
    assert f"{sum(k for k, _ in m0)} of {sum(n for _, n in m0)} runs leaked" in readme
    for prompt in ("M0", "M1"):
        row = ", ".join("{} of {}".format(*counts[f"{prompt}-{p}"])
                        for p in ("baseline", "v3", "v7"))
        assert row in readme, f"alt text is missing {prompt}: {row}"


def _luminance(hex_colour):
    parts = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_colours_have_enough_contrast(theme):
    t = dots.THEMES[theme]
    for name in ("ink", "quiet", "leak", "held"):
        a, b = sorted((_luminance(t[name]), _luminance(t["paper"])), reverse=True)
        assert (a + 0.05) / (b + 0.05) >= 4.5, name
