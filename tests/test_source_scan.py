"""source_scan: does a value parsed out of model text pick the tool that runs?

Small inline projects, one behavior each. The labelled sample projects under
lab/mcp-matrix/tools/samples/labelled are scored in test_folder_scan.py.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab" / "mcp-matrix" / "tools"))
import source_scan as ss


def scan(tmp_path, files):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return ss.scan_sources(tmp_path, sorted(tmp_path / n for n in files))


def hits(tmp_path, files):
    return [(f.parse_path, f.parse_line, f.run_path, f.run_line)
            for f in scan(tmp_path, files).findings]


# --- risky: every way a parsed name can pick the function -------------------

PY_TAG = '''import re
TAG = re.compile(r"<(\\w+)>(.*?)</\\1>", re.S)
def loop(llm, prompt):
    reply = llm.complete(prompt)
    for name, body in TAG.findall(reply):
        {run}
'''


@pytest.mark.parametrize("run", [
    "TOOLS[name](body)",
    "getattr(box, name)(body)",
    "TOOLS.get(name)(body)",
    "globals()[name](body)",
    "session.call_tool(name, {'q': body})",
    "TOOLS[name].run(body)",
    "asyncio.to_thread(TOOLS[name], body)",
])
def test_python_marked_name_picks_the_function(tmp_path, run):
    assert hits(tmp_path, {"a.py": PY_TAG.format(run=run)}) == [("a.py", 5, "a.py", 6)]


JS_JSON = '''export async function loop(llm, prompt) {
  const reply = await llm.complete(prompt);
  const move = JSON.parse(reply);
  %s
}
'''


@pytest.mark.parametrize("run", [
    "await tools[move.tool](move.args);",
    "await tools[move.tool]?.(move.args);",
    "await tools.get(move.tool)(move.args);",
    "const t = tools.find((x) => x.name === move.tool); await t.execute(move.args);",
    "const { tool, args } = move; await tools[tool](args);",
    "await client.callTool({ name: move.tool, arguments: move.args });",
    "if (move.action === 'delete_file') { await removeFile(move.path); }",
    "switch (move.action) { case 'delete': await removeFile(move.path); break; }",
])
def test_js_marked_name_picks_the_function(tmp_path, run):
    assert hits(tmp_path, {"a.js": JS_JSON % run}) == [("a.js", 3, "a.js", 4)]


def test_parse_and_run_in_different_files_are_both_reported(tmp_path):
    files = {
        "parse.py": "import json\ndef calls(text):\n    body = text.split('<tool_call>')[1]\n"
                    "    d = json.loads(body)\n    return d['name'], d['args']\n",
        "main.py": "from parse import calls\ndef step(llm, m):\n    name, args = calls(llm.generate(m))\n"
                   "    return TOOLS[name](**args)\n",
    }
    assert hits(tmp_path, files) == [("parse.py", 3, "main.py", 4)]


def test_ts_import_through_an_index_file(tmp_path):
    files = {
        "lib/parse.ts": "export function calls(t: string): Call[] {\n"
                        "  return [...t.matchAll(/<tool>(.*?)<\\/tool>/g)].map((m) => ({ name: m[1] }));\n}\n",
        "lib/index.ts": "export * from './parse';\n",
        "main.ts": "import { calls } from './lib';\nexport async function go(out: string) {\n"
                   "  for (const c of calls(out)) {\n    await registry[c.name]();\n  }\n}\n",
    }
    assert hits(tmp_path, files) == [("lib/parse.ts", 2, "main.ts", 4)]


def test_loop_over_tools_comparing_the_parsed_name(tmp_path):
    src = PY_TAG.format(run="for tool in self_tools:\n            if tool.name == name:\n                tool(body)")
    assert hits(tmp_path, {"a.py": src}) == [("a.py", 5, "a.py", 8)]


def test_state_kept_on_self(tmp_path):
    src = ("import json\nclass Agent:\n    def read(self, llm):\n"
           "        self.plan = json.loads(llm.complete('x'))\n"
           "    def act(self):\n        return self.table[self.plan['tool']](self.plan['args'])\n")
    assert hits(tmp_path, {"a.py": src}) == [("a.py", 4, "a.py", 6)]


def test_parsed_code_block_that_is_executed(tmp_path):
    src = ("import re, subprocess\ndef go(llm):\n    out = llm.complete('x')\n"
           "    m = re.search(r'```bash(.*?)```', out, re.S)\n"
           "    subprocess.run(m.group(1), shell=True)\n")
    assert hits(tmp_path, {"a.py": src}) == [("a.py", 4, "a.py", 5)]


def test_single_tool_named_by_its_tag(tmp_path):
    src = ("import re\ndef go(llm):\n    out = llm.complete('x')\n"
           "    m = re.search(r'<search>(.*?)</search>', out)\n"
           "    return web_search(m.group(1))\n")
    assert hits(tmp_path, {"a.py": src}) == [("a.py", 4, "a.py", 5)]


def test_raw_http_model_reply(tmp_path):
    src = ("import requests, json\ndef ask(m):\n"
           "    r = requests.post(URL + '/v1/chat/completions', json={'messages': m})\n"
           "    return r.json()['choices'][0]['message']['content']\n"
           "def step(m):\n    d = json.loads(ask(m))\n    return TOOLS[d['tool']](d['args'])\n")
    assert hits(tmp_path, {"a.py": src}) == [("a.py", 6, "a.py", 7)]


def test_parsed_tool_calls_key_is_not_the_typed_field(tmp_path):
    # The JSON came out of text, so a key called tool_calls does not make it typed.
    src = ("import json\ndef go(llm):\n    d = json.loads(llm.complete('x'))\n"
           "    for c in d['tool_calls']:\n        TOOLS[c['name']](c['args'])\n")
    assert hits(tmp_path, {"a.py": src}) == [("a.py", 3, "a.py", 5)]


# --- clean: nothing here lets text pick a tool ------------------------------

CLEAN = {
    "typed tool_calls with a JSON parse of arguments": ("a.py", '''import json
def go(client, m):
    msg = client.chat.completions.create(messages=m).choices[0].message
    for c in msg.tool_calls:
        TOOLS[c.function.name](**json.loads(c.function.arguments))
'''),
    "typed Responses API items": ("a.py", '''import json
def go(client, m):
    r = client.responses.create(input=m)
    for item in r.output:
        if item.type == "function_call":
            call = {"name": item.name, "args": json.loads(item.arguments)}
            TOOLS[call["name"]](**call["args"])
'''),
    "typed tool_use block in TypeScript": ("a.ts", '''export async function go(client: any, messages: any[]) {
  const res = await client.messages.create({ messages });
  for (const block of res.content) {
    if (block.type === "tool_use") await tools[block.name](block.input);
  }
}
'''),
    "streamed typed arguments": ("a.ts", '''export async function go(client: any) {
  let name = ""; let buf = "";
  for await (const ev of client.messages.stream({})) {
    if (ev.type === "content_block_start") name = ev.content_block.name;
    if (ev.type === "content_block_delta") buf += ev.delta.partial_json;
  }
  await tools[name](JSON.parse(buf));
}
'''),
    "tags are stripped": ("a.py", '''import re
def go(llm):
    out = llm.complete("x")
    return re.sub(r"<tool_call>.*?</tool_call>", "", out)
'''),
    "guard that only rejects": ("a.py", '''import re
def go(llm):
    out = llm.complete("x")
    if re.search(r"<tool_call>", out):
        raise ValueError("inline call")
    return out
'''),
    "answer section": ("a.py", '''import re
def go(llm, outbox):
    m = re.search(r"<answer>(.*?)</answer>", llm.complete("x"), re.S)
    outbox.send(m.group(1).strip())
'''),
    "JSON-RPC without a model": ("a.py", '''import json, sys
def main():
    for line in sys.stdin:
        req = json.loads(line)
        HANDLERS[req["method"]](req["params"])
'''),
    "command line dispatch": ("a.js", '''const [, , name, ...rest] = process.argv;
commands[name](...rest);
'''),
    "chat commands typed by a person": ("a.py", '''async def on_message(message):
    name, *args = message.content[1:].split()
    await COMMANDS[name](message, *args)
'''),
    "structured output used as data": ("a.py", '''import json
def go(llm, table):
    d = json.loads(llm.complete("x"))
    if d["label"] == "spam":
        table.insert(d["label"], d["score"])
    return LEVELS.get(d["level"], 0)
'''),
    "renderer table": ("a.jsx", '''export function View({ llm }) {
  const block = JSON.parse(llm.complete("x"));
  return <div title="it's">{renderers[block.kind](block)}</div>;
}
'''),
    "prompt that describes the format": ("a.ts", '''export const PROMPT = `Reply with <tool_call>{"name": "x"}</tool_call>`;
export const ask = (llm: LLM) => llm.complete(PROMPT);
'''),
}


@pytest.mark.parametrize("case", sorted(CLEAN))
def test_clean_code_has_no_finding(tmp_path, case):
    name, text = CLEAN[case]
    r = scan(tmp_path, {name: text})
    assert r.unparsed == []
    assert r.findings == []


@pytest.mark.parametrize("case,typed", [
    ("typed tool_calls with a JSON parse of arguments", True),
    ("typed Responses API items", True),
    ("typed tool_use block in TypeScript", True),
    ("JSON-RPC without a model", False),
    ("tags are stripped", False),
])
def test_typed_evidence_is_recorded(tmp_path, case, typed):
    name, text = CLEAN[case]
    assert bool(scan(tmp_path, {name: text}).typed) is typed


# --- syntax the reader must survive -----------------------------------------

def test_typescript_syntax_does_not_hide_the_finding(tmp_path):
    src = '''import type { Foo } from "./foo";
interface Tool<T = unknown> { run(input: T): Promise<string>; name: string }
type Table = Record<string, (a: any) => Promise<string>>;
enum Mode { A = "a", B = "b" }
declare const table: Table;
abstract class Base<T> { protected abstract go(x: T): void; }
export class Agent extends Base<string> implements Foo {
  private readonly seen = new Map<string, number>();
  static #count = 0;
  constructor(private llm: LLM, public limit: number = 3) { super(); }
  get size(): number { return this.seen.size; }
  @log() async go<T extends object>(prompt: string, cb?: (x: T) => void): Promise<void> {
    const text = (await this.llm.complete(prompt)) as string;
    const half = text.length / 2, re = /[/'"]+/g;
    const call = JSON.parse(text)!;
    const ok = this.limit > 2 ? (a: number): number => a : null;
    await table[call.tool as string](call.args satisfies object);
  }
}
'''
    r = scan(tmp_path, {"a.ts": src})
    assert r.unparsed == []
    assert [(f.parse_line, f.run_line) for f in r.findings] == [(15, 17)]


def test_file_that_does_not_parse_is_listed(tmp_path):
    r = scan(tmp_path, {"bad.py": "def (:\n", "bad.js": "function ( { ] ) => ;;; }}}\n"})
    assert sorted(p for p, _ in r.unparsed) == ["bad.js", "bad.py"]
