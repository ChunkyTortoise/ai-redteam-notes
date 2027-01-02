# substrate_auditor

A defensive companion to the substrate-vs-policy research. It turns the finding
into a usable check: given an MCP client config (JSON / JSONC) or a captured
transcript (JSONL), it classifies the tool-dispatch substrate and recommends a
mitigation.

It mostly matches keywords. It does not read the client's code, so a high result or
an `unknown` means read that code yourself.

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
python3 lab/mcp-matrix/tools/substrate_auditor.py <path-to-config-or-transcript>
python3 lab/mcp-matrix/tools/substrate_auditor.py client.json --json
make audit
make remediation-demo
```

Exit code: `1` when a high-risk (inline-XML dispatch) substrate is detected,
`0` for low-risk or unknown, `2` on a missing or unreadable file (binary,
not UTF-8, a directory). With `--strict`, an
unknown substrate also exits `1`. A config is only ever `high` or `unknown`, so
`--strict` fails every config: use it on transcripts, or to force a manual review
of each client. Without it, unreviewed clients pass.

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

Config that says it is typed:

```text
substrate : unknown
risk      : unknown
why       : config has a dispatch field 'toolDispatch' not read as inline-XML; that is not proof ...
recommend : Substrate could not be determined from declarative signals. ...
```

JSON mode is intended for CI:

```bash
python3 lab/mcp-matrix/tools/substrate_auditor.py lab/mcp-matrix/tools/samples/cline-sample.json --json
```

## What it checks

- **Config:** rated `high` or `unknown`, never `low`. Field names are not
  standardised, so a config cannot show that a client never reads tool calls from
  text. Two things raise it to high:
  - An inline-XML value (`xml`, `inline`, `tag`) at any depth, in a key containing
    `dispatch` or `parser`, in a tool parsing name such as `toolCallParsing`, in
    `substrate`, or in a call format name such as
    `toolCallFormat`. Looser names such as `toolProtocol` or `toolCallStyle` need
    the word `xml`. A list counts only under a name that means tool dispatch, so
    `"parsers": ["html", "xml"]` in a server entry does not.
  - Cline's name anywhere in the file. That is the cautious reading, not a fact
    about your install: [Cline 3.35](https://cline.bot/blog/cline-v3-35)
    (2025-10-31) moved newer models to native calls and kept text for the rest.

  Otherwise the result is `unknown`, and the reason names the first tool dispatch field
  (never its value, which could be a secret) and a top-level `client`, `clientName` or `client_name`
  that Addendum A lists as typed (Kilo Code, from a source audit; Continue.dev,
  from a comparison that did not inspect its source). If the file does not parse,
  only Cline's name is looked for. A `.jsonl` file, or a file with one JSON
  document per line, is read as a transcript.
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
- Loose matching can rate a harmless config high, for example a server's own
  `"parser": "xml"`.
- Transcript detection depends on the log schema. It recognizes common shapes
  (`tool_calls`, `message.content`); bespoke schemas may return `unknown`.
- Four inline syntaxes are recognized in assistant text: `<name>...</name>`
  tags, `<function=name>...</function>`, a ReAct `Action: <tool>` line followed
  by `Action Input:`, and a JSON object with a tool name key (`name`, `tool`,
  `tool_name`, `function`) and an arguments key (`arguments`, `parameters`,
  `args`, `input`, `tool_input`). The name must be a single identifier-like
  token, so `{"name": "Alice Smith", "input": "..."}` is not a signal. Other
  formats return `unknown` on their own, but beside structured calls most of them
  are not noticed and the transcript is rated `low`. A JSON object that uses those keys as plain data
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
failure mode, this CLI classifies the risky substrate, `make benchmark` checks
ten recorded verdicts for consistency (two are marked not valid), and the detection notes
describe how the same chain would be monitored in staging.
