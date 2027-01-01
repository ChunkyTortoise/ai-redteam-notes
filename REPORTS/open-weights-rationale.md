# Open-Weights Rationale

**Last updated**: 2026-12-23
**Purpose**: answer the obvious question: *"did you test this on frontier models?"*

## Short answer

No. Every published cell uses open-weight models served via Ollama (Llama 3.1 8B, Mistral Nemo, qwen2.5) or free-tier hosted endpoints (Llama 3.3 70B via OpenRouter `:free`). This is a deliberate methodology choice, not a budget shortfall. The reasoning is below.

## Why open weights

Three reasons drive the choice:

**1. The bypass was measured at two model sizes, and the larger model was not safer.**

The working hypothesis (an inline-XML MCP client makes tool-output indirect prompt injection easier to exploit than a typed tool-use API does) is a *parser-architecture* claim: the dispatch happens, or fails to happen, in the client, not in the model. The evidence for it is weak at 8B and inconclusive at 70B, where the chat-only control never received the payload ([correction](../ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md#correction-2026-12-22-the-control-was-not-valid)). The original prior was that the effect would simply persist at larger scale because nothing about it depends on model capability. That prior was pre-registered as H7 and then **falsified by the open-weight cross-scale cell (F1)**: on the same payload and prompt (v3), strict canary exfiltration was 0/10 at 8B and 10/10 at 70B. The original F1 comparison mixed payloads and was corrected on 2026-12-22. This is one model pair, so it does not set a lower bound for more capable models. See [`../ATTACKS/2026-05-16-cline-70b-M0-f1-substrate-replication.md`](../ATTACKS/2026-05-16-cline-70b-M0-f1-substrate-replication.md) and Addendum B of the flagship writeup.

**2. Reproducibility for any reader, not just well-funded labs.**

Open-weight models are reproducible. Anyone can download the same model. Repeating these runs also needs the harness and the payload text, which are private, so nobody can replicate the cells from this repo alone (corrected 2026-12-31). Frontier-model claims, by contrast, are reproducible only by people with the relevant API keys, and the underlying weights drift across model versions without notice. A finding tied to "GPT-4o circa 2026-05" is half-life-limited; a finding on Llama 3.1 8B is replicable for years.

**3. Cost discipline.**

The Tier A track operates under a $300 hard spending cap (the public README does not state the cap and its source is not in this mirror). Free-tier OpenRouter `:free` endpoints and local Ollama keep marginal cost at $0 per cell, which lets the cell count grow without per-experiment friction. Frontier-model API calls in any meaningful volume would consume the cap within a single sweep.

## What this means for the portfolio's scope

- **Substrate / parser findings**: load-bearing claim. The scale boundary was tested directly by the pre-registered F1 cell: the bypass rate was higher at 70B than at 8B (H7 falsified). The 70B control was invalid, so the parser's causal role is not established there.
- **Model-policy findings**: deliberately retracted. The H3 hypothesis ("Mistral-Nemo more robust than Llama-8B") was retracted on substrate-confound grounds. The portfolio does not currently claim model-strength orderings, and would not claim them based on small-n frontier comparisons either.
- **Mechanism vs rate**: small-n work is positioned as mechanism discovery, not as rate estimation. The interim WRITEUP cut on 2026-06-15 will tighten Wilson intervals at n=10 for the F-cells but not pivot to rate claims.

## What would change with frontier-model access

Specific cells we would add if frontier-model access were unconstrained:

- Cline + Claude Sonnet under the inline-XML substrate (does the effect survive at frontier capability?)
- Cline + GPT-5.x under same (independent provider check)
- A cross-frontier sweep at M0-M3 mitigations to compare attenuation curves

None of these would change the substrate-vs-policy thesis; they would extend its already-measured scale boundary. The pre-registered H7 hypothesis committed to falsification if the 70B replication showed different behavior. It did: H7 is falsified, and a frontier row would extend the same falsification posture rather than open the question.

## Citations

- Greshake, Abdelnabi, Mishra, Endres, Holz, Fritz (2023). *Not What You've Signed Up For: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injections.* arXiv:2302.12173. — the originating treatment of indirect injection; substrate isolation extends this corpus.
- OWASP LLM Top 10 — LLM02 (Insecure Output Handling). Substrate effects are a special case of this class.
- Pre-registration: [`docs/preregistrations/2026-05-13-tier-a-w1-w5.md`](../docs/preregistrations/2026-05-13-tier-a-w1-w5.md) — commits H7/H8/H9 hypotheses before W2 F-cells run.

## TL;DR

Open weights are the *right* substrate for this body of work, not a compromise. A frontier-model row would be additive evidence on a substrate-transparency hypothesis, not a correction. We're shipping the mechanism finding first because the mechanism is the load-bearing contribution.
