"""The landing page must match the run records and link only to files that exist."""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
HTML = (SITE / "index.html").read_text("utf-8")
BLOB = "https://github.com/ChunkyTortoise/ai-redteam-notes/blob/main/"
CELLS = json.loads(re.search(r"window\.CELLS = (\[.*\]);", (SITE / "explainer/data.js").read_text("utf-8"), re.S)[1])


@pytest.mark.parametrize("payload", ["baseline", "v3", "v7"])
def test_table_matches_the_records(payload):
    row = re.search(rf'<tr data-payload="{payload}">(.*?)</tr>', HTML, re.S)[1]
    shown = [(int(k), int(n)) for k, n in re.findall(r">(\d+) of (\d+)</td>", row)]
    recorded = [next((c["sent"], c["n"]) for c in CELLS
                     if (c["model"], c["prompt"], c["payload"]) == ("70B", prompt, payload))
                for prompt in ("M0", "M1")]
    assert shown == recorded


def test_every_link_target_exists():
    links = re.findall(r'href="([^"]+)"', HTML)
    assert links
    for link in links:
        path = link.split("#")[0]
        if link.startswith(BLOB):
            assert (ROOT / path[len(BLOB):]).is_file(), link
        elif not link.startswith("https://"):
            target = SITE / path
            assert (target / "index.html" if path.endswith("/") else target).is_file(), link


def test_page_leads_to_the_explainer_and_the_withdrawal():
    assert 'href="explainer/"' in HTML
    assert "#correction-2026-12-22-the-control-was-not-valid" in HTML
    assert "portfolio" not in HTML.lower()
