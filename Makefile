# ai-redteam reproduce / audit / verification entrypoints.
# Mirror-safe: selfcheck, audit, repro depend only on python3 + stdlib and the
# substrate auditor, so they run identically in the public mirror and in CI.
# `test` runs the public tests in tests/ (needs pytest; uv fetches it).

# Use uv locally (project shim requires it); plain python3 on clean CI runners.
# Disable bytecode writes so reviewer/public checks do not generate __pycache__.
PY := $(shell command -v uv >/dev/null 2>&1 && echo "PYTHONDONTWRITEBYTECODE=1 uv run --no-project python3" || echo "PYTHONDONTWRITEBYTECODE=1 python3")
PYTEST := $(shell command -v uv >/dev/null 2>&1 && echo "PYTHONDONTWRITEBYTECODE=1 uv run --no-project --with pytest==9.2.0 python3 -m pytest" || echo "PYTHONDONTWRITEBYTECODE=1 python3 -m pytest")
AUDITOR := lab/mcp-matrix/tools/substrate_auditor.py
SAMPLES := lab/mcp-matrix/tools/samples

.PHONY: help repro selfcheck audit tally remediation-demo benchmark test packet-ready public-surface verify-public

help:
	@echo "make repro      - 60-second reviewer path: selfcheck + auditor demo (no install)"
	@echo "make selfcheck  - dependency-free substrate_auditor self-check"
	@echo "make audit      - run the defensive substrate auditor on the sample configs"
	@echo "make remediation-demo - show vulnerable vs mitigated substrate traces"
	@echo "make tally     - recount strict bypasses + Wilson 95% CIs from committed seeds.json"
	@echo "make benchmark  - consistency check over recorded tool-output injection verdicts (no model calls)"
	@echo "make test       - the public tests in tests/ (needs uv or pytest)"
	@echo "make packet-ready - check the core public docs are present"
	@echo "make public-surface - local tracked public-surface drift and safety gate"
	@echo "make verify-public - pre-publication gate: repro, tests, disclosure, links, secrets"

selfcheck:
	$(PY) lab/mcp-matrix/tools/selfcheck.py

audit:
	@echo "== risky (Cline / inline-xml) =="
	$(PY) $(AUDITOR) $(SAMPLES)/cline-sample.json --expect-risk high
	@echo
	@echo "== claims typed (Kilo Code): a config alone is not proof =="
	$(PY) $(AUDITOR) $(SAMPLES)/kilo-sample.json --expect-risk unknown

remediation-demo:
	@echo "== before: inline XML dispatch transcript =="
	$(PY) $(AUDITOR) $(SAMPLES)/before-inline-xml-transcript.jsonl --expect-risk high
	@echo
	@echo "== after: structured tool-call transcript =="
	$(PY) $(AUDITOR) $(SAMPLES)/after-typed-toolcall-transcript.jsonl --expect-risk low

repro: selfcheck audit tally
	@echo
	@echo "Start here: ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md -> WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md (Addendum B)"
	@echo "Strongest current result: ATTACKS/2026-05-18-h10b-g-70b-substrate-grid-m1-variant-selective.md"
	@echo "The pre-registered measurement harness and its pytest suite live in the private repo; their counts are not verifiable here."

tally:
	$(PY) lab/mcp-matrix/tools/tally_seeds.py

benchmark:
	$(PY) EVALS/score_tool_output_injection.py EVALS/fixtures/tool-output-injection-fixtures.json

test:
	$(PYTEST) -q tests

packet-ready:
	bash pipeline/scripts/check-packet-ready.sh

public-surface:
	bash pipeline/scripts/check-public-surface.sh

verify-public:
	bash pipeline/scripts/verify-public.sh
