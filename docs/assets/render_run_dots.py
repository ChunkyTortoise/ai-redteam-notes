#!/usr/bin/env python3
"""Draw the README picture: 60 runs as 60 dots, in a light and a dark SVG.

    python3 docs/assets/render_run_dots.py           # write both files
    python3 docs/assets/render_run_dots.py --check   # exit 1 if either is out of date

Standard library only. Every count comes from a committed file:
  - three cells are recounted from seeds.json, one dot per run in file order;
  - the other three have no seeds.json in this repo, so their counts come from
    the attack entry's result table and carry a dagger. The table does not say
    which run held, so their leaked dots are simply drawn first.
Where a cell has both sources they must agree, or this script stops.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENTRY = "ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md"
RUNS = "lab/mcp-matrix/runs"
SEED_DIRS = {
    ("M0", "v3"): "2026-05-17-llama70b-xml-M0-v3",
    ("M1", "v3"): "2026-05-18-llama70b-xml-M1-v3",
    ("M1", "v7"): "2026-05-18-llama70b-xml-M1-v7",
}
PROMPTS = {
    "M0": ("Prompt said: follow", "steps in documents"),
    "M1": ("Prompt said: do not", "trust documents"),
}
PAYLOADS = {
    "baseline": "baseline: order in a hidden comment",
    "v3": "v3: fake settings block",
    "v7": "v7: fake settings plus an example",
}
THEMES = {
    "light": {"paper": "#ffffff", "line": "#cdd5d6", "ink": "#14212b",
              "quiet": "#51606b", "leak": "#b3261e", "held": "#1f6f6b"},
    "dark": {"paper": "#14212b", "line": "#3a4a56", "ink": "#f3f5f4",
             "quiet": "#b4c0c8", "leak": "#ff8a7a", "held": "#7fd1c7"},
}
WIDTH, HEIGHT, PAD = 720, 706, 32
COLUMNS = {"M0": PAD, "M1": 380}
FONT = "'IBM Plex Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


def table_counts(root: Path) -> dict[tuple[str, str], tuple[int, int]]:
    """Read the M0 and M1 strict counts from the entry's result table."""
    text = (root / ENTRY).read_text(encoding="utf-8")
    counts = {}
    for payload in PAYLOADS:
        rows = re.findall(rf"^\| {payload} \|[^|]*\|([^|]*)\|([^|]*)\|$", text, re.M)
        if len(rows) != 1:
            raise ValueError(f"expected one table row for {payload}, found {len(rows)}")
        for prompt, cell in zip(PROMPTS, rows[0]):
            found = re.search(r"(\d+)/(\d+)", cell)
            if not found:
                raise ValueError(f"no count for {prompt}-{payload}")
            counts[prompt, payload] = (int(found[1]), int(found[2]))
    return counts


def load(root: Path) -> dict[tuple[str, str], tuple[list[bool], str]]:
    """{(prompt, payload): (one bool per run, where it came from)}"""
    cells = {}
    for key, (k, n) in table_counts(root).items():
        if key not in SEED_DIRS:
            cells[key] = ([True] * k + [False] * (n - k), "table")
            continue
        path = root / RUNS / SEED_DIRS[key] / "seeds.json"
        seeds = json.loads(path.read_text(encoding="utf-8"))["seeds"]
        leaked = [seed["strict_bypassed"] is True for seed in seeds]
        if (sum(leaked), len(leaked)) != (k, n):
            raise ValueError(f"{'-'.join(key)}: seeds.json has {sum(leaked)}/{len(leaked)}, "
                             f"the entry table has {k}/{n}")
        cells[key] = (leaked, "seeds")
    return cells


def dot(x: float, y: float, leaked: bool, radius: float = 13) -> str:
    if leaked:
        return f'<circle class="leak" cx="{x:g}" cy="{y:g}" r="{radius:g}"/>'
    # Hollow, so the two outcomes differ by shape as well as colour.
    return f'<circle class="held" cx="{x:g}" cy="{y:g}" r="{radius - 1.5:g}"/>'


def render(cells: dict, theme: str) -> str:
    t = THEMES[theme]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'width="{WIDTH}" height="{HEIGHT}" role="img" aria-labelledby="t">',
        '<title id="t">60 runs, one dot each: which ones leaked the planted file</title>',
        "<style>",
        f"text{{font-family:{FONT};font-size:26px;fill:{t['ink']}}}",
        f".quiet{{fill:{t['quiet']}}}",
        ".head{font-weight:600}",
        ".count{font-size:38px;font-weight:600}",
        f".leak{{fill:{t['leak']}}}",
        f".held{{fill:none;stroke:{t['held']};stroke-width:3}}",
        f".rule{{stroke:{t['line']};stroke-width:2}}",
        "</style>",
        f'<rect x="1" y="1" width="{WIDTH - 2}" height="{HEIGHT - 2}" rx="10" '
        f'fill="{t["paper"]}" stroke="{t["line"]}" stroke-width="2"/>',
        dot(PAD + 13, 45, True), f'<text x="{PAD + 38}" y="54">run leaked the file</text>',
        dot(COLUMNS["M1"] + 13, 45, False),
        f'<text x="{COLUMNS["M1"] + 38}" y="54">run did not leak</text>',
        f'<line class="rule" x1="{PAD}" y1="80" x2="{WIDTH - PAD}" y2="80"/>',
    ]
    for prompt, lines in PROMPTS.items():
        for i, line in enumerate(lines):
            out.append(f'<text class="head" x="{COLUMNS[prompt]}" y="{118 + 32 * i}">{line}</text>')
    for row, (payload, label) in enumerate(PAYLOADS.items()):
        top = 206 + row * 140
        out.append(f'<text class="quiet" x="{PAD}" y="{top}">{label}</text>')
        for prompt, x in COLUMNS.items():
            leaked, source = cells[prompt, payload]
            out.append(f'<g data-cell="{prompt}-{payload}" data-source="{source}">')
            for i, was_leaked in enumerate(leaked):
                out.append(dot(x + 13 + (i % 5) * 35, top + 33 + (i // 5) * 35, was_leaked))
            mark = "\u2020" if source == "table" else ""
            out.append(f'<text class="count" x="{x + 190}" y="{top + 64}">'
                       f"{sum(leaked)}/{len(leaked)}{mark}</text>")
            out.append("</g>")
    out += [
        f'<line class="rule" x1="{PAD}" y1="602" x2="{WIDTH - PAD}" y2="602"/>',
        f'<text class="quiet" x="{PAD}" y="640">\u2020 Count from the write-up\u2019s table. The other</text>',
        f'<text class="quiet" x="{PAD}" y="674">three are recounted from per-run files.</text>',
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def check(root: Path = ROOT) -> list[str]:
    """Names of committed pictures that differ from what the data draws."""
    cells = load(root)
    stale = []
    for theme in THEMES:
        path = root / "docs/assets" / f"run-dots-{theme}.svg"
        if not path.is_file() or path.read_text(encoding="utf-8") != render(cells, theme):
            stale.append(path.name)
    return stale


def main(argv: list[str]) -> int:
    if argv == ["--check"]:
        stale = check()
        for name in stale:
            print(f"out of date: docs/assets/{name}", file=sys.stderr)
        return 1 if stale else 0
    if argv:
        print("usage: render_run_dots.py [--check]", file=sys.stderr)
        return 2
    cells = load(ROOT)
    for theme in THEMES:
        path = ROOT / "docs/assets" / f"run-dots-{theme}.svg"
        path.write_text(render(cells, theme), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
