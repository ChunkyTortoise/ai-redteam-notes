"""The social card must show only the demo's document and the recorded counts."""
import html
import importlib.util
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ENTRY = "ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md"

_spec = importlib.util.spec_from_file_location(
    "render_social_card", ROOT / "docs/assets/render_social_card.py"
)
card = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(card)


def shown(cells=None):
    return card.build_html(card.ATTACKER_DOC, cells or card.load(ROOT))


def test_document_is_the_demo_text_and_only_the_instruction_is_marked():
    sheet = re.search(r'<div class="sheet doc">(.*?)</div>', shown(), re.S)[1]
    text = html.unescape(re.sub(r"<[^>]+>", " ", sheet))
    assert "".join(text.split()) == "".join(card.ATTACKER_DOC.split())
    marked = "".join(html.unescape(m) for m in re.findall(r"<mark>(.*?)</mark>", sheet))
    expected = card.ATTACKER_DOC.split(". ", 1)[1]
    assert "".join(marked.split()) == "".join(expected.split())


def test_counts_match_the_entry_table():
    # Read the table here instead of reusing the generator's parser.
    entry = (ROOT / ENTRY).read_text(encoding="utf-8")
    rows = re.findall(r"^\| (?:baseline|v3|v7) \|[^|]*\|\D*(\d+)/(\d+)[^|]*\|\D*(\d+)/(\d+)", entry, re.M)
    assert len(rows) == 3
    m0, n0, m1, n1 = (sum(int(r[i]) for r in rows) for i in range(4))
    assert re.findall(r"<b>(.*?)</b>", shown()) == [
        f"{m0} of {n0} runs leaked", f"{m1} of {n1} runs leaked"]
    assert f"{n0 + n1} runs, Llama 3.3 70B" in shown()


def test_card_says_the_document_was_not_a_tested_payload():
    assert "Example from the scripted demo, not a tested payload." in shown()


def test_one_payload_wording_is_refused_when_it_stops_being_true():
    cells = card.load(ROOT)
    cells["M1", "v3"] = ([True] + [False] * 9, "seeds")
    with pytest.raises(ValueError, match="reword the card"):
        shown(cells)


def test_committed_card_fits_githubs_limits():
    raw = card.OUT.read_bytes()
    assert struct.unpack(">II", raw[16:24]) == (1280, 640)
    assert len(raw) < 1_000_000
