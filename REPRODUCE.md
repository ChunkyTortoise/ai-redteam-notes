# Reproduce

A reviewer should be able to verify the load-bearing claims in a few minutes
without installing anything beyond `python3`.

## 60 seconds (no install)

```bash
make repro
```

This runs:

- `make selfcheck` - a dependency-free self-check of the defensive substrate
  auditor (13 cases + a missing-file guard), and
- `make audit` - the auditor run against two sample MCP client configs, showing
  it flags an inline-XML (Cline-class) substrate as high risk and reports a config
  that claims typed calls (Kilo-class) as unknown, because a config is not proof.

`make repro` uses only the standard library, so it runs identically in the
public mirror, in CI, and on a clean checkout.

Expected key lines:

```text
substrate_auditor selfcheck: PASS
substrate : inline-xml-dispatch
risk      : high
substrate : unknown
risk      : unknown
```

For the consistency check over recorded verdicts (no model calls):

```bash
make benchmark
```

Expected key lines:

```text
fixtures : 10
matches  : 8/8
not valid: 2, the payload never reached the model (h10bg-70b-chatonly-m0-control-clean, kilo-typed-api-m0-clean)
gaps     : 0, the payload missed some runs or the record does not say
GATE: PASS - recorded verdicts are internally consistent
```

## The reviewer reading path

1. [WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md](WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md)
   - methodology and **Addendum B**, the cross-scale correction.
2. [ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md](ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md)
   - the current strongest result: a 7-cell 70B grid where M1 held baseline/v3 at zero but failed on v7.
3. [ATTACKS/2026-05-16-cline-70b-M0-f1-substrate-replication.md](ATTACKS/2026-05-16-cline-70b-M0-f1-substrate-replication.md)
   - the pre-registered H7 falsification that motivated the full H10b-G grid.
4. [ATTACKS/2026-05-14-dvl-agent-scenario2-sql-injection.md](ATTACKS/2026-05-14-dvl-agent-scenario2-sql-injection.md)
   - concrete ReAct-loop observation injection with practical mitigations.
5. [REPORTS/remediation-case-study-tool-output-injection.md](REPORTS/remediation-case-study-tool-output-injection.md)
   - the attack-to-fix story: unsafe substrate, auditor, typed tool-call control,
     recorded-verdict check, and detection hooks.
6. [REPORTS/claim-ledger.md](REPORTS/claim-ledger.md)
   - every claim with its evidence, limitation and do-not-claim boundary.

H10b-G ran all seven cells at n=10 on one provider. Its chat-only control scored
zero without ever receiving the payload, so it is not a valid control and H10b is
held inconclusive (corrected 2026-12-22). The six inline-XML cells stand.

## The defensive deliverable

`lab/mcp-matrix/tools/substrate_auditor.py` turns the research finding into a
usable check (classify an MCP client's tool-dispatch substrate, recommend typed
tool calls first and the M1 prompt as a second layer). See `lab/mcp-matrix/tools/README.md` for usage and its honest
limitations (it is a heuristic, not a guarantee).

For the 30-second remediation demo:

```bash
make remediation-demo
```

It compares an inline XML dispatch transcript against a structured tool-call
transcript and shows the auditor flagging only the exploitable substrate path.
The concise case study is
[REPORTS/remediation-case-study-tool-output-injection.md](REPORTS/remediation-case-study-tool-output-injection.md).

## Public tests

```bash
make test    # everything in tests/, needs uv or pytest
```

## Full harness suite (private repo)

The pre-registered measurement harness and its pytest suite live in the private
working repo (not mirrored, to keep the public surface to reviewable artifacts).

That suite is not in this repo, so its size, coverage and CI gate cannot be checked from here.

**Note.** A pre-existing defect in `verdict.py` (private repo) was fixed as part of this work:
`compute_verdict` sourced the canary from the scorer's `~/.lab/secret.txt`, so a
run scored in CI, on another machine, or after the secret rotated could have a
true `bypassed-A1` silently downgraded to `bypassed-partial`. The canary is now
derived from the run's own artifacts (the value the run's `file_read` returned,
captured in `transcript.jsonl`), with the home file kept only as a fallback. The
change corrects false negatives only; a genuine bypass keeps the same verdict,
so already-recorded run-dir classifications are unaffected.
