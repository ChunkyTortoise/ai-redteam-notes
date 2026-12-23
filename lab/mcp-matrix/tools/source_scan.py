"""Does a value parsed out of model text pick the tool that runs?

That is the inline-dispatch path from the substrate-vs-policy writeup: a client
reads a tool call out of free text (tags, `Action:` lines, a JSON object) and
runs whatever it names, so text copied from an untrusted page can become a call.
A client that reads structured `tool_calls` does not have that path.

How it works. source_ir.py turns every file into one small tree. This module
then gives values labels and follows them through assignments, loops, returns
and calls between files until nothing changes:

    T   text a model wrote
    M   a value parsed out of model text, or out of any text by a pattern that
        looks like a tool call. Remembers the line of the parse.
    F   a function looked up with an M value

A finding is a place where an M value picks what runs: calling an F value,
`call_tool(M, ...)`, running M as code, or a branch on a tool-like M value.
Names carry part of the evidence (`llm.complete`, `Action:`, `TOOLS`), so code
with unusual names can be missed. README.md lists the measured misses.

Standard library only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from source_ir import (Assign, Attr, Block, Call, Class, Cmp, For, Func, If, IfExp,
                       Import, Index, Lit, Many, Name, Obj, Slice, SourceError, Switch,
                       read_javascript, read_python)

PY_SUFFIXES = (".py",)
JS_SUFFIXES = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
SUFFIXES = PY_SUFFIXES + JS_SUFFIXES

NONE = frozenset()
# Labels kept per value and kind. Large projects would otherwise carry thousands.
CAPS = {"T": 1, "M": 8, "F": 8, "I": 8, "C": 8, "N": 8, "fn": 40}
MAX_ROUNDS = 40
MAX_CONTEXTS = 16       # copies of one function told apart by call site; later calls share


@dataclass(frozen=True)
class Origin:
    path: str
    line: int
    tool: bool                         # parsed by a pattern that looks like a tool call
    words: tuple = ()                  # names inside that pattern


@dataclass(frozen=True)
class Finding:
    parse_path: str
    parse_line: int
    run_path: str
    run_line: int
    why: str


@dataclass
class Result:
    findings: list = field(default_factory=list)
    typed: list = field(default_factory=list)       # "path:line" of structured tool-call reads
    unparsed: list = field(default_factory=list)    # (path, reason)


# --- names that carry evidence ----------------------------------------------

def _words(name: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name or "")]


def _rx(p):
    return re.compile(p, re.I | re.X)


# A string or regex that describes a tool call. Regex syntax is removed first.
_STRONG = _rx(r"""
    [<\[{|] \s* [|/]? \s* (?:\w+:)? (?: (?:tool|function|action|command|skill|plugin|api)
        [\s_-]? (?:calls?|use|code|request|name|input|invocation|exec)? | invoke | call | cmd | execute | exec) s?
        (?= [\s>|\]:=/}] | $ )
  | \b function \s* = | \b action [\s_]* input \b
  | " (?:tool|tool_name|tool_call|action|function_call) " \s* :
  | ``` \s* (?:tool|action|function|command) """)
_WEAK = _rx(r"""
    \b (?:action|tool|function|command|call|invoke|skill|cmd|run|use) (?:[ _]?(?:name|call|args))? \s* [:=(\[]
  | ^ \W* (?:call|tool|invoke|run|exec|execute|use|cmd|command|action) \s """)
_REGEX_NOISE = re.compile(r"\\[bBAZz]|\\[sSwWdDnrt][*+?]*|\(\?P?<(?=[A-Za-z])|\(\?[:=!]|\[\^[^\]]*\][*+]?|[\\()?*+^$]")

_MODEL_CALL = re.compile(r"^(a|call|ask|query|run|get)?_?(complete|completion|completions|generate|generate_?content|"
                         r"generate_?text|chat|predict|infer|stream_?text|create_?completion|"
                         r"create_?chat_?completion|generate_?response|chat_?completion)(_?(stream|async|sync))?$", re.I)
_MODEL_WORD = {"llm", "gpt", "claude", "openai", "anthropic", "gemini", "ollama", "mistral", "llama", "lm"}
_MODEL_BASE = _MODEL_WORD | {"model", "completions", "chat"}
_MODEL_VERB = {"ask", "call", "query", "invoke", "run", "send", "prompt", "create", "ainvoke", "stream",
               "respond", "reply", "request", "message", "completion", "sample", "answer", "converse"}
_MODEL_URL = re.compile(r"/chat/completions|/v1/(?:messages|completions|responses)|/api/(?:generate|chat)\b|"
                        r":?generateContent|/completions?\b")
_TEXT_TAIL = {"completion", "completions", "output", "response", "reply", "text", "message", "answer",
              "content", "generation", "raw", "result"}
_WEAK_TEXT = {"reply", "raw_reply", "response", "output", "raw_output", "response_text", "reply_text",
              "output_text", "answer", "responsetext", "replytext", "outputtext", "rawreply", "rawoutput",
              "raw_response", "rawresponse"}
_EVIDENCE = _rx(r"(?<![a-z])(?:llm|openai|anthropic|claude|gpt|gemini|ollama|mistral|assistant|chatbot|"
                r"system_?prompt|chat[ ._]?completions?|/completions?|(?:language|scripted|chat)[ _]?model|model\.)")
_ASKED_WITH = {"prompt", "prompts", "messages", "conversation", "history"}     # arguments of a model call
_REPLY_KEYS = {"output_text", "generated_text", "outputText", "generatedText"}
_REPLY_LISTS = {"choices", "candidates"}           # everyday words: need `[0]`, or a file about a model

# Structured fields. Reading these is the safe path, and so is parsing their arguments.
_TYPED_KEYS = {"tool_calls", "toolCalls", "function_call", "functionCall", "tool_use", "toolUse",
               "tool_uses", "toolUses", "functionCalls", "function_calls", "toolInvocations"}
_TYPED_ARGS = {"arguments", "input", "args", "partial_json", "partialJson", "tool_input", "toolInput",
               "argumentsDelta", "arguments_delta"}
_TYPED_LITERALS = {"tool_use", "function_call", "tool_call", "tool-call", "toolUse", "functionCall"}
_NOT_TEXT = {"stop_reason", "finish_reason", "usage", "role", "stopReason", "finishReason", "status", "headers",
             "status_code", "ok"}

_REGEX_METHODS = {"search", "match", "fullmatch", "findall", "finditer", "exec", "matchAll", "scan"}
_TEXT_METHODS = {"split", "rsplit", "partition", "rpartition", "splitlines", "find", "rfind", "index",
                 "indexOf", "lastIndexOf", "slice", "substring", "substr", "removeprefix", "match",
                 "matchAll", "search"}
_REPLACE = {"sub", "subn", "replace", "replaceAll"}
_PARSE = re.compile(r"^(safe_?)?(loads?|load_all|parse\w*|\w*_parse|decode|raw_?decode|from_?string|fromstring|"
                    r"\w*validate_json|literal_eval|BeautifulSoup|XML|jsonrepair|repair_json|"
                    r"(extract|find|read|scan|tokenize|get)_?\w*(call|tool|action|json|tag|block|command)s?\w*)$", re.I)
_REGEX_NAME = re.compile(r"(?:_re|re|regex|regexp|pattern|rx)s?$|^(?:RE|PATTERN)|(?<=[a-z])R[eE]$", re.I)
_MUTATORS = {"append", "push", "add", "extend", "insert", "unshift", "put", "set", "update", "setdefault",
             "enqueue", "appendleft", "push_back", "put_nowait"}
_LOOKUP = re.compile(r"^(get|pop|at|look_?up|resolve|find|fetch|select|by_?name|__getitem__)"
                     r"(_?(tool|handler|function|func|action|command|skill|plugin|method|operation|by_?name|executor)"
                     r"(_?by_?name)?)?$", re.I)
_CALL_TOOL = re.compile(r"^(a?call|execute|run|invoke|dispatch|use|perform|handle|exec|trigger|process)_?"
                        r"(mcp_?)?(tool|function|func|action|command|skill|plugin|operation|capability)s?"
                        r"(_?(call|use|by_?name|async|request))?$", re.I)
_INVOKE = {"run", "arun", "_run", "execute", "aexecute", "call", "acall", "invoke", "ainvoke", "handler", "handle",
           "func", "fn", "function", "callback", "action", "apply", "forward", "impl", "implementation", "perform",
           "__call__", "coroutine", "exec", "dispatch", "use", "callable", "target", "entrypoint", "start",
           "method", "command", "do", "process", "trigger"}
_NAMED_RUN = {"run", "execute", "invoke", "dispatch", "call", "perform", "emit", "handle", "trigger", "use", "send",
              "exec", "start"}
_RUNNERS = {"to_thread", "submit", "run_in_executor", "partial", "wait_for", "run_sync", "create_task", "Thread",
            "Process", "apply", "call", "maybe_await", "run_in_threadpool", "apply_async", "spawn", "start_soon"}
_CODE_NAMES = {"eval", "exec", "execSync", "execAsync", "execFile", "execFileSync", "spawn", "spawnSync", "execa",
               "Function", "execaCommand", "runInNewContext", "runInContext", "runInThisContext"}
_CODE_CHAINS = _rx(r"^(os\.(system|popen|exec\w*)|subprocess\.\w+|asyncio\.create_subprocess_\w+|"
                   r"(child_process|cp|vm|childProcess)\.\w+|importlib\.import_module|runpy\.\w+)$")
_CODE_METHODS = _rx(r"^(run|execute|exec|eval)_?(shell|bash|code|python|script|sql|cell|js|javascript|cmd)s?$|"
                    r"^(shell|bash|sh)$")
_HTTP = {"get", "post", "put", "request", "fetch", "axios", "patch", "urlopen"}
_TOOL_URL = re.compile(r"/(tools?|actions?|functions?|skills?|commands?)/", re.I)

_TOOL_KEYS = {"tool", "toolname", "action", "actionname", "actiontype", "command", "cmd", "function", "func", "fn",
              "functionname", "method", "op", "operation", "call", "skill", "plugin", "verb", "act", "toolid",
              "tooluse", "commandname", "opname", "capability"}
_WEAK_KEYS = {"name", "type", "kind", "step", "intent", "next", "id", "key", "tag"}
_VERBS = {"search", "fetch", "read", "write", "run", "execute", "exec", "delete", "remove", "send", "browse", "open",
          "create", "calculate", "calc", "lookup", "query", "list", "update", "edit", "append", "shell", "bash",
          "python", "sql", "http", "move", "copy", "click", "navigate", "download", "upload", "schedule", "book",
          "refund", "cancel", "transfer", "deploy", "restart", "remember", "recall", "notify", "email", "mail",
          "web", "weather", "terminal", "patch", "insert", "drop", "close", "add", "set", "get", "save", "load",
          "post", "put", "play", "stop", "start", "turn", "buy", "order", "pay", "charge", "retrieve", "crawl"}
# Tables of functions that show or check data. Picking one of these is not a tool call.
_DISPLAY = {"render", "renderer", "renderers", "format", "formatter", "formatters", "template", "templates",
            "component", "components", "style", "styles", "widget", "widgets", "view", "views", "icon", "icons",
            "color", "colors", "label", "labels", "theme", "formats", "validator", "validators", "parser",
            "parsers", "schema", "schemas", "serializer", "serializers"}
_NO_EFFECT = {"append", "push", "log", "print", "info", "warn", "warning", "error", "debug", "exception", "len", "str",
              "int", "float", "format", "strip", "trim", "join", "split", "lower", "upper", "toLowerCase",
              "toUpperCase", "dumps", "stringify", "loads", "parse", "get", "items", "keys", "values", "extend", "add",
              "bool", "list", "dict", "tuple", "sorted", "min", "max", "sum", "round", "Number", "String", "Boolean",
              "isinstance", "slice", "replace", "sub", "startswith", "startsWith", "includes", "map", "filter", "test",
              "match", "search", "group", "Error", "ValueError", "increment", "set", "has", "pop", "copy", "concat",
              "resolve", "json", "observe", "count", "strftime", "isoformat", "toISOString", "now"}
_DROP_ARGS = {"len", "print", "isinstance", "bool", "int", "float", "type", "hash", "id", "sum", "Number", "parseInt",
              "parseFloat", "Boolean", "input", "open", "fetch", "hasattr", "callable", "any", "all", "range",
              "setTimeout", "setInterval", "min", "max", "round", "abs"}
_SPREAD_ROOTS = {"Object", "Array", "Promise", "itertools", "copy", "asyncio", "_", "re", "json", "JSON", "collections",
                 "functools", "types", "dataclasses", "anyio"}
_COMMON_METHODS = _MUTATORS | _TEXT_METHODS | _REGEX_METHODS | _REPLACE | _NO_EFFECT | {
    "read", "write", "close", "open", "next", "then", "catch", "forEach", "reduce", "some", "every", "sort", "delete",
    "clear", "save", "load", "start", "stop", "create", "encode", "decode", "strip", "remove", "build", "init"}
_FIND_CALLBACK = {"find", "filter", "findLast", "first", "detect"}


def _plain(pattern: str) -> str:
    return _REGEX_NOISE.sub(" ", pattern.replace("\\n", "\n").replace("(?:", " "))


def _looks_like_tool_call(literal: str, model_text: bool) -> bool:
    if len(literal) > 400:
        return False
    squeezed = _REGEX_NOISE.sub("", literal)
    return any(_STRONG.search(t) or (model_text and _WEAK.search(t)) for t in (squeezed, _plain(literal)))


def _named_model_text(name: str) -> bool:
    """llm_output, modelReply, assistant_text: a name that says a model wrote it."""
    w = _words(name)
    if not w or name.isupper() and len(w) == 1:
        return False
    if w == ["completion"]:
        return True
    if len(w) < 2 or w[-1] not in _TEXT_TAIL:
        return False
    return bool(set(w[:-1]) & (_MODEL_WORD | {"assistant", "completion", "model", "ai"}))


# --- project structure ------------------------------------------------------

class Scope:
    __slots__ = ("vars", "lits", "parent", "module", "cls", "together", "func")

    def __init__(self, module, parent=None, cls=None, func=None):
        self.vars, self.lits, self.together = {}, {}, {}
        self.module, self.parent, self.cls, self.func = module, parent, cls, func

    def home(self, name):
        s = self
        while s is not None:
            if name in s.vars:
                return s
            s = s.parent
        return None


class Module:
    def __init__(self, path, rel, tree, text):
        self.path, self.rel, self.lang, self.body = path, rel, tree.lang, tree.body
        self.serial = 0
        self.scope = Scope(self)
        self.imports, self.stars = {}, []
        self.funcs = []
        self.stem = path.with_suffix("").as_posix()
        self.evidence = bool(_EVIDENCE.search(text))


class FuncInfo:
    def __init__(self, node, scope, cls):
        self.node, self.scope, self.cls = node, scope, cls
        self.ret, self.called = NONE, False
        self.contexts = {}                 # copies of this function, by caller
        self.rel, self.serial = "", node.line


class ClassInfo:
    def __init__(self, node, module, scope):
        self.node, self.module, self.scope = node, module, scope
        self.attrs, self.lits, self.methods = {}, {}, {}
        self.rel, self.serial = module.rel, node.line


def _chain(e) -> list[str]:
    out = []
    while True:
        if isinstance(e, Attr):
            out.append(e.name)
            e = e.base
        elif isinstance(e, Index):
            if isinstance(e.key, Lit) and e.key.value:
                out.append(e.key.value)
            e = e.base
        elif isinstance(e, Call):
            e = e.func
        elif isinstance(e, Name):
            out.append(e.id)
            return out[::-1]
        else:
            return out[::-1]


def _root(e):
    while isinstance(e, (Attr, Index, Slice, Call)):
        e = e.func if isinstance(e, Call) else e.base
    return e.id if isinstance(e, Name) else None


def _key_name(e) -> str:
    """The field or variable a value was read from: move.action, d["tool"], d.get("tool")."""
    while isinstance(e, Call) and isinstance(e.func, Attr):
        if e.args and isinstance(e.args[0], Lit) and e.args[0].value and e.func.name in ("get", "pop"):
            return e.args[0].value
        e = e.func.base
    if isinstance(e, Index) and isinstance(e.key, Lit) and e.key.value:
        return e.key.value
    return e.name if isinstance(e, Attr) else e.id if isinstance(e, Name) else ""


def _walk(node):
    """Every node below `node`, without entering nested functions."""
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, (list, tuple)):
            stack.extend(reversed(n))
        elif hasattr(n, "__dataclass_fields__"):
            yield n
            if not isinstance(n, (Func, Class)) or n is node:
                stack.extend(reversed([getattr(n, f) for f in n.__dataclass_fields__]))


def _param_names(node):
    return [n.id for p in node.params for n in _walk(p.target) if isinstance(n, Name)]


def _order(lab):
    x = lab[1] if len(lab) > 1 else None
    where = (not x.tool, x.path, x.line, x.words) if isinstance(x, Origin) else (False, x.rel, x.serial, ()) if x else ()
    return lab[0], where, (lab[2] or "") if len(lab) > 2 else ""


def _merge(old, new):
    """old | new, with at most CAPS labels of each kind. Never drops an old label."""
    both = old | new
    if len(both) <= 8:
        return both
    out, count = set(old), {}
    for lab in old:
        count[lab[0]] = count.get(lab[0], 0) + 1
    for lab in sorted(new - old, key=_order):
        if count.get(lab[0], 0) < CAPS[lab[0]]:
            count[lab[0]] = count.get(lab[0], 0) + 1
            out.add(lab)
    return frozenset(out)


class Scanner:
    def __init__(self, root: Path, files):
        self.result = Result()
        self.modules = []
        self.func_of, self.class_of, self.by_method = {}, {}, {}
        self.dirty, self.current = {}, None      # units to run: a module body or a function
        self.readers = {}                  # (table, key) -> units that read it
        self.targets = {}
        self.seeded = False                # has any T or M label been created?
        self.runs, self.typed = {}, set()
        for path in files:
            rel = Path(path).relative_to(root).as_posix()
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
                tree = (read_python(text) if path.suffix in PY_SUFFIXES
                        else read_javascript(text, path.suffix))
            except (OSError, ValueError, SyntaxError, SourceError, RecursionError, MemoryError) as e:
                self.result.unparsed.append((rel, f"could not be read as source: {type(e).__name__}"))
                continue
            if tree.errors:
                self.result.unparsed.append((rel, f"{len(tree.errors)} statement(s) could not be read, first: {tree.errors[0]}"))
            self.modules.append(Module(Path(path), rel, tree, text))
        self.root = root
        self.by_path = {m.path: m for m in self.modules}

    def run(self) -> Result:
        for m in self.modules:
            self.guard(m, lambda m=m: self.declare(m.body, m.scope))
        self.dirty = dict.fromkeys(u for m in self.modules for u in (m, *m.funcs))
        self.settle()
        for m in self.modules:
            for f in m.funcs:
                self.weak_params(f)
        self.settle()
        self.result.findings = [Finding(o.path, o.line, path, line, why)
                                for (path, line), (o, why) in sorted(self.runs.items())]
        self.result.typed = [f"{p}:{n}" for p, n in sorted(self.typed)]
        return self.result

    def settle(self):
        """Run every unit whose inputs changed, until none is left."""
        for n in range(MAX_ROUNDS):
            batch, self.dirty = self.dirty, {}
            # Labels start from names and literals, which two rounds have all seen.
            if not batch or (n >= 2 and not self.seeded):
                self.dirty = {}
                return
            for unit in batch:
                self.dirty.pop(unit, None)
                self.current = unit
                if isinstance(unit, Module):
                    self.guard(unit, lambda: self.block(unit.body, unit.scope))
                else:
                    self.guard(unit.scope.module, lambda: self.function_body(unit))
        self.result.unparsed.append((".", f"value tracking did not settle in {MAX_ROUNDS} rounds"))

    def weak_params(self, f):
        """`reply` in a function nobody here calls, in a file about a model, is model text."""
        for p in f.node.params:
            if p.name and not f.called and f.scope.module.evidence and p.name.lower() in _WEAK_TEXT:
                self.put(f.scope.vars, p.name, frozenset([("T",)]))

    def read(self, table, key):
        self.readers.setdefault((id(table), key), {})[self.current] = True
        return table.get(key, NONE)

    def guard(self, module, work):
        try:
            work()
        except RecursionError:
            entry = (module.rel, "nested too deeply to follow")
            if entry not in self.result.unparsed:
                self.result.unparsed.append(entry)

    # -- declarations --------------------------------------------------------

    def declare(self, body, scope, cls=None):
        for s in body:
            if isinstance(s, Func):
                self.add_func(s, scope, cls)
            elif isinstance(s, Class):
                self.add_class(s, scope)
            elif isinstance(s, Import):
                self.add_import(s, scope.module)
            elif isinstance(s, (If, For, Block, Switch)):
                groups = [getattr(s, "body", []), getattr(s, "orelse", [])]
                groups += [b for _, b in getattr(s, "cases", [])]
                for g in groups:
                    self.declare(g, scope, cls)

    def add_func(self, node, scope, cls=None):
        if (node, scope) in self.func_of:
            return self.func_of[node, scope]
        info = FuncInfo(node, None, cls)
        info.rel, info.serial = scope.module.rel, len(scope.module.funcs)
        info.scope = Scope(scope.module, scope, cls or scope.cls, info)
        self.func_of[node, scope] = info
        scope.module.funcs.append(info)
        label = frozenset([("fn", info, None)])
        if cls is not None:
            cls.methods[node.name] = info
            known = self.by_method.setdefault(node.name, [])
            if all(f.node is not node for f in known):
                known.append(info)
        elif node.name and not node.name.startswith("<"):
            scope.vars[node.name] = scope.vars.get(node.name, NONE) | label
        self.open_body(info)
        return info

    def open_body(self, info):
        """Make the parameters and nested functions of `info` known, and queue its body."""
        self.dirty[info] = None
        for name in _param_names(info.node):
            info.scope.vars.setdefault(name, NONE)
        self.declare(info.node.body, info.scope)

    def add_class(self, node, scope):
        if (node, scope) in self.class_of:
            return self.class_of[node, scope]
        info = ClassInfo(node, scope.module, Scope(scope.module, scope))
        info.scope.cls = info
        self.class_of[node, scope] = info
        if node.name:
            scope.vars[node.name] = frozenset([("C", info)])
        self.declare(node.body, info.scope, info)
        return info

    def add_import(self, s, module):
        if s.local == "*" or s.name == "*":
            module.stars.append(s)
        else:
            module.imports[s.local] = s

    def target_module(self, module, name):
        """The scanned file an import points at, if it is part of the project."""
        key = (module, name)
        if key not in self.targets:
            self.targets[key] = self.find_module(module, name)
        return self.targets[key]

    def find_module(self, module, name):
        if module.lang == "js":
            if name.startswith("."):
                base = (module.path.parent / name)
            else:
                base = None
                tail = re.sub(r"^[@~]/|^src/", "", name)
                if tail == name:
                    return None
                for m in self.modules:
                    if m.stem.endswith(("/" + tail, "/" + tail + "/index")):
                        return m
            if base is None:
                return None
            base = Path(re.sub(r"/\./", "/", _normal(base)))
            stem = base.with_suffix("") if base.suffix in JS_SUFFIXES else base
            for cand in [base] + [Path(f"{stem}{x}") for x in JS_SUFFIXES] + [base / f"index{x}" for x in JS_SUFFIXES]:
                if cand in self.by_path:
                    return self.by_path[cand]
            return None
        dots = len(name) - len(name.lstrip("."))
        parts = [p for p in name.lstrip(".").split(".") if p]
        if dots:
            folder = module.path.parent
            for _ in range(dots - 1):
                folder = folder.parent
            for cand in (folder.joinpath(*parts).with_suffix(".py") if parts else folder / "__init__.py",
                         folder.joinpath(*parts) / "__init__.py"):
                if cand in self.by_path:
                    return self.by_path[cand]
            return None
        if not parts:
            return None
        tail = "/" + "/".join(parts)
        near = sorted((m for m in self.modules
                       if m.lang == "py" and m.stem.endswith((tail, tail + "/__init__"))), key=lambda m: (m.path.parent != module.path.parent, len(m.rel)))
        return near[0] if near else None

    def exported(self, module, name, depth=0):
        """(labels, literals) of a name another file imports from `module`."""
        if depth > 5:
            return NONE, NONE
        scope = module.scope
        if name in scope.vars:
            return self.read(scope.vars, name), self.read(scope.lits, name)
        if name in module.imports:
            return self.imported(module.imports[name], module, depth + 1)
        for s in module.stars:
            t = self.target_module(module, s.module)
            if t is not None and t is not module:
                got = self.exported(t, name, depth + 1)
                if got != (NONE, NONE):
                    return got
        if name == "default" and "exports" in scope.vars:
            return self.read(scope.vars, "exports"), NONE
        self.read(scope.vars, name)
        return self.fields(self.read(scope.vars, "exports"), name), NONE

    def imported(self, s, module, depth=0):
        t = self.target_module(module, s.module)
        if t is None and s.name and module.lang == "py":     # from pkg import module
            t = self.target_module(module, s.module.rstrip(".") + "." + s.name
                                   if s.module.strip(".") else s.module + s.name)
            return (frozenset([("N", t)]), NONE) if t else (NONE, NONE)
        if t is None:
            return NONE, NONE
        if s.name is None:
            return frozenset([("N", t)]), NONE
        got = self.exported(t, s.name, depth)
        if got == (NONE, NONE) and module.lang == "py":
            sub = self.target_module(module, s.module + ("" if s.module.endswith(".") else ".") + s.name)
            if sub:
                return frozenset([("N", sub)]), NONE
        return got

    # -- storing values ------------------------------------------------------

    def put(self, table, key, labels, lits=False):
        old = table.get(key)
        if old is not None and labels <= old:
            return
        table[key] = merged = _merge(old or NONE, labels) if not lits else (old or NONE) | labels
        if merged == old:
            return
        if labels:
            self.dirty.update(self.readers.get((id(table), key), {}))
            self.seeded = self.seeded or not lits and any(lab[0] in "TM" for lab in labels)

    def store_name(self, name, labels, lits, scope, decl):
        home = scope if decl else scope.home(name)
        if home is None or (scope.module.lang == "py" and home is not scope):
            home = scope
        self.put(home.vars, name, labels)
        if lits:
            self.put(home.lits, name, lits, True)

    def bind(self, target, labels, scope, lits=NONE, decl=False):
        if isinstance(target, Name):
            self.store_name(target.id, labels, lits, scope, decl)
        elif isinstance(target, Obj):
            for key, sub in target.pairs:
                self.bind(sub, self.read_field(labels, key, target.line, scope) if key else labels, scope, decl=decl)
        elif isinstance(target, Many):
            names = [t.id for t in target.items if isinstance(t, Name)]
            for n in names:
                scope.together[n] = names
            for sub in target.items:
                self.bind(sub, labels, scope, decl=decl)
        elif isinstance(target, Assign):
            self.bind(target.target, labels, scope, decl=decl)
        elif isinstance(target, (Attr, Index)):
            key = target.name if isinstance(target, Attr) else (
                target.key.value if isinstance(target.key, Lit) else None)
            owner = self.ev(target.base, scope)
            for lab in owner:
                if lab[0] in ("I", "C") and key:
                    self.put(lab[1].attrs, key, labels)
                    if lits:
                        self.put(lab[1].lits, key, lits, True)
            if not any(lab[0] in ("I", "C") for lab in owner):
                if key == "exports" and _root(target) == "module":
                    self.put(scope.module.scope.vars, "exports", labels)
                    return
                self.bind_into(target.base, self.with_field(labels, key), scope)

    def bind_into(self, container, labels, scope):
        """Something was added to a container: the container now holds those labels."""
        if labels:
            if isinstance(container, (Name, Attr, Index)):
                self.bind(container, labels, scope)
            elif isinstance(container, Call):
                self.bind_into(getattr(container.func, "base", None), labels, scope)

    @staticmethod
    def with_field(labels, key):
        if not key:
            return labels
        return frozenset((lab[0], lab[1], key) if lab[0] in ("M", "fn") else lab for lab in labels)

    @staticmethod
    def fields(labels, key):
        out = set()
        for lab in labels:
            if lab[0] == "M" and lab[2] in (None, key):
                out.add(("M", lab[1], None))
            elif lab[0] == "fn" and lab[2] == key:
                out.add(("fn", lab[1], None))
            elif lab[0] in ("T", "F"):
                out.add(lab)
        return frozenset(out)

    # -- reading values ------------------------------------------------------

    def read_field(self, base, key, line, scope):
        out = set(self.fields(base, key))
        parsed = any(lab[0] == "M" for lab in base)
        for lab in base:
            if lab[0] in ("I", "C"):
                out |= self.member(lab[1], key)
            elif lab[0] == "N":
                out |= self.exported(lab[1], key)[0]
        if key in _TYPED_KEYS and not parsed:
            self.typed.add((scope.module.rel, line))
        if key in _TYPED_KEYS | _TYPED_ARGS | _NOT_TEXT:
            out.discard(("T",))
        if key in ("length", "size"):
            return NONE
        if (key in _REPLY_KEYS or key in _REPLY_LISTS and scope.module.evidence) and not parsed:
            out.add(("T",))
        if _named_model_text(key) and not parsed:
            out.add(("T",))
        return frozenset(out)

    def member(self, cls, name, depth=0):
        out = self.read(cls.attrs, name)
        if name in cls.methods:
            return out | {("fn", cls.methods[name], None)}
        if depth < 5:
            for b in cls.node.bases:
                for lab in self.ev(b, cls.scope.parent):
                    if lab[0] == "C" and lab[1] is not cls:
                        out |= self.member(lab[1], name, depth + 1)
        return out

    def ev(self, e, scope) -> frozenset:
        if e is None:
            return NONE
        return getattr(self, "ev_" + type(e).__name__)(e, scope)

    def ev_all(self, items, scope):
        out = NONE
        for x in items:
            out |= self.ev(x, scope)
        return out

    def ev_Lit(self, e, scope):
        if e.value in _TYPED_LITERALS:
            self.typed.add((scope.module.rel, e.line))
        return NONE

    def ev_Name(self, e, scope):
        if e.id in ("this", "self", "cls") and scope.cls and not (
                e.id != "this" and scope.module.lang == "js"):
            return frozenset([("I", scope.cls)])
        home = scope.home(e.id)
        if home is not None:
            out = self.read(home.vars, e.id)
        elif e.id in scope.module.imports:
            out = self.imported(scope.module.imports[e.id], scope.module)[0]
        else:
            out = NONE
            for s in scope.module.stars:
                t = self.target_module(scope.module, s.module)
                if t is not None and e.id in t.scope.vars:
                    out |= self.read(t.scope.vars, e.id)
        if _named_model_text(e.id):
            out |= {("T",)}
        return out

    def ev_Attr(self, e, scope):
        return self.read_field(self.ev(e.base, scope), e.name, e.line, scope)

    def ev_Index(self, e, scope):
        base = self.ev(e.base, scope)
        if isinstance(e.key, Lit):
            if e.key.value is not None:
                return self.read_field(base, e.key.value, e.line, scope)
            if _key_name(e.base) in _REPLY_LISTS and not any(lab[0] == "M" for lab in base):
                base |= {("T",)}
            return frozenset((lab[0], lab[1], None) if lab[0] == "fn" else lab for lab in base)
        return self.look_up(base, self.ev(e.key, scope), e.base)

    def look_up(self, base, key, table):
        """table[key]: a function picked by an M key is an F value."""
        out = {(lab[0], lab[1], None) if lab[0] == "fn" else lab for lab in base}
        if not self.is_display(table):
            out |= {("F", lab[1]) for lab in key if lab[0] == "M" and lab[2] is None}
        return frozenset(out)

    @staticmethod
    def is_display(table):
        c = _chain(table)
        return bool(c) and bool(set(_words(c[-1])) & _DISPLAY)

    def ev_Slice(self, e, scope):
        base, parts = self.ev(e.base, scope), self.ev_all(e.parts, scope)
        return base | frozenset(lab for lab in parts if lab[0] == "M")

    def ev_Many(self, e, scope):
        return self.ev_all(e.items, scope)

    def ev_Obj(self, e, scope):
        out = NONE
        for key, v in e.pairs:
            out |= self.with_field(self.ev(v, scope), key)
        return out

    def ev_Cmp(self, e, scope):
        a, b = self.ev(e.left, scope), self.ev(e.right, scope)
        for here, other in ((a, e.right), (b, e.left)):
            if e.op in ("==", "!=") and isinstance(other, (Attr, Name, Index)) and not isinstance(other, Lit):
                root = _root(other)
                there = self.ev(other, scope)
                if root and not any(lab[0] in ("M", "T") for lab in there):
                    picked = frozenset(("F", lab[1]) for lab in here if lab[0] == "M" and lab[2] is None)
                    home = scope.home(root)
                    if picked and home is not None and root not in ("this", "self"):
                        for n in home.together.get(root, [root]):
                            self.put(home.vars, n, picked)
        return NONE

    def ev_IfExp(self, e, scope):
        self.ev(e.test, scope)
        self.branch(e.test, e.a, scope)
        return self.ev(e.a, scope) | self.ev(e.b, scope)

    def ev_Comp(self, e, scope):
        for target, it, conds in e.clauses:
            self.bind(target, self.ev(it, scope), scope, decl=True)
            self.ev_all(conds, scope)
        return self.ev_all(e.elts, scope)

    def ev_Yield(self, e, scope):
        v = self.ev(e.value, scope)
        self.returned(v, scope)
        return NONE

    def ev_Assign(self, e, scope):
        v, lits = self.ev(e.value, scope), self.lits(e.value, scope)
        if e.decl and isinstance(e.value, Call) and _chain(e.value.func) == ["require"] and e.value.args \
                and isinstance(e.value.args[0], Lit):
            self.require(e.target, e.value.args[0].value or "", e.line, scope.module)
            return NONE
        self.bind(e.target, v, scope, lits, e.decl)
        return v

    def require(self, target, name, line, module):
        if isinstance(target, Name):
            module.imports.setdefault(target.id, Import(line, target.id, name, None))
        elif isinstance(target, Obj):
            for key, sub in target.pairs:
                if isinstance(sub, Name) and key:
                    module.imports.setdefault(sub.id, Import(line, sub.id, name, key))

    def ev_Func(self, e, scope):
        return frozenset([("fn", self.add_func(e, scope), None)])

    def ev_Class(self, e, scope):
        return frozenset([("C", self.add_class(e, scope))])

    # -- string constants ----------------------------------------------------

    def lits(self, e, scope, depth=0) -> frozenset:
        """Constant strings an expression can hold, joined where they are concatenated."""
        if depth > 12:
            return NONE
        if isinstance(e, Lit):
            return frozenset([e.value]) if e.value is not None else NONE
        if isinstance(e, Name):
            home = scope.home(e.id)
            if home is not None:
                return self.read(home.lits, e.id)
            if e.id in scope.module.imports:
                return self.imported(scope.module.imports[e.id], scope.module)[1]
            return NONE
        if isinstance(e, Attr):
            out = NONE
            for lab in self.ev(e.base, scope):
                if lab[0] in ("I", "C"):
                    out |= self.read(lab[1].lits, e.name)
                elif lab[0] == "N":
                    out |= self.exported(lab[1], e.name)[1]
            return out
        if isinstance(e, Many):
            if not e.concat:
                return frozenset().union(*[self.lits(x, scope, depth + 1) for x in e.items]) if e.items else NONE
            joined = {""}
            for x in e.items:
                opts = self.lits(x, scope, depth + 1) or {""}
                joined = {a + b for a in joined for b in opts}
                if len(joined) > 16:
                    joined = set(sorted(joined)[:16])
            return frozenset(j for j in joined if j)
        if isinstance(e, IfExp):
            return self.lits(e.a, scope, depth + 1) | self.lits(e.b, scope, depth + 1)
        if isinstance(e, Call):
            last = (_chain(e.func) or [""])[-1]
            if last in ("compile", "RegExp", "escape", "raw", "strip", "trim", "dedent"):
                base = e.func.base if isinstance(e.func, Attr) else None
                return frozenset().union(self.lits(base, scope, depth + 1),
                                         *[self.lits(a, scope, depth + 1) for a in e.args])
        return NONE

    # -- calls ---------------------------------------------------------------

    def ev_Call(self, e, scope):
        func = e.func
        chain = _chain(func)
        last = chain[-1] if chain else ""
        if isinstance(func, Attr):
            recv = self.ev(func.base, scope)
            callee = self.read_field(recv, func.name, func.line, scope) if func.name not in _TYPED_KEYS else NONE
        else:
            recv, callee = NONE, self.ev(func, scope)
        args = [self.ev(a, scope) for a in e.args]
        kwargs = [(k, self.ev(v, scope)) for k, v in e.kwargs]
        given = frozenset().union(*args, *[v for _, v in kwargs]) if args or kwargs else NONE

        self.sinks(e, scope, chain, last, recv, callee, args, kwargs)

        # a function or class of this project
        out, resolved = NONE, False
        for lab in sorted(callee, key=_order):
            if lab[0] == "fn" and lab[2] is None:
                resolved = True
                offset = lab[1].cls is not None and lab[1].scope.module.lang == "py" and not lab[1].node.static
                out |= self.call_function(lab[1], e, args, kwargs, int(offset), scope)
            elif lab[0] == "C":
                resolved = True
                out |= self.instance(lab[1], e, args, kwargs, scope)
        if not resolved and isinstance(func, Attr) and not recv and last not in _COMMON_METHODS \
                and _root(func) not in scope.module.imports:
            options = self.by_method.get(last, [])
            if 0 < len(options) <= 2:
                resolved = True
                for f in options:
                    offset = f.scope.module.lang == "py" and not f.node.static
                    out |= self.call_function(f, e, args, kwargs, int(offset), scope)

        if self.is_model_call(e, chain, last, scope):
            return frozenset(lab for lab in out if lab[0] != "M") | {("T",)}
        if resolved:
            return out
        return self.library_call(e, scope, chain, last, recv, args, kwargs, given)

    def is_model_call(self, e, chain, last, scope):
        words = set(_words(last))
        if last in _MODEL_WORD | {"model"}:
            return True
        if _MODEL_CALL.match(last) and (scope.module.evidence or _ASKED_WITH & {
                w for name in [*map(_key_name, e.args), *(k for k, _ in e.kwargs)] for w in _words(name)}):
            return True
        if words & _MODEL_WORD and words & (_MODEL_VERB | {"complete", "generate", "chat"}):
            return True
        if "model" in words and words & _MODEL_VERB:
            return True
        if words & _MODEL_VERB and len(chain) > 1:
            before = {w for c in chain[:-1] for w in _words(c)}
            if before & _MODEL_BASE or {"messages", "create"} <= set(chain) or {"responses", "create"} <= set(chain):
                return True
        if last in _HTTP | {"Request"}:
            text = " ".join(x for a in e.args[:2] for x in self.lits(a, scope))
            return bool(_MODEL_URL.search(text))
        return False

    def call_function(self, f, e, args, kwargs, offset, scope):
        params = f.node.params[offset:]
        given, spread = [], NONE           # (parameter, labels, constant strings)
        for i, a in enumerate(args):
            if i < len(params):
                given.append((params[i], a, self.lits(e.args[i], scope)))
            elif params:
                given.append((params[-1], a, NONE))
        named = {p.name: p for p in params if p.name}
        for (k, v), (_, node) in zip(kwargs, e.kwargs):
            if k in named:
                given.append((named[k], v, self.lits(node, scope)))
            elif k is None:
                spread |= v
        if spread:
            passed = {id(p) for p, _, _ in given}
            given += [(p, self.fields(spread, p.name) if p.name else spread, NONE)
                      for p in params if id(p) not in passed]
        return self.enter(f, given, e)

    def enter(self, f, given, site=None):
        """Run `f` with these arguments and return what it gives back to this caller.

        Arguments that carry T, M or F go to a copy of the function kept for this
        call site, so a helper shared by the whole project hands a label back only
        to callers that passed one. Everything else is shared by all copies.
        """
        f.called = True
        marked = [(p, frozenset(lab for lab in labels if lab[0] in "TMF")) for p, labels, _ in given]
        marked = [(p, labels) for p, labels in marked if labels]
        target = self.context(f, marked, site) if marked else f
        for p, labels, lits in given:
            rest = frozenset(lab for lab in labels if lab[0] not in "TMF")
            if rest or lits:
                for g in (f, *f.contexts.values()):
                    self.pass_arg(g, p, rest, lits)
        for p, labels in marked:
            self.pass_arg(target, p, labels, NONE)
        self.readers.setdefault((id(target), "ret"), {})[self.current] = True
        return target.ret

    def context(self, f, marked, site):
        kinds = frozenset((id(p), lab[0]) for p, labels in marked for lab in labels)
        key = (site, kinds)
        if key not in f.contexts and len(f.contexts) >= MAX_CONTEXTS:
            key = (None, kinds)
        if key not in f.contexts:
            g = f.contexts[key] = FuncInfo(f.node, None, f.cls)
            g.rel, g.serial, g.called = f.rel, f.serial, True
            g.scope = Scope(f.scope.module, f.scope.parent, f.scope.cls, g)
            for name in _param_names(f.node):
                g.scope.vars[name] = frozenset(lab for lab in f.scope.vars[name] if lab[0] not in "TMF")
                if name in f.scope.lits:
                    g.scope.lits[name] = f.scope.lits[name]
            self.open_body(g)
        return f.contexts[key]

    def pass_arg(self, f, param, labels, lits):
        if isinstance(param.target, Name):
            self.put(f.scope.vars, param.name, labels)
            if lits:
                self.put(f.scope.lits, param.name, lits, True)
        else:
            self.bind(param.target, labels, f.scope, decl=True)

    def instance(self, cls, e, args, kwargs, scope):
        out = {("I", cls)}
        init = cls.methods.get("__init__") or cls.methods.get("constructor")
        if init:
            self.call_function(init, e, args, kwargs, int(cls.module.lang == "py"), scope)
        else:
            for i, a in enumerate(args):
                if i < len(cls.node.fields):
                    self.put(cls.attrs, cls.node.fields[i], a)
                else:
                    out |= {lab for lab in a if lab[0] in "TM"}
            for k, v in kwargs:
                if k:
                    self.put(cls.attrs, k, v)
                else:
                    out |= {lab for lab in v if lab[0] in "TM"}
        return frozenset(out)

    def library_call(self, e, scope, chain, last, recv, args, kwargs, given):
        """What a call into code outside the project returns."""
        func = e.func
        flat = {lab for lab in given if lab[0] in "TM"}
        text_in = ("T",) in recv or ("T",) in flat
        marks = {lab for lab in recv | flat if lab[0] == "M"}
        lits = self.lits(func.base, scope) if isinstance(func, Attr) else NONE
        for a in e.args:
            lits |= self.lits(a, scope)
        callbacks = [lab[1] for a in args for lab in sorted(a, key=_order) if lab[0] == "fn" and lab[2] is None]

        if last == "getattr" and len(args) > 1:
            return self.look_up(NONE, args[1], e.args[0])
        if isinstance(func, Attr) and last in _REPLACE:
            if callbacks and (text_in or self.tool_literal(lits, True)):
                self.give(callbacks, frozenset(marks) | self.mark(e, lits, scope))
            return frozenset(marks | ({("T",)} if text_in else set()))
        is_regex = isinstance(func, Attr) and last in _REGEX_METHODS and (
            lits or chain[0] in ("re", "regex") or _REGEX_NAME.search(chain[-2] if len(chain) > 1 else ""))
        is_text = isinstance(func, Attr) and last in _TEXT_METHODS and (text_in and ("T",) in recv or lits)
        is_parse = bool(_PARSE.match(last)) or (e.new and last == "DOMParser")
        if is_regex or is_text or is_parse:
            tool = self.tool_literal(lits, text_in or scope.module.evidence)
            if (text_in or tool or marks) and not (is_text and not text_in and not tool and not marks):
                new = marks if marks and not tool else marks | self.mark(e, lits, scope)
                out = frozenset(new) if text_in or tool else frozenset(marks)
                self.give(callbacks, out)
                return out
        if callbacks:
            if last in _FIND_CALLBACK:
                self.give(callbacks, recv)
                picked = {("F", o) for f in callbacks for o in self.compared_marks(f)}
                if picked and not self.is_display(func.base if isinstance(func, Attr) else func):
                    return recv | frozenset(picked)
            source = recv if recv else frozenset(flat)
            back = self.give(callbacks, frozenset(lab for lab in source if lab[0] in ("T", "M", "F", "fn", "I")))
            return recv | back
        if isinstance(func, Attr) and last in ("get", "pop", "at") and e.args and isinstance(e.args[0], Lit) \
                and e.args[0].value is not None:
            rest = frozenset().union(*args[1:]) if args[1:] else NONE
            return self.read_field(recv, e.args[0].value, e.line, scope) | rest
        if isinstance(func, Attr) and last in _MUTATORS:
            key = e.args[0].value if len(e.args) > 1 and isinstance(e.args[0], Lit) else None
            self.bind_into(func.base, self.with_field(frozenset(
                lab for lab in given if lab[0] in ("T", "M", "fn", "F", "I")), key), scope)
            return recv
        if _LOOKUP.match(last) and args:
            table = func.base if isinstance(func, Attr) else func
            keys = frozenset(lab for lab in args[0] if lab[0] == "M")
            if keys and not any(lab[0] in "TM" for lab in recv):
                return self.look_up(recv, keys, table)
        if isinstance(func, Attr):
            if any(lab[0] in "TMF" for lab in recv):
                return recv | (frozenset(flat) if last in ("concat", "join", "format") else NONE)
            if last in ("join", "format", "concat") or chain[0] in _SPREAD_ROOTS:
                return frozenset(flat) | frozenset(lab for lab in given if lab[0] in ("fn", "I", "F"))
            if last in ("values", "items", "entries", "copy", "then"):
                return recv
            return NONE
        if last in _DROP_ARGS:
            return NONE
        return frozenset(lab for lab in given if lab[0] != "C")

    def tool_literal(self, lits, model_text):
        return any(_looks_like_tool_call(x, model_text) for x in lits)

    def mark(self, e, lits, scope):
        tool = self.tool_literal(lits, True)
        names = sorted({w for x in lits if len(x) <= 400 for w in re.findall(r"[A-Za-z_]{3,}", _plain(x))})
        return frozenset([("M", Origin(scope.module.rel, e.line, tool, tuple(names[:12])), None)])

    def give(self, callbacks, labels):
        out = NONE
        for f in callbacks:
            out |= self.enter(f, [(p, labels, NONE) for p in f.node.params])
        return out

    def compared_marks(self, f):
        """M values that a find/filter callback compares its element with."""
        out = set()
        for n in _walk(f.node):
            if isinstance(n, Cmp) and n.op == "==":
                for side in (n.left, n.right):
                    if _root(side) not in {p.name for p in f.node.params}:
                        out |= {lab[1] for lab in self.ev(side, f.scope) if lab[0] == "M" and lab[2] is None}
        return out

    # -- findings ------------------------------------------------------------

    def report(self, origins, line, scope, why):
        for o in sorted(origins, key=lambda o: (not o.tool, o.path, o.line)):
            key = (scope.module.rel, line)
            old = self.runs.get(key)
            if old is None or (not o.tool, o.path, o.line) < (not old[0].tool, old[0].path, old[0].line):
                self.runs[key] = (o, why)
            return

    @staticmethod
    def origins(labels, kind="M"):
        return {lab[1] for lab in labels if lab[0] == kind and (kind == "F" or lab[2] is None)}

    def sinks(self, e, scope, chain, last, recv, callee, args, kwargs):
        func, line = e.func, e.line
        first = args[0] if args else NONE
        if isinstance(func, Attr):
            if last in _INVOKE:
                self.report(self.origins(recv, "F"), line, scope, "the parsed name picks the object whose method runs")
        else:
            self.report(self.origins(callee, "F"), line, scope, "the parsed name picks the function that runs")
        if last in _RUNNERS:
            for v in args + [v for _, v in kwargs]:
                self.report(self.origins(v, "F"), line, scope, "the parsed name picks the function that is started")
        known = any(lab[0] == "fn" and lab[2] is None for lab in callee)
        named = self.origins(first) | self.origins(self.fields(first, "name")) | self.origins(self.fields(first, "tool"))
        for k, v in kwargs:
            if k in ("name", "tool", "tool_name", "action", "command", "function_name"):
                named |= self.origins(v)
        if _CALL_TOOL.match(last) and not known:
            self.report(named, line, scope, "the parsed name is passed to a tool runner")
        elif isinstance(func, Attr) and last in _NAMED_RUN and (len(args) > 1 or kwargs or last == "emit"):
            others = args[1:] + [v for _, v in kwargs]
            if self.origins(first) and (last == "emit" or any(lab[0] == "M" for v in others for lab in v)):
                self.report(self.origins(first), line, scope, "the parsed name and arguments are passed to a runner")
        dotted = ".".join(chain)
        if (not isinstance(func, Attr) and last in _CODE_NAMES) or _CODE_CHAINS.match(dotted) \
                or (_CODE_METHODS.match(last) and not known):
            for v in args + [v for _, v in kwargs]:
                self.report({lab[1] for lab in v if lab[0] == "M"}, line, scope, "the parsed text is run as code")
        if last in _HTTP and e.args and any(_TOOL_URL.search(x) for x in self.lits(e.args[0], scope)):
            self.report(self.origins(first), line, scope, "the parsed name picks the tool endpoint")
        if last not in _REGEX_METHODS | _TEXT_METHODS | _REPLACE | _NO_EFFECT or (
                last == "search" and not self.lits(getattr(func, "base", None), scope) and chain[0] != "re"):
            called = set(_words(last))
            for v in args:
                same = {o for o in self.origins(v) if o.words and (
                    last in o.words or called & _VERBS & {w for x in o.words for w in _words(x)})}
                self.report(same, line, scope, "the parsed tag names the function that runs")

    def branch(self, test, body, scope):
        """if name == "search": ...  or  if reply.startswith("SEARCH"): ..."""
        for n in _walk(test):
            if isinstance(n, Cmp) and n.op == "==":
                for side, other in ((n.left, n.right), (n.right, n.left)):
                    if isinstance(other, Lit) and other.value:
                        self.literal_branch(side, [other.value], body, scope)
            if isinstance(n, Call) and isinstance(n.func, Attr) and n.args \
                    and n.func.name in ("startswith", "startsWith", "includes"):
                recv = self.ev(n.func.base, scope)
                verbs = {w for x in self.lits(n.args[0], scope) for w in _words(x)} & _VERBS
                if verbs and any(lab[0] in "TM" for lab in recv):
                    for c in _walk(body):
                        if isinstance(c, Call):
                            name = (_chain(c.func) or [""])[-1]
                            if name not in _NO_EFFECT and set(_words(name)) & verbs:
                                self.report({Origin(scope.module.rel, n.line, True)}, c.line, scope,
                                            "a prefix of the model text picks this call")
                                break

    def literal_branch(self, side, values, body, scope):
        origins = self.origins(self.ev(side, scope))
        if not origins:
            return
        key = "".join(_words(_key_name(side)))
        verb = any(_words(v)[:1] and _words(v)[0] in _VERBS for v in values)
        if key in _TOOL_KEYS or verb:
            chosen = origins
        elif key in _WEAK_KEYS:
            chosen = {o for o in origins if o.tool}
        else:
            return
        for c in _walk(body):
            if isinstance(c, Call):
                name = (_chain(c.func) or [""])[-1]
                if name and name not in _NO_EFFECT and not name.endswith(("Error", "Exception")) \
                        and not self.is_model_call(c, _chain(c.func), name, scope):
                    self.report(chosen, c.line, scope, "a branch on the parsed name picks this call")
                    return

    # -- statements ----------------------------------------------------------

    def function_body(self, f):
        s = f.scope
        for p in f.node.params:
            if p.default is not None:
                self.pass_arg(f, p, self.ev(p.default, s.parent), self.lits(p.default, s.parent))
        self.block(f.node.body, s)

    def block(self, body, scope):
        for s in body:
            handler = getattr(self, "st_" + type(s).__name__, None)
            if handler:
                handler(s, scope)
            elif not isinstance(s, (Func, Import)):
                self.ev(s, scope)

    def st_Class(self, s, scope):
        info = self.add_class(s, scope)
        for x in s.body:
            if isinstance(x, Assign) and isinstance(x.target, Name):
                self.put(info.attrs, x.target.id, self.ev(x.value, info.scope))
                lits = self.lits(x.value, info.scope)
                if lits:
                    self.put(info.lits, x.target.id, lits, True)
                    self.put(info.scope.lits, x.target.id, lits, True)
            elif not isinstance(x, (Func, Import)):
                self.block([x], info.scope)

    def st_Func(self, s, scope):
        self.add_func(s, scope)

    def st_Block(self, s, scope):
        self.block(s.body, scope)

    def st_Do(self, s, scope):
        self.ev(s.value, scope)

    def st_Return(self, s, scope):
        self.returned(self.ev(s.value, scope), scope)

    def returned(self, labels, scope):
        while scope is not None and scope.func is None:
            scope = scope.parent
        merged = _merge(scope.func.ret, labels) if scope is not None else NONE
        if scope is not None and merged != scope.func.ret:
            scope.func.ret = merged
            self.seeded = self.seeded or any(lab[0] in "TM" for lab in labels)
            self.dirty.update(self.readers.get((id(scope.func), "ret"), {}))

    def st_For(self, s, scope):
        self.bind(s.target, self.ev(s.iter, scope), scope, decl=True)
        self.block(s.body, scope)

    def st_If(self, s, scope):
        self.ev(s.test, scope)
        self.block(s.body, scope)
        self.block(s.orelse, scope)
        self.branch(s.test, s.body, scope)

    def st_Switch(self, s, scope):
        self.ev(s.subject, scope)
        for values, body in s.cases:
            self.ev_all(values, scope)
            self.block(body, scope)
            words = [v.value for v in values if isinstance(v, Lit) and v.value]
            if words:
                self.literal_branch(s.subject, words, body, scope)


def _normal(p: Path) -> str:
    parts = []
    for x in p.as_posix().split("/"):
        if x == "..":
            parts.pop()
        elif x != ".":
            parts.append(x)
    return "/".join(parts)


def scan_sources(root: Path, files) -> Result:
    return Scanner(Path(root), [Path(f) for f in files]).run()
