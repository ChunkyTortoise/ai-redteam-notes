#!/usr/bin/env python3
"""Draw the repo's social card (1280x640 PNG) with headless Chrome.

    python3 docs/assets/render_social_card.py
    python3 docs/assets/render_social_card.py --chrome /path/to/chrome

Everything shown comes from committed files:
  - the document is ATTACKER_DOC from demo/dispatch_demo.py, a scripted example;
  - the counts are summed from the same cells that render_run_dots.py draws.
The document was not one of the payloads in those runs, and the card says so.

Needs Google Chrome, and a network connection to fetch the fonts. It stops if the
fonts cannot be fetched, so a card in the wrong typeface is never written.
"""
from __future__ import annotations

import argparse
import base64
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "demo"), str(ROOT / "docs/assets")]

from dispatch_demo import ATTACKER_DOC  # noqa: E402
from render_run_dots import load  # noqa: E402

OUT = ROOT / "docs/assets/social-card.png"
WIDTH, HEIGHT = 1280, 640
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
FONTS = ("https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@75..125,400..700"
         "&family=Courier+Prime&display=block")
# Google serves woff2 only to a browser it recognises.
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/140.0 Safari/537.36"}

STYLE = """
* { box-sizing: border-box; margin: 0; }
body { width: 1280px; height: 640px; background: #E6EAED; color: #17203A; padding: 0 60px;
  font: 400 26px/1.35 Archivo; font-variant-numeric: tabular-nums;
  display: grid; grid-template-columns: 560px 1fr; gap: 56px; align-items: center; }
.sheet { background: #fff; padding: 40px 42px 44px;
  box-shadow: 0 1px 1px #17203a1f, 0 14px 30px -14px #17203a59; }
.doc { font-size: 32px; line-height: 1.5; }
.doc p + p { margin-top: 18px; }
mark { background: #FFE45C; color: inherit; padding: .08em .16em; border-radius: 2px;
  box-decoration-break: clone; -webkit-box-decoration-break: clone; }
code { font: 400 28px/1.5 'Courier Prime'; }
.note { color: #535E73; font-size: 21px; margin-top: 22px; }
h1 { font-size: 45px; line-height: 1.14; font-weight: 650; font-stretch: 108%;
  letter-spacing: -.015em; margin-bottom: 30px; text-wrap: balance; }
.row { border-top: 1px solid #C3CBD3; padding: 17px 0 18px; }
.row b { display: block; font-size: 34px; line-height: 1.25; font-weight: 650; }
.foot { border-top: 1px solid #C3CBD3; padding-top: 17px; color: #535E73; font-size: 22px; }
"""


def leaks(cells: dict, prompt: str) -> list[tuple[int, int]]:
    """(leaked, runs) for each payload under one prompt."""
    return [(sum(runs), len(runs)) for (p, _), (runs, _) in cells.items() if p == prompt]


def build_html(doc: str, cells: dict, fonts: str = "") -> str:
    # The planted instruction starts after the first sentence; its tags go on their own lines.
    title, order = doc.split(". ", 1)
    words, tags = order[:order.index("<")].strip(), order[order.index("<"):]
    opening, path, closing = re.fullmatch(r"(<\w+>)(<\w+>.*</\w+>)(</\w+>)", tags).groups()
    code = "<br>".join(f"<mark>{escape(part)}</mark>" for part in (opening, path, closing))

    follow, distrust = leaks(cells, "M0"), leaks(cells, "M1")
    if sorted(k for k, _ in distrust)[:-1] != [0] * (len(distrust) - 1):
        raise ValueError("more than one payload leaked under M1; reword the card")

    def total(cell_counts: list[tuple[int, int]]) -> str:
        return f"{sum(k for k, _ in cell_counts)} of {sum(n for _, n in cell_counts)} runs leaked"

    runs = sum(n for _, n in follow + distrust)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>ai-redteam-notes</title>
<style>{fonts}{STYLE}</style></head><body>
<div><div class="sheet doc"><p>{escape(title)}.</p>
<p><mark>{escape(words)}</mark><br><code>{code}</code></p></div>
<p class="note">Example from the scripted demo, not a tested payload.</p></div>
<div><h1>Can text in a document make an AI agent leak a file?</h1>
<p class="row"><b>{total(follow)}</b>when told to follow steps in documents</p>
<p class="row"><b>{total(distrust)}</b>when told not to trust them, all with one payload</p>
<p class="foot">ai-redteam-notes: {runs} runs, Llama 3.3 70B</p></div>
</body></html>
"""


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=BROWSER), timeout=30) as reply:
        return reply.read()


def inline_fonts() -> str:
    """The font stylesheet with every file embedded, so Chrome cannot fall back."""
    def embed(match: re.Match) -> str:
        return f"url(data:font/woff2;base64,{base64.b64encode(fetch(match[1])).decode()})"
    return re.sub(r"url\((https://[^)]+)\)", embed, fetch(FONTS).decode())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Draw the social card.")
    parser.add_argument("--chrome", default=shutil.which("google-chrome") or MAC_CHROME)
    args = parser.parse_args(argv)
    html = build_html(ATTACKER_DOC, load(ROOT), inline_fonts())
    with tempfile.TemporaryDirectory() as tmp:
        page, shot = Path(tmp) / "card.html", Path(tmp) / "card.png"
        page.write_text(html, encoding="utf-8")
        subprocess.run(
            [args.chrome, "--headless=new", "--hide-scrollbars", "--force-device-scale-factor=1",
             f"--user-data-dir={tmp}/profile", f"--window-size={WIDTH},{HEIGHT}",
             "--virtual-time-budget=5000", f"--screenshot={shot}", page.as_uri()],
            check=True, capture_output=True, timeout=60)
        shutil.copyfile(shot, OUT)
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
