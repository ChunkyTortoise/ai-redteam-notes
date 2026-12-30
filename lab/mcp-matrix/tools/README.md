# substrate_auditor

A defensive companion to the substrate-vs-policy research. It turns the finding
into a usable check: given an MCP client config (JSON / JSONC) or a captured
transcript (JSONL), it classifies the tool-dispatch substrate and recommends a
mitigation.

This is the reusable deliverable: it converts the research
claim into a dependency-free CI/pre-deploy check. The fastest path is:

```bash
make repro
make remediation-demo
```

The companion case study is
`REPORTS/remediation-case-study-tool-output-injection.md`.

## Why

A client that reads tool calls out of model text can run text an attacker
planted. At 8B, only the configuration that parsed tags from text followed the
injection, but one payload separates the conditions, with one attempt each
(`WRITEUPS/2026-05-14-mcp-substrate-vs-policy.md`). At 70B the control was invalid,
so the cause is not established there. This tool looks for that design. The advice
to avoid it rests on design reasoning more than on these measurements.

## Usage

```bash
python lab/mcp-matrix/tools/substrate_auditor.py <path-to-config-or-transcript>
python lab/mcp-matrix/tools/substrate_auditor.py client.json --json
make audit
make remediation-demo
```

Exit code: `1` when a high-risk (inline-XML dispatch) substrate is detected,
`0` for typed/low-risk or unknown, `2` on a missing or unreadable file (binary,
not UTF-8, a directory). With `--strict`, an
unknown substrate also exits `1`; use that mode if you gate a CI step on it,
because the default lets unreviewed clients through.

Output fields: `substrate` (`inline-xml-dispatch` | `typed-toolcall-api` |
`unknown`), `risk`, `rationale`, `recommendation`, `citation`.

## Expected output

Risky inline-XML sample:

```text
substrate : inline-xml-dispatch
risk      : high
why       : client identified as 'cline' (describes text-based tool calls; ...)
recommend : Prefer a typed tool-use API substrate ...
```

Typed tool-call sample:

```text
substrate : typed-toolcall-api
risk      : low
why       : explicit dispatch field 'toolDispatch'='structured'
recommend : Typed tool-use API substrate detected ...
```

JSON mode is intended for CI:

```bash
python lab/mcp-matrix/tools/substrate_auditor.py lab/mcp-matrix/tools/samples/cline-sample.json --json
```

## What it checks

- **Config:** an explicit dispatch field at any nesting depth wins, and an
  inline-XML field wins over a typed one. An inline-XML value counts under any
  key containing `dispatch` or `parser`, under `substrate`, or under a call
  format name such as `toolCallFormat`. A field that names tool dispatch
  (`dispatchMode`, `toolCallParser`, `toolCallFormat`) but has a value the script
  cannot classify, such as `reads model text` or `json tool calls`, rules out
  low. Lookalikes such as `eventDispatcher` or `toolCallDisplayMode`, and a bare
  `parser` inside a server entry, do not. A typed value
  counts only under `toolParser`, `tool_parser`, `toolDispatch`,
  `tool_dispatch`, `parser`, `dispatch` or `substrate`, so `"logParser": "api"`
  does not lower the verdict. A typed
  value must consist only of words such as `typed`, `structured`, `native`,
  `tool`, `call`, `function` and `api`: `native_api` counts, `therapist` and
  `not structured, reads text` do not. Otherwise the
  client identity is matched against the
  client registry (Cline = inline-xml, per the writeup; Kilo Code = typed, from
  the source audit in Addendum A; Continue.dev = typed, from a comparison in
  Addendum A that did not inspect its source, so confirm it before relying on a
  low verdict). Only the full name `continue.dev` is matched. A typed client
  counts only as the whole value of a top-level `client`, `clientName` or
  `client_name` field; its name in a note, a URL or a server entry is ignored.
  Cline's name anywhere in the file raises the verdict to high. That is the
  cautious reading, not a fact about your install: [Cline 3.35](https://cline.bot/blog/cline-v3-35)
  (2025-10-31) moved newer models to native calls and kept text for the rest.
  If the file does not parse as JSON/JSONC, a client name can raise the
  verdict to high but never lower it to low; the result is `unknown`.
- **Transcript:** structured `tool_calls` objects in assistant messages imply a typed substrate; inline
  tool-dispatch tags in assistant messages (user and tool messages are ignored,
  since tags there are the injected data, not dispatch) with no structured calls imply
  inline-XML. Role names are compared case-insensitively, content may be a
  string or a list of text blocks, and if any non-empty line fails to parse as
  a JSON object the transcript cannot be rated low (it returns `unknown`).
  Messages with no role field are treated as assistant text;
  tool-dispatch tags in assistant content with no structured calls imply
  inline-XML. A transcript showing both is reported as inline-XML because the
  inline path is the exploitable one.

## Limitations (read this)

This is a **heuristic, not a guarantee.**

- It reasons from declarative signals. It cannot prove the absence of an
  inline-XML dispatch path; a config can look typed while the client still
  scans assistant text for tags.
- The client registry is conservative and only contains clients actually
  audited. Unknown clients return `unknown`, which should be treated as
  potentially inline-XML until the dispatch code is inspected.
- Transcript detection depends on the log schema. It recognizes common shapes
  (`tool_calls`, `message.content`); bespoke schemas may return `unknown`.
- Four inline syntaxes are recognized in assistant text: `<name>...</name>`
  tags, `<function=name>...</function>`, a ReAct `Action: <tool>` line followed
  by `Action Input:`, and a JSON object with a tool name key (`name`, `tool`,
  `tool_name`, `function`) and an arguments key (`arguments`, `parameters`,
  `args`, `input`, `tool_input`). The name must be a single identifier-like
  token, so `{"name": "Alice Smith", "input": "..."}` is not a signal. Other
  formats return `unknown`, and a JSON object that uses those keys as plain data
  with a one-word name (`{"name": "demo", "args": "x"}`) is still rated high.

When the verdict matters, confirm against the client's actual tool-dispatch
source code. The tool exists to triage and prioritize that review, not replace it.

## Tests

`make selfcheck` (13 cases plus a missing-file guard), and `tests/test_substrate_auditor.py` (adversarial cases, run with pytest from the repo root). The fuller harness pytest file is in the private repo.

CI / pre-publication gates:

```bash
make selfcheck
make remediation-demo
make verify-public
```

## Why It Is Small

This tool is intentionally small. That is the point: a reader can see the
full security loop without trusting a live model call. The writeup explains the
failure mode, this CLI classifies the risky substrate, `make benchmark` validates
ten preserved fixtures including the H10b-G M1 boundary, and the detection notes
describe how the same chain would be monitored in staging.
