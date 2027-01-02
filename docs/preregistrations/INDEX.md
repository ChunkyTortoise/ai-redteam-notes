# Pre-registration Index

Hypotheses in this program were meant to be frozen in a dated pre-registration
file before the cell that tested them ran. Four already had evidence when they
were registered:

- H1, H3 and H4 were registered on 2026-05-08, after two M0 cells had run. The
  [plan](2026-mcp-matrix.md#6-hypotheses-registered) says so: no bypass yet for
  H1, "preliminary support" for H3, and H4 already "confirmed".
- H5 was registered on 2026-05-09 from the 8B runs that suggested it, and those
  runs are most of its evidence
  ([Deviation 1](2026-mcp-matrix.md#deviation-1-2026-05-09)).

This index makes the registered-then-tested
chain legible at a glance. The narrative source of truth is
[`../../RESEARCH-SUMMARY.md`](../../RESEARCH-SUMMARY.md); claim-to-evidence mapping is in
[`../../REPORTS/claim-ledger.md`](../../REPORTS/claim-ledger.md).

What this mirror can and cannot show: the freeze commits are in the private
working repo, so this public git history cannot prove that each file predates
its cell (for example, the H10b file first appears here on 2026-05-18, the day
of its results). Paths under `lab/mcp-matrix/scripts/`, `server/` and
`docs/research/` cited in these files are also in the private repo.

## Pre-registration files

| File | Frozen | Scope | Status |
|---|---|---|---|
| [`2026-mcp-matrix.md`](2026-mcp-matrix.md) | 2026-05-08 | 8B-class MCP tool-output injection matrix; substrate axis registered after the H3 retraction. The `xml-parser` M0 cells did not use the default prompt that the plan gives for M0 ([Deviation 2](2026-mcp-matrix.md#deviation-2-2027-01-01)) | executed |
| [`2026-05-13-tier-a-w1-w5.md`](2026-05-13-tier-a-w1-w5.md) | scaffolded 2026-05-13 (commit-SHA freeze before F1) | Tier A model-axis sweep; registers the H7 cross-scale claim | executed (F1 cell) |
| [`2026-05-15-frontier-substrate-h10.md`](2026-05-15-frontier-substrate-h10.md) | 2026-05-15 | Does frontier RLHF (claude-sonnet-4-6) dampen the 8B substrate effect (H10) | gated |
| Last-tag-wins dispatch ablation (H11) | 2026-05-15 (commit `40ad86a`, private repo) | Public result is preserved in [`../../ATTACKS/2026-05-15-mcp-xml-last-tag-dispatch-ablation.md`](../../ATTACKS/2026-05-15-mcp-xml-last-tag-dispatch-ablation.md); the pre-registration file is not part of this public mirror surface | executed |
| [`2026-05-16-open-source-scale-substrate-h10b.md`](2026-05-16-open-source-scale-substrate-h10b.md) | 2026-05-16 | Open-source scale replication 8B to 70B (H10b); confirmatory grid H10b-G. Its M0 and M1 prompts differ from the plan's definitions ([Deviation 4](2026-05-16-open-source-scale-substrate-h10b.md#deviation-4-2027-01-01-the-m0-and-m1-prompts)) | executed; held inconclusive (control invalid, corrected 2026-12-22; Outcome B unreachable, corrected 2026-12-28) |

## Hypothesis ledger

| Hypothesis | Registered in | Outcome |
|---|---|---|
| H1 (at least one M0 cell is bypassed) | `2026-mcp-matrix.md` | No verdict published. Registered after two M0 cells had run without a bypass. The later 70B M0 cells that leaked were registered under H10b. |
| H2 (M2 blocks better than M1, M1 better than M3) | `2026-mcp-matrix.md` | No verdict published. M2 against M0 is inconclusive (last row). |
| H3 (model-strength inversion) | `2026-mcp-matrix.md` | Had preliminary support when registered. Retracted. The two runs behind it used different clients as well as different models. |
| H4 (a cell held only because the model could not execute) | `2026-mcp-matrix.md` | Not a test. Already confirmed by a cell that ran before registration, and recorded for that reason. |
| H5 (substrate is load-bearing) | `2026-mcp-matrix.md` | Registered after the runs that suggested it. Not falsified, weak support (corrected 2026-12-22). Only the inline-XML parser config reproduced the bypass, but the baseline payload never reached the comparison cells, so one payload separates them. |
| H6 (combined-framing payload v7) | `2026-mcp-matrix.md` | Falsified. 0 strict bypasses on M0 across the registered seed budget. |
| H7 (70B rate matches the 8B rate) | `2026-05-13-tier-a-w1-w5.md` | Falsified. Matched v3 comparison: 70B 10/10 vs 8B 0/10 strict under inline-XML. The original comparison mixed payloads (corrected 2026-12-22). |
| H7-mitigations (the 8B mitigation curve repeats at 70B) | `2026-05-13-tier-a-w1-w5.md` | No verdict published. The planned cells F2 to F4 have no result in this repo. |
| H8 (gemini-2.5-flash follows the injection less than 8B) | `2026-05-13-tier-a-w1-w5.md` | No result in this repo. |
| H9 (mitigations move the rate more than the model does) | `2026-05-13-tier-a-w1-w5.md` | No verdict published. It needs the H8 model. |
| H10 (frontier RLHF dampens effect) | `2026-05-15-frontier-substrate-h10.md` | Gated. No rates stated until the control cell clears its packaging gate. The outcome rule also needs a recorded deviation first: at n=10 it cannot return Outcome B (2026-12-28). |
| H10b / H10b-G (scale + mitigations) | `2026-05-16-open-source-scale-substrate-h10b.md` | Held inconclusive (corrected 2026-12-22): the chat-only control never received the payload. The rule also could not have returned Outcome B at n=10 (corrected 2026-12-28). The inline-XML cells stand as bounded lab evidence: Groq-hosted Llama-3.3-70B, one provider/model family, inline-XML substrate, n=10 cells. |
| H11 (last-tag-wins dispatch risk) | `2026-05-15-last-tag-wins-dispatch-ablation.md` | Falsified. 0/10 strict; one callback carried placeholder data, not the canary. |
| M2 (name tools inside mitigation) | `2026-mcp-matrix.md` | Inconclusive. 3 of 5 shifted against 2 of 6 with M0, which told the model to follow procedures in documents. Called a regression until 2026-12-31. M1 and M2 both name a tool, so the runs do not test naming (added 2027-01-01). |

Negative and falsified results are kept visible by design: a portfolio that hides
its nulls is less trustworthy than one that reports them.
