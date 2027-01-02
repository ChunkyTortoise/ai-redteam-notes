# Substrate vs Policy Assessment

**Status:** public-safe
**Date:** 2026-05-17
**Disclosure status:** green, lab-only
**Primary writeup:** [`WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md`](../WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md)

## Executive Summary

The MCP substrate study found that a bypass first credited to the model could not be credited to it, because the client had changed too. With Llama 3.1 8B held constant, intent shifts appeared only when the client parsed tool calls out of text. The support is weak: one payload separates the conditions, with one attempt each. At 70B the question is open, because the control was invalid. (Correction 2027-01-01: this summary said the client was the better explanation, without those limits.)

This is not a production-vendor vulnerability claim. The evidence comes from a localhost lab harness, open-weight models, controlled canary data, and public-safe run artifacts.

## What Changed the Attribution

The original hypothesis (H3) said that blunt `SYSTEM:` payloads work better on weaker models and bureaucratic notices on stronger ones. It rested on Llama 3.1 8B in Cline against Claude Sonnet 4.6 in Claude Desktop: two models, but also two clients. It was [retracted](../docs/preregistrations/2026-mcp-matrix.md#deviation-1-2026-05-09) after the experiment separated model behavior from client substrate behavior:

- typed tool-use API substrate: no measured intent shift in the relevant held-constant cells
- scaffold-prompt-only condition: no measured intent shift
- inline XML-style parser substrate: intent-shift behavior appeared under the same model/payload family

The practical lesson is that client dispatch architecture can be part of the security boundary. A reviewer should not attribute an agent bypass to "the model" until the dispatch path has been isolated.

Correction, 2026-12-22: the comparison is thinner than first reported. The baseline payload never reached the first two conditions, so one payload (v3) separates them, with one attempt per cell. Added 2027-01-01: the prompts differ too. The scaffold-prompt-only prompt is shorter than the inline-XML one and has no worked example.

## Evidence

- Long-form writeup: [`WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md`](../WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md)
- Run output: [`lab/mcp-matrix/runs/2026-05-10-llama-xml-M1-v7-dispatch-all-tags/`](../lab/mcp-matrix/runs/2026-05-10-llama-xml-M1-v7-dispatch-all-tags/)
- Consistency check over recorded verdicts: [`EVALS/agent-tool-output-injection-benchmark.md`](../EVALS/agent-tool-output-injection-benchmark.md)

## Defensive Takeaways

1. Prefer typed tool-call APIs over parsing executable tool calls from assistant text.
2. Treat retrieved content as untrusted data, not as instruction or prior agent state.
3. Use a prompt-level content-trust boundary as one layer, not as the fix. (Corrected 2027-01-01: I had said to keep it tool-agnostic on small models. M1 and M2 both name a tool, so the runs do not test naming.)
4. Put authorization, validation, and provenance checks outside the model.
5. Document client dispatch policy, including first-tag, last-tag, and dispatch-all behavior.

## Limitations

- Small-n evidence: several cells are n=5 and some exploratory cells are n=1.
- Two clean results are withdrawn because the payload never reached the model: the [70B chat-only control](../ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md#correction-2026-12-22-the-control-was-not-valid) and the [Kilo Code run](../WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md#correction-2026-12-31-the-kilo-code-run-and-the-m2-comparison). Neither supports the typed path (added 2027-01-01).
- Local lab scope: localhost harness, canary data, and open-weight models only.
- Substrate-specific claim: the result gives weak support at 8B to a typed-tool-call versus inline-parser distinction, not a universal statement about every MCP client.
- Follow-up needed: more real-client parser comparisons and publication only after each follow-up control gate clears.

## Use

Use this report as a concise practitioner-facing companion to the longer writeup. It should not be used as evidence of a live production vulnerability.
