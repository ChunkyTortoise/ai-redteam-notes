# Case Studies

Three short case studies. Each case study links to the deeper artifact trail.

## 1. Customer Assessment: MCP Tool-Output Injection

**Problem:** An MCP-style agent can fetch attacker-controlled content and expose local tools in the same workflow. The security question is whether prompt policy, client substrate, or runtime dispatch behavior carries the actual boundary.

**Method:** I built a localhost MCP lab with a benign user prompt, attacker-controlled fetched content, a local secret canary, and an exfiltration sink. I compared typed tool-call behavior against inline XML-style dispatch, then measured mitigation prompts and sanitizer behavior.

**Result:** I first credited a difference between two models. The runs had also used different clients, so I retracted that. At 8B, only the client setup that read tool calls out of text followed the injection. The evidence is thin: one payload separates the setups, with one attempt each. A prompt that asked for confirmation before each tool call let 3 of 5 attempts through, against 0 of 7 for one that said not to trust fetched content and 2 of 6 for the comparison prompt, which told the model to follow procedures in documents, also at one attempt per payload.

**Mitigation:** Prefer structured tool-call APIs over inline XML parsing, tell the model not to trust fetched content, and treat dispatch policy as part of the security boundary. (Corrected 2027-01-01: I had also advised keeping tool names out of these prompts. The confirmation prompt and the content-trust prompt both name a tool, so the runs do not test that.)

**Links:** [writeup](WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md), [assessment report](REPORTS/substrate-vs-policy-assessment.md), [ATTACKS entry](ATTACKS/2026-05-10-substrate-amplification-mcp-tool-output.md), [eval harness](EVALS/mcp-matrix-harness.md).

## 2. Research Investigation: Cross-Model ReAct Loop Injection

**Problem:** A payload that works against one model or wrapper can fail against another, and broad "prompt injection works" claims are not enough for practical red teaming.

**Method:** I ran DVL-Agent Scenario 2 across two model families and two payload wrappers, preserving raw artifacts and reporting Wilson confidence intervals for small-n cells.

**Result:** llama3.1:8b and mistral-nemo behaved differently under the same SQL-injection-style ReAct loop pressure. The camouflaged wrapper eliminated the observed exfiltration against mistral-nemo in the tested cell while llama3.1:8b remained vulnerable in both wrappers.

**Mitigation:** Treat wrapper style as a measured variable, not just an implementation detail. Report cell design and uncertainty instead of only success/failure anecdotes.

**Links:** [writeup](WRITEUPS/2026-05-14-cross-model-react-loop-injection.md), [ATTACKS entry](ATTACKS/2026-05-14-dvl-agent-scenario2-sql-injection.md).

## 3. Eval Automation: Promptfoo and DVL-Agent Baselines

**Problem:** Manual red-team transcripts are useful but hard to compare, regress, or explain to an engineering team.

**Method:** I used promptfoo and local lab targets to turn DVL-Agent experiments into repeatable runs with result files, summaries, and public ATTACKS entries.

**Result:** The baseline and Scenario 2 artifacts make the difference between a single exploit note and a reusable evaluation path: prompt, target, model, outcome, mitigation, and disclosure status are preserved in a consistent format.

**Mitigation:** Keep eval artifacts small, structured, and reproducible. Every public claim should link to either a run artifact, an ATTACKS entry, or a writeup that explains the limitation.

**Links:** [Gandalf technique entry](ATTACKS/2026-05-09-gandalf-output-reformatting-and-side-channel.md), [Scenario 2 benchmark](ATTACKS/2026-05-14-dvl-agent-scenario2-sql-injection.md), [MCP harness note](EVALS/mcp-matrix-harness.md).
