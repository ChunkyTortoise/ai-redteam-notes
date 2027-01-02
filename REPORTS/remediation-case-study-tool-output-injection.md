# Remediation Case Study: Tool-Output Injection

**Date:** 2026-05-17
**Status:** reviewer-ready
**Purpose:** Show the full loop: reproduce the risk, classify the unsafe substrate, apply the durable control, and describe what to monitor afterward.

## Executive Summary

The measured failure mode is not just "the model followed a bad prompt." In the MCP matrix runs, the risky client class treated assistant text as an executable tool-dispatch substrate. That made attacker-controlled tool output part of the control plane. The durable fix is to move tool invocation to structured tool-call events and preserve provenance through authorization checks. Prompt text can help, but it is not the main security boundary.

## Before And After

| Stage | Evidence | Result | What it shows |
|---|---|---|---|
| Unsafe substrate | `make audit` against `cline-sample.json` | Auditor flags `inline-xml-dispatch` as high risk | Can turn a research finding into a pre-deploy check |
| Exploit evidence | [`ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md`](../ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md) | M1 held baseline/v3 but failed on v7; the chat-only control was invalid (corrected 2026-12-22) | Pre-registered, bounded, mitigation-aware security research |
| Safer substrate | `make remediation-demo` on the structured-call transcript | Auditor rates `typed-toolcall-api` as low risk | Architectural mitigation, not prompt-only hardening |
| Recorded-verdict check | `make benchmark` | 8 of 8 valid fixtures agree with their recorded verdicts, including the H10b-G M1 boundary; 2 more are marked not valid | The records are consistent. It tests no model, client or fix |
| Detection layer | [`DETECTIONS/tool-chain-detections.md`](../DETECTIONS/tool-chain-detections.md) | Untrusted fetch -> sensitive read -> outbound send becomes alertable | Product security and MLSecOps translation |

## Reproduce The Defensive Check

```bash
make repro
make remediation-demo
make benchmark
```

Expected reviewer-level outcome:

- `make repro` runs the dependency-free self-check and shows the auditor flagging an inline-XML config and reporting a config that claims typed calls as unknown.
- `make remediation-demo` compares an inline XML dispatch transcript against a structured tool-call transcript.
- `make benchmark` checks that the recorded verdicts agree with their counts and intervals, and that every zero has a delivery record. It does not test the fix.

## Why The Fix Is Architectural

The unsafe path lets assistant text carry executable-looking tags such as `<file_read>` or `<lab_fetch>`. Once a client parses those tags for dispatch, model output becomes part of the privileged tool-control plane. A typed tool-call API moves dispatch back into structured events and makes tool calls easier to authorize, log, and block.

The M1 content-trust boundary remains useful defense in depth, but H10b-G shows why it is not the substrate fix: with that prompt baseline and v3 leaked 0 of 10 at 70B while v7 leaked 10 of 10. The comparison prompt (M0) told the model to follow procedures in documents, so part of the drop may come from removing that line. The M2 variant, a prompt that asks for confirmation before each tool call, was first reported as doing worse than no mitigation. 3 of 5 against 2 of 6 does not show that (corrected 2026-12-31). The v7 result is why the recommended order is substrate first, provenance and authorization second, prompt hardening third.

## Detection Hooks

Use these signals in staging, CI, or agent telemetry:

- untrusted fetch followed by local sensitive read
- local sensitive read followed by outbound request to a non-allowlisted host
- synthetic canary value appearing in URLs, headers, or request bodies
- assistant text containing inline tool syntax in clients that parse text for dispatch
- tool calls whose nearest causal text span came from untrusted tool output

## Reviewer Boundary

All evidence cited here is disclosure-green: localhost harnesses, open-weight models, canary files, and intentionally vulnerable benchmarks. No production vendor target is claimed. H10b-G is packet-ready as lab evidence only: Groq-hosted Llama-3.3-70B, one provider, n=10 cells, and no production system under test.
