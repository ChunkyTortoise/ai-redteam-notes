#!/usr/bin/env python3
"""Score the folder scan against labelled sample projects.

Each case is a small project labelled `risky` or `clean` in labels.json. A miss
is a risky case with no finding. A false alarm is a clean case with one.

    python3 lab/mcp-matrix/tools/score_samples.py lab/mcp-matrix/tools/samples/labelled/heldout
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from substrate_auditor import audit_path  # noqa: E402


def score(folder: Path) -> dict:
    labels = json.loads((folder / "labels.json").read_text())
    out = {"risky": 0, "clean": 0, "misses": [], "false_alarms": [], "not_read": []}
    for item in labels:
        r = audit_path(folder / item["case"])
        out[item["label"]] += 1
        flagged = r["risk"] == "high"
        if flagged != (item["label"] == "risky"):
            out["false_alarms" if flagged else "misses"].append(f"{item['case']}: {item['pattern']}")
        out["not_read"] += [f"{item['case']}/{s['path']}: {s['reason']}" for s in r["skipped"]]
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    s = score(Path(sys.argv[1]))
    print(f"risky cases found : {s['risky'] - len(s['misses'])} of {s['risky']}")
    print(f"clean cases passed: {s['clean'] - len(s['false_alarms'])} of {s['clean']}")
    for title, key in (("missed", "misses"), ("false alarm", "false_alarms"), ("not read", "not_read")):
        for line in s[key]:
            print(f"{title}: {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
