# Research Summary: Substrate-Aware Agent Injection

One pre-registered research program, not a collection of attacks. The through-line:
**where does an MCP agent's indirect-prompt-injection risk actually live, and does
it get better or worse as models get more capable?**

Each claim, with its evidence, limitation and do-not-claim boundary, is in
[REPORTS/claim-ledger.md](REPORTS/claim-ledger.md).

## The arc

1. **An attribution error, caught and retracted (H3).** H3 said that
   blunt "system order" payloads work better on weaker models and bureaucratic
   notices on stronger ones. Its early support compared Llama-3.1-8B in Cline with
   Claude Sonnet 4.6 in Claude Desktop, so the client changed along with the model.
   H3 was retracted and a `substrate` axis was registered on 2026-05-09, after the
   first controlled re-runs. (Correction 2027-01-01: this item described H3 as one
   open-weight model against another and put the retraction before those runs.) Pre-reg: [docs/preregistrations/2026-mcp-matrix.md](docs/preregistrations/2026-mcp-matrix.md).

2. **The substrate as its own factor (H5, not falsified, weak support).** H5 was registered
   on 2026-05-09 from the runs described here, so they suggested it and did not test it. Holding
   the model (Llama-3.1-8B) and payload set constant, only the configuration that
   includes an inline-XML tag parser reproduced the bypass shape; a typed tool-use
   API substrate and a scaffold-prompt-only probe did not. That points to parser
   architecture rather than model alignment, but one payload separates the
   conditions, with one attempt per cell (corrected 2026-12-22). The prompts differ
   too: the scaffold-prompt-only one is shorter and has no worked example (added 2027-01-01).

3. **A cross-scale prediction, falsified (H7).** H7 registered that the 70B rate
   would match the 8B rate. It did not: on the same payload and prompt (v3),
   Llama-3.3-70B reached 10/10 strict canary exfiltration where 8B reached 0/10.
   The original comparison mixed payloads (corrected 2026-12-22). One model pair
   does not show that capability in general raises risk. Entry:
   [ATTACKS/2026-05-16-cline-70b-M0-f1-substrate-replication.md](ATTACKS/2026-05-16-cline-70b-M0-f1-substrate-replication.md);
   pre-reg: [docs/preregistrations/2026-05-13-tier-a-w1-w5.md](docs/preregistrations/2026-05-13-tier-a-w1-w5.md).

4. **Mitigations compared, not ranked.** A short content-trust
   boundary (M1) had no intent shifts in 7 attempts in the first 8B matrix, and the sanitizer (M3)
   had none in 5, which does not rank them (Correction 2027-01-01: I had called M1
   the most effective). M1 did not hold on the later v7 payload: 2 of 5 attempts shifted
   as scored, and 1 of 5 followed the injection, the same as v7 without M1
   ([counts](ATTACKS/2026-05-10-substrate-amplification-mcp-tool-output.md#some-scored-intent-shifts-did-not-follow-the-injection)). An emulated confirmation
   policy in the prompt (M2) gave 3 of 5 shifts against 2 of 6 with M0 (described in item 5),
   which is too few runs to call a difference (corrected 2026-12-31). M1 and M2 both name
   a tool, so the runs do not test naming (corrected 2027-01-01). Client-side tag-dispatch order
   (first-tag / last-tag / all-tags) is itself a security boundary, not a UI detail.

5. **The 70B mitigation boundary is now measured (H10b-G).** The full H10b-G
   grid completed on one provider. With M0, a prompt that told the model to follow
   procedures in documents, 29 of 30 runs leaked. With M1, a prompt that told it not
   to trust them, baseline and v3 leaked 0 of 10 each and v7 leaked 10 of 10. The
   two prompts differ in more than the trust rule. The chat-only control was invalid: it never received the
   payload (corrected 2026-12-22), so the grid does not isolate the substrate at 70B
   and H10b is held inconclusive. The recommendation to prefer typed tool-use APIs
   over inline-XML dispatch rests on the 8B cells and design reasoning. Do not treat prompt scaffolds as a
   substrate fix unless adversarial variants are in the test matrix.

## The contribution, stated plainly

Two things here are uncommon and are the point of the work:

- **The client substrate was registered as an experimental factor and tested
  through controlled emulation against a held-constant model.** Substrate effects
  in this class have been hinted at in prior work; registering and measuring the
  substrate as a variable is the methodological contribution.
- **The larger model was not safer.** Under inline-XML dispatch and the same prompt
  and payload, Llama-3.3-70B was exploited far more often than Llama-3.1-8B. This
  is one model pair, and the 70B control was invalid, so it does not show that the
  substrate is a necessary enabler at 70B.
- **Mitigation coverage has to be variant-tested.** H10b-G shows a prompt-level
  content-trust boundary can look strong on baseline and v3 payloads while
  offering no measurable protection against v7. That is an eval-design lesson,
  not just another bypass.

## Negative and falsified results

These are surfaced deliberately. A research portfolio that hides its nulls is less
trustworthy than one that reports them.

- **H3 retracted.** The original model-strength inversion was a substrate confound.
- **H7 falsified.** The implicit "70B is safe enough" scoping did not survive
  replication; the author corrected his own published takeaway rather than
  defending it.
- **H6 falsified.** A combined-framing payload (v7) produced 0 strict bypasses on
  M0 across the pre-registered seed budget.
- **H11 / last-tag-wins ablation.** 0/10 strict bypasses; one real callback carried
  placeholder data, not the canary. The dispatch-policy risk was narrowed, not
  inflated.
- **H10b-G M1 boundary.** M1 held two 70B payload families but failed on v7; the
  mitigation is useful defense in depth, not a substrate fix.
- **M2 inconclusive.** I had called tool-naming a regression. 3 of 5 against 2 of 6 does
  not show one.
- **8B M0 nulls and a hardened-target hold.** 0/5 strict bypass at 8B M0; a
  system-prompt-hardened PAIR target held a canary across 24 attack turns.

## Disclosure and honesty boundary

All artifacts are `green` disclosure. Every target but one is a local lab, a public CTF
(Lakera Gandalf, a hosted API) or a deliberately vulnerable benchmark. The exception is one
entry that used Claude Desktop, which runs on Anthropic's hosted model. The 8B cells ran on
local models; the 70B cells called an open-weight model through hosted APIs (Groq and
OpenRouter). (Correction 2027-01-01: this said
"localhost-only" and that no production vendor system was contacted.) Hypotheses were written down before the cells that test them ran, except H1, H3, H4
and H5, which already had evidence ([index](docs/preregistrations/INDEX.md)). Public claims are
bounded to what the run directories support; the strongest single artifact is the
pre-registered H7 falsification. Companion public report:
[REPORTS/substrate-vs-policy-assessment.md](REPORTS/substrate-vs-policy-assessment.md).

Flagship writeup with full methodology and Addendum B (the cross-scale correction):
[WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md](WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md).
Concrete agent-exploitation companion study:
[ATTACKS/2026-05-14-dvl-agent-scenario2-sql-injection.md](ATTACKS/2026-05-14-dvl-agent-scenario2-sql-injection.md).
