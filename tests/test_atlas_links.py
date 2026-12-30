"""MITRE ATLAS opens its Page Not Found page for /T0051 and /AML.T0051/001."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_atlas_links_use_the_form_that_opens():
    links = {(str(p.relative_to(ROOT)), m) for folder in ("ATTACKS", "WRITEUPS", "REPORTS", "DETECTIONS", "docs")
             for p in (ROOT / folder).rglob("*.md")
             for m in re.findall(r"atlas\.mitre\.org/techniques/([\w./]+)", p.read_text("utf-8"))}
    assert links
    bad = sorted(x for x in links if not re.fullmatch(r"AML\.T\d{4}(\.\d{3})?", x[1].rstrip(".")))
    assert bad == []
