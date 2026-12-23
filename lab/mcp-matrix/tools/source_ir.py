"""One small syntax tree for Python, JavaScript and TypeScript source.

source_scan.py needs to follow a value through assignments, loops, returns and
calls in all three languages, so both readers here produce the same few node
types. Python goes through the standard library's `ast`. JavaScript and
TypeScript go through a hand-written lexer and a tolerant parser: types are
skipped, JSX is reduced to the expressions inside it, and a statement that does
not parse is noted in `Tree.errors` instead of raising.

Standard library only. This is a reader for a heuristic check, not a compiler:
it keeps what decides where a value goes and drops the rest.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any


# --- nodes ------------------------------------------------------------------

@dataclass(eq=False)
class Node:
    line: int


@dataclass(eq=False)
class Name(Node):
    id: str


@dataclass(eq=False)
class Lit(Node):
    value: str | None = None          # the text of a string or regex, else None


@dataclass(eq=False)
class Attr(Node):
    base: Any
    name: str


@dataclass(eq=False)
class Index(Node):
    base: Any
    key: Any


@dataclass(eq=False)
class Slice(Node):
    base: Any
    parts: list


@dataclass(eq=False)
class Call(Node):
    func: Any
    args: list
    kwargs: list = field(default_factory=list)   # [(name or None, expr)]
    new: bool = False


@dataclass(eq=False)
class Many(Node):                      # a list, tuple, operator or template
    items: list
    concat: bool = False


@dataclass(eq=False)
class Obj(Node):
    pairs: list                        # [(constant key or None, expr)]


@dataclass(eq=False)
class Cmp(Node):
    op: str                            # "==", "!=", "in" or "other"
    left: Any
    right: Any


@dataclass(eq=False)
class IfExp(Node):
    test: Any
    a: Any
    b: Any


@dataclass(eq=False)
class Comp(Node):
    clauses: list                      # [(target, iterable, [conditions])]
    elts: list


@dataclass(eq=False)
class Yield(Node):
    value: Any


@dataclass(eq=False)
class Assign(Node):                    # also an expression (:=, a = b = c)
    target: Any
    value: Any
    aug: bool = False
    decl: bool = False


@dataclass(eq=False)
class Param:
    target: Any                        # Name, or a destructuring pattern
    default: Any = None

    @property
    def name(self):
        return self.target.id if isinstance(self.target, Name) else None


@dataclass(eq=False)
class Func(Node):
    name: str
    params: list
    body: list
    static: bool = False


@dataclass(eq=False)
class Class(Node):
    name: str
    bases: list
    body: list
    fields: list = field(default_factory=list)


@dataclass(eq=False)
class For(Node):
    target: Any
    iter: Any
    body: list


@dataclass(eq=False)
class If(Node):
    test: Any
    body: list
    orelse: list


@dataclass(eq=False)
class Switch(Node):
    subject: Any
    cases: list                        # [([value exprs], body)]


@dataclass(eq=False)
class Return(Node):
    value: Any


@dataclass(eq=False)
class Do(Node):
    value: Any


@dataclass(eq=False)
class Block(Node):
    body: list


@dataclass(eq=False)
class Import(Node):
    local: str
    module: str
    name: str | None                   # None: the module itself. "*": everything


@dataclass
class Tree:
    lang: str
    body: list
    errors: list = field(default_factory=list)   # one message per statement skipped


# --- Python -----------------------------------------------------------------

def read_python(text: str) -> Tree:
    return Tree("py", _Py().stmts(ast.parse(text).body))


class _Py:
    def stmts(self, nodes) -> list:
        out = []
        for n in nodes:
            r = self.stmt(n)
            out.extend(r if isinstance(r, list) else [r])
        return out

    def stmt(self, n):
        ln = n.lineno
        e = self.expr
        match n:
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                return self.func(n, n.name, self.stmts(n.body))
            case ast.ClassDef():
                names = [s.target.id for s in n.body
                         if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)]
                return Class(ln, n.name, [e(b) for b in n.bases], self.stmts(n.body), names)
            case ast.Assign():
                v = e(n.value)
                return [Assign(ln, e(t), v) for t in n.targets]
            case ast.AnnAssign():
                return Assign(ln, e(n.target), e(n.value)) if n.value else []
            case ast.AugAssign():
                return Assign(ln, e(n.target), e(n.value), aug=True)
            case ast.For() | ast.AsyncFor():
                return [For(ln, e(n.target), e(n.iter), self.stmts(n.body)), *self.stmts(n.orelse)]
            case ast.If():
                return If(ln, e(n.test), self.stmts(n.body), self.stmts(n.orelse))
            case ast.While():
                return [If(ln, e(n.test), self.stmts(n.body), []), *self.stmts(n.orelse)]
            case ast.With() | ast.AsyncWith():
                head = [Assign(ln, e(i.optional_vars), e(i.context_expr)) if i.optional_vars
                        else Do(ln, e(i.context_expr)) for i in n.items]
                return head + self.stmts(n.body)
            case ast.Try():
                rest = [s for h in n.handlers for s in h.body] + n.orelse + n.finalbody
                return self.stmts(n.body) + self.stmts(rest)
            case ast.Return():
                return Return(ln, e(n.value)) if n.value else []
            case ast.Expr():
                return Do(ln, e(n.value))
            case ast.Assert():
                return Do(ln, e(n.test))
            case ast.Import():
                return [Import(ln, a.asname or a.name.split(".")[0], a.name, None) for a in n.names]
            case ast.ImportFrom():
                mod = "." * n.level + (n.module or "")
                return [Import(ln, a.asname or a.name, mod, a.name) for a in n.names]
            case ast.Match():
                return self.match(n)
            case _:
                if type(n).__name__ == "TryStar":
                    rest = [s for h in n.handlers for s in h.body] + n.orelse + n.finalbody
                    return self.stmts(n.body) + self.stmts(rest)
                return []              # raise, pass, del, global, break, type

    def match(self, n):
        subject = self.expr(n.subject)
        cases = []
        for c in n.cases:
            values, binds = [], []
            for p in ast.walk(c.pattern):
                if isinstance(p, ast.MatchValue):
                    values.append(self.expr(p.value))
                elif isinstance(p, (ast.MatchAs, ast.MatchStar)) and p.name:
                    binds.append(Assign(n.lineno, Name(n.lineno, p.name), subject))
                elif isinstance(p, ast.MatchMapping) and p.rest:
                    binds.append(Assign(n.lineno, Name(n.lineno, p.rest), subject))
            cases.append((values, binds + self.stmts(c.body)))
        return Switch(n.lineno, subject, cases)

    def func(self, n, name, body):
        a, ln = n.args, n.lineno
        pos = a.posonlyargs + a.args
        defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
        pairs = list(zip(pos, defaults)) + list(zip(a.kwonlyargs, a.kw_defaults))
        pairs += [(x, None) for x in (a.vararg, a.kwarg) if x]
        params = [Param(Name(ln, x.arg), self.expr(d) if d else None) for x, d in pairs]
        static = any(isinstance(d, ast.Name) and d.id == "staticmethod"
                     for d in getattr(n, "decorator_list", []))
        return Func(ln, name, params, body, static)

    def comp(self, n, elts):
        clauses = [(self.expr(g.target), self.expr(g.iter), [self.expr(i) for i in g.ifs])
                   for g in n.generators]
        return Comp(n.lineno, clauses, [self.expr(x) for x in elts])

    def expr(self, n):
        ln = getattr(n, "lineno", 0)
        e = self.expr
        match n:
            case None:
                return Lit(ln)
            case ast.Name():
                return Name(ln, n.id)
            case ast.Constant():
                return Lit(ln, n.value if isinstance(n.value, str) else None)
            case ast.Attribute():
                return Attr(ln, e(n.value), n.attr)
            case ast.Subscript():
                if isinstance(n.slice, ast.Slice):
                    parts = [e(p) for p in (n.slice.lower, n.slice.upper) if p]
                    return Slice(ln, e(n.value), parts)
                return Index(ln, e(n.value), e(n.slice))
            case ast.Call():
                return Call(ln, e(n.func), [e(a) for a in n.args], [(k.arg, e(k.value)) for k in n.keywords])
            case ast.Dict():
                return Obj(ln, [(k.value if isinstance(k, ast.Constant) and isinstance(k.value, str)
                                 else None, e(v)) for k, v in zip(n.keys, n.values)])
            case ast.Compare():
                op = {"Eq": "==", "NotEq": "!=", "In": "in"}.get(type(n.ops[0]).__name__, "other")
                return Cmp(ln, op, e(n.left), e(n.comparators[0]))
            case ast.IfExp():
                return IfExp(ln, e(n.test), e(n.body), e(n.orelse))
            case ast.BoolOp():
                items = [e(v) for v in n.values]
                if isinstance(n.op, ast.Or):
                    return Many(ln, items)
                out = items[-1]
                for v in reversed(items[:-1]):
                    out = IfExp(ln, v, out, None)
                return out
            case ast.BinOp():
                return Many(ln, [e(n.left), e(n.right)], concat=isinstance(n.op, ast.Add))
            case ast.UnaryOp():
                return Many(ln, [e(n.operand)])
            case ast.JoinedStr():
                return Many(ln, [e(v) for v in n.values], concat=True)
            case ast.FormattedValue() | ast.Await() | ast.Starred():
                return e(n.value)
            case ast.Lambda():
                return self.func(n, "<lambda>", [Return(ln, e(n.body))])
            case ast.ListComp() | ast.SetComp() | ast.GeneratorExp():
                return self.comp(n, [n.elt])
            case ast.DictComp():
                return self.comp(n, [n.key, n.value])
            case ast.NamedExpr():
                return Assign(ln, e(n.target), e(n.value))
            case ast.Yield() | ast.YieldFrom():
                return Yield(ln, e(n.value))
            case ast.List() | ast.Tuple() | ast.Set():
                return Many(ln, [e(x) for x in n.elts])
            case _:
                return Lit(ln)


# --- JavaScript and TypeScript: lexer ---------------------------------------

class SourceError(Exception):
    """The lexer or parser met something it cannot read."""


@dataclass(eq=False)
class Tok:
    kind: str                          # name num str re op eof
    value: str
    line: int
    nl: bool                           # a line break came before it


_OPS = sorted("""=> === !== == != <= >= ?. ?? ??= && || &&= ||= += -= *= /= %= **= ** ++ -- ...
|= &= ^= { } ( ) [ ] ; , < > + - * / % & | ^ ! ~ ? : = . @""".split(), key=len, reverse=True)
_OP_RE = re.compile("|".join(re.escape(o) for o in _OPS))
_NAME_RE = re.compile(r"#?[A-Za-z_$\u0080-\uffff][\w$\u0080-\uffff]*")
_NUM_RE = re.compile(r"(?:0[xXbBoO][\da-fA-F_]+|\d[\d_]*(?:\.[\d_]*)?(?:[eE][+-]?\d+)?|\.\d+)n?")
_WS_RE = re.compile(r"(?:\s+|//[^\n]*|/\*.*?\*/)+", re.S)
_JSX_RE = re.compile(r"<(?:>|[A-Za-z_$][\w$.:-]*(?=[\s/>])(?!\s+extends\b))")
_BEFORE_EXPR = {"return", "typeof", "case", "in", "of", "do", "else", "void", "delete", "throw",
                "new", "await", "yield", "instanceof", "default", "extends"}


class _Lexer:
    def __init__(self, src: str, jsx: bool):
        self.s, self.jsx, self.out = src, jsx, []
        self.line, self.mark = 1, 0

    def emit(self, kind, value, i, nl=False):
        self.line += self.s.count("\n", self.mark, i)
        self.mark = i
        self.out.append(Tok(kind, value, self.line, nl))

    def expression_position(self):
        if not self.out:
            return True
        t = self.out[-1]
        if t.kind == "op":
            return t.value not in (")", "]", "}", "++", "--")
        return t.kind == "name" and t.value in _BEFORE_EXPR

    def run(self):
        i = 2 + self.s.find("\n") if self.s.startswith("#!") else 0
        i = self.lex(max(i - 1, 0), False)
        self.emit("eof", "", len(self.s), True)
        return self.out

    def lex(self, i, in_template):
        s, depth, nl = self.s, 0, False
        while True:
            if m := _WS_RE.match(s, i):
                nl = nl or "\n" in m.group()
                i = m.end()
            if i >= len(s):
                if in_template:
                    raise SourceError("unterminated ${")
                return i
            c = s[i]
            if m := _NAME_RE.match(s, i):
                self.emit("name", m.group(), i, nl)
                i = m.end()
            elif c.isdigit() or (c == "." and s[i + 1:i + 2].isdigit()):
                m = _NUM_RE.match(s, i)
                self.emit("num", m.group(), i, nl)
                i = m.end()
            elif c in "'\"":
                i = self.string(i, c, nl)
            elif c == "`":
                i = self.template(i, nl)
            elif c == "/" and self.expression_position():
                i = self.regex(i, nl)
            elif c == "<" and self.jsx and self.expression_position() and _JSX_RE.match(s, i):
                i = self.element(i)
            elif m := _OP_RE.match(s, i):
                op = m.group()
                if in_template and op == "}" and depth == 0:
                    return i + 1
                depth += (op == "{") - (op == "}")
                self.emit("op", op, i, nl)
                i = m.end()
            else:
                raise SourceError(f"unexpected character {c!r} on line {self.line}")
            nl = False

    def string(self, i, quote, nl):
        s, j = self.s, i + 1
        while j < len(s) and s[j] != quote:
            if s[j] == "\n":
                raise SourceError(f"unterminated string on line {self.line}")
            j += 2 if s[j] == "\\" else 1
        self.emit("str", s[i + 1:j], i, nl)
        return j + 1

    def regex(self, i, nl):
        s, j, in_class = self.s, i + 1, False
        while j < len(s) and (s[j] != "/" or in_class):
            if s[j] == "\n":
                raise SourceError(f"unterminated regex on line {self.line}")
            in_class = s[j] == "[" or (in_class and s[j] != "]")
            j += 2 if s[j] == "\\" else 1
        self.emit("re", s[i + 1:j], i, nl)
        return re.compile(r"[a-z]*").match(s, j + 1).end()

    def template(self, i, nl):
        """`a${b}c` becomes ("a" + (b) + "c"), so taint and text both survive."""
        s, start = self.s, i + 1
        self.emit("op", "(", i, nl)
        j = start
        while True:
            if j >= len(s):
                raise SourceError("unterminated template")
            if s[j] == "\\":
                j += 2
            elif s[j] == "`" or s.startswith("${", j):
                self.emit("str", s[start:j], start)
                if s[j] == "`":
                    self.emit("op", ")", j)
                    return j + 1
                self.emit("op", "+", j)
                self.emit("op", "(", j)
                j = start = self.lex(j + 2, True)
                self.emit("op", ")", j - 1)
                self.emit("op", "+", j - 1)
            else:
                j += 1

    def element(self, i):
        """<a b={c}>text {d}</a> becomes [(c), (d),]."""
        s = self.s
        self.emit("op", "[", i)
        i = _JSX_RE.match(s, i).end()
        closed = s[i - 1] == ">"
        while not closed:                      # attributes
            m = re.compile(r"[\s\w$:.=-]*").match(s, i)
            i = m.end()
            c = s[i:i + 1]
            if c == ">":
                closed, i = True, i + 1
            elif s.startswith("/>", i):
                self.emit("op", "]", i)
                return i + 2
            elif c in ("'", '"'):
                i = s.find(c, i + 1) + 1
                if not i:
                    raise SourceError("unterminated JSX attribute")
            elif c == "{":
                i = self.braced(i)
            elif c == "<":
                i = self.element(i)
                self.emit("op", ",", i)
            elif s.startswith("/*", i):
                i = s.find("*/", i) + 2
            else:
                raise SourceError(f"bad JSX attribute near line {self.line}")
        while True:                            # children
            m = re.compile(r"[^<{]*").match(s, i)
            i = m.end()
            if i >= len(s):
                raise SourceError("unterminated JSX element")
            if s.startswith("</", i):
                self.emit("op", "]", i)
                return s.index(">", i) + 1
            if s[i] == "{":
                i = self.braced(i)
            elif _JSX_RE.match(s, i):
                i = self.element(i)
                self.emit("op", ",", i)
            else:
                raise SourceError(f"bad JSX near line {self.line}")

    def braced(self, i):
        self.emit("op", "[", i)
        i = self.lex(i + 1, True)
        self.emit("op", "]", i - 1)
        self.emit("op", ",", i - 1)
        return i


# --- JavaScript and TypeScript: parser --------------------------------------

_ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "**=", "??=", "&&=", "||=", "|=", "&=", "^="}
_PREC = {"??": 1, "||": 1, "&&": 2, "|": 3, "^": 3, "&": 3, "==": 4, "!=": 4, "===": 4, "!==": 4,
         "<": 5, ">": 5, "<=": 5, ">=": 5, "instanceof": 5, "in": 5, "as": 5, "satisfies": 5,
         "+": 6, "-": 6, "*": 7, "/": 7, "%": 7, "**": 8}
_MODIFIERS = {"static", "public", "private", "protected", "readonly", "override", "abstract",
              "declare", "async", "get", "set", "accessor"}
_TYPE_PREFIX = {"typeof", "keyof", "readonly", "infer", "unique", "new", "asserts", "abstract"}


def read_javascript(text: str, suffix: str) -> Tree:
    ts = suffix in (".ts", ".tsx", ".mts", ".cts")
    p = _Js(_Lexer(text, jsx=suffix not in (".ts", ".mts", ".cts")).run(), ts)
    return Tree("js", p.program(), p.errors)


class _Js:
    def __init__(self, toks, ts):
        self.t, self.ts, self.i, self.errors = toks, ts, 0, []
        self.in_cond = False
        self.pair = {}
        stack = []
        for k, t in enumerate(toks):
            if t.kind == "op" and t.value in "([{":
                stack.append(k)
            elif t.kind == "op" and t.value in ")]}" and stack:
                self.pair[stack.pop()] = k

    # token helpers
    @property
    def tok(self):
        return self.t[self.i]

    def ahead(self, k=1):
        return self.t[min(self.i + k, len(self.t) - 1)]

    @staticmethod
    def same(tok, *values):
        return tok.kind in ("op", "name") and tok.value in values

    def at(self, *values):
        return self.same(self.tok, *values)

    def eat(self, *values):
        if self.at(*values):
            self.i += 1
            return True
        return False

    def need(self, value):
        if not self.eat(value):
            raise SourceError(f"expected {value!r} on line {self.tok.line}, got {self.tok.value!r}")

    def ident(self):
        if self.tok.kind != "name":
            raise SourceError(f"expected a name on line {self.tok.line}")
        self.i += 1
        return self.t[self.i - 1].value

    # statements
    def program(self):
        out = []
        while self.tok.kind != "eof":
            if self.at("}"):               # stray, left by an earlier error
                self.errors.append(f"unmatched }} on line {self.tok.line}")
                self.i += 1
                continue
            out.extend(self.safe())
        return out

    def safe(self):
        start = self.i
        try:
            return self.stmt()
        except SourceError as e:
            self.errors.append(str(e))
            self.i = max(self.i, start + 1)
            while self.tok.kind != "eof" and not self.tok.nl and not self.at(";", "}"):
                self.i += 1
            return []

    def braces(self):
        self.need("{")
        out = []
        while not self.at("}"):
            if self.tok.kind == "eof":
                raise SourceError("unclosed {")
            out.extend(self.safe())
        self.i += 1
        return out

    def stmt(self) -> list:
        t, ln, nxt = self.tok, self.tok.line, self.ahead()
        if self.eat(";"):
            return []
        if self.at("{"):
            return [Block(ln, self.braces())]
        if self.at("@"):
            self.i += 1
            self.postfix(self.primary())
            return self.stmt()
        if t.kind == "name":
            handler = getattr(self, "s_" + t.value, None)
            if handler and not self.same(nxt, ".", "=", "?."):
                out = handler(ln)
                if out is not None:
                    return out
            if self.same(nxt, ":"):
                self.i += 2
                return self.stmt()
        e = self.expr()
        self.eat(";")
        return [Do(ln, e)]

    def s_import(self, ln):
        if self.same(self.ahead(), "("):
            return None
        self.i += 1
        if self.tok.kind == "str":
            self.i += 1
            self.attributes()
            return []
        if self.at("type") and not self.same(self.ahead(), "from", ","):
            self.i += 1
        names = []
        while not self.eat("from"):
            if self.eat("*"):
                self.need("as")
                names.append((self.ident(), None))
            elif self.at("{"):
                names += [(local, name) for name, local in self.specifiers()]
            elif not self.eat(","):
                names.append((self.ident(), "default"))
                if self.eat("="):              # import x = require("y")
                    return [Assign(ln, Name(ln, names[0][0]), self.expr(), decl=True)]
        mod = self.tok.value
        self.i += 1
        self.attributes()
        return [Import(ln, local, mod, name) for local, name in names]

    def attributes(self):
        if not self.tok.nl and self.eat("with", "assert"):
            self.i = self.pair.get(self.i, self.i) + 1
        self.eat(";")

    def specifiers(self):
        out = []
        self.need("{")
        while not self.eat("}"):
            if self.at("type") and self.ahead().kind == "name" and not self.same(self.ahead(), "as"):
                self.i += 1
            name = self.tok.value
            self.i += 1
            local = name
            if self.eat("as"):
                local = self.tok.value
                self.i += 1
            out.append((name, local))
            if not self.eat(",") and not self.at("}"):
                raise SourceError(f"bad import list on line {self.tok.line}")
        return out

    def s_export(self, ln):
        self.i += 1
        if self.eat("default"):
            if self.at("function", "class", "abstract") or (
                    self.at("async") and self.same(self.ahead(), "function")):
                out = self.stmt()
                name = next((getattr(s, "name", "") for s in out), "")
                return out + [Assign(ln, Name(ln, "default"), Name(ln, name or "default"), decl=True)]
            if self.at("interface"):
                return self.stmt()
            e = self.assign()
            self.eat(";")
            return [Assign(ln, Name(ln, "default"), e, decl=True)]
        if self.eat("*"):
            local = self.ident() if self.eat("as") else "*"
            self.need("from")
            mod = self.tok.value
            self.i += 1
            self.eat(";")
            return [Import(ln, local, mod, None if local != "*" else "*")]
        if self.at("type") and self.same(self.ahead(), "{", "*"):
            self.i += 1
            return self.export_rest(ln)
        if self.at("{"):
            return self.export_rest(ln)
        if self.eat("="):
            e = self.expr()
            self.eat(";")
            return [Assign(ln, Name(ln, "default"), e, decl=True)]
        return self.stmt()

    def export_rest(self, ln):
        pairs = self.specifiers() if self.at("{") else []
        if self.eat("from"):
            mod = self.tok.value
            self.i += 1
            self.eat(";")
            return [Import(ln, local, mod, name) for name, local in pairs]
        self.eat(";")
        return [Assign(ln, Name(ln, local), Name(ln, name), decl=True)
                for name, local in pairs if local != name]

    def s_function(self, ln):
        return [self.function()]

    def s_async(self, ln):
        if self.same(self.ahead(), "function") and not self.ahead().nl:
            self.i += 1
            return [self.function()]
        return None

    def s_class(self, ln):
        return [self.class_()]

    def s_abstract(self, ln):
        if self.same(self.ahead(), "class"):
            self.i += 1
            return [self.class_()]
        return None

    def s_const(self, ln):
        self.i += 1
        if self.at("enum"):
            return self.s_enum(ln)
        out = self.declarators()
        self.eat(";")
        return out

    s_var = s_const

    def s_let(self, ln):
        if self.ahead().kind != "name" and not self.same(self.ahead(), "{", "["):
            return None
        return self.s_const(ln)

    def declarators(self):
        out = []
        while True:
            ln = self.tok.line
            target = self.postfix_free()
            self.eat("!")
            if self.eat(":"):
                self.type()
            if self.eat("="):
                out.append(Assign(ln, target, self.assign(), decl=True))
            else:
                out.append(Assign(ln, target, Lit(ln), decl=True))
            if not self.eat(","):
                return out

    def postfix_free(self):
        """A binding name or pattern, without postfix operators."""
        if self.at("{", "["):
            return self.primary()
        return Name(self.tok.line, self.ident())

    def body(self):
        return self.braces() if self.at("{") else self.safe()

    def s_if(self, ln):
        self.i += 1
        test = self.paren()
        body = self.body()
        return [If(ln, test, body, self.body() if self.eat("else") else [])]

    def paren(self):
        self.need("(")
        e = self.expr()
        self.need(")")
        return e

    def s_for(self, ln):
        self.i += 1
        self.eat("await")
        self.need("(")
        head = []
        if not self.at(";"):
            if self.at("const", "let", "var", "using"):
                self.i += 1
                if self.ahead().value in ("of", "in") or self.at("{", "["):
                    save = self.i
                    target = self.postfix_free()
                    if self.eat("of", "in"):
                        it = self.expr()
                        self.need(")")
                        return [For(ln, target, it, self.body())]
                    self.i = save
                head = self.declarators()
            else:
                save = self.i
                target = self.postfix(self.primary())
                if self.eat("of", "in"):
                    it = self.expr()
                    self.need(")")
                    return [For(ln, target, it, self.body())]
                self.i = save
                head = [Do(ln, self.expr())]
        self.need(";")
        test = Lit(ln) if self.at(";") else self.expr()
        self.need(";")
        step = [] if self.at(")") else [Do(ln, self.expr())]
        self.need(")")
        return head + [If(ln, test, self.body() + step, [])]

    def s_while(self, ln):
        self.i += 1
        test = self.paren()
        return [If(ln, test, self.body(), [])]

    def s_do(self, ln):
        self.i += 1
        body = self.body()
        self.need("while")
        test = self.paren()
        self.eat(";")
        return body + [Do(ln, test)]

    def s_switch(self, ln):
        self.i += 1
        subject = self.paren()
        self.need("{")
        cases, values = [], []
        while not self.eat("}"):
            if self.eat("default"):
                pass
            else:
                self.need("case")
                values.append(self.expr())
            self.need(":")
            body = []
            while not self.at("case", "default", "}"):
                if self.tok.kind == "eof":
                    raise SourceError("unclosed switch")
                body.extend(self.safe())
            if body:                       # an empty case falls through to the next
                cases.append((values, body))
                values = []
        return [Switch(ln, subject, cases)]

    def s_try(self, ln):
        self.i += 1
        out = self.braces()
        if self.eat("catch"):
            if self.eat("("):
                self.postfix_free()
                if self.eat(":"):
                    self.type()
                self.need(")")
            out += self.braces()
        if self.eat("finally"):
            out += self.braces()
        return out

    def s_return(self, ln):
        self.i += 1
        if self.tok.nl or self.at(";", "}"):
            self.eat(";")
            return []
        e = self.expr()
        self.eat(";")
        return [Return(ln, e)]

    def s_throw(self, ln):
        self.i += 1
        self.expr()                        # an error path: nothing runs from here
        self.eat(";")
        return []

    def s_break(self, ln):
        self.i += 1
        if self.tok.kind == "name" and not self.tok.nl:
            self.i += 1
        self.eat(";")
        return []

    s_continue = s_break
    s_debugger = s_break

    def s_interface(self, ln):
        if self.ahead().kind != "name":
            return None
        self.i += 2
        if self.at("<"):
            self.angles()
        while self.eat("extends", ","):
            self.type()
        if not self.at("{"):
            raise SourceError(f"bad interface on line {ln}")
        self.i = self.pair.get(self.i, len(self.t) - 2) + 1
        return []

    def s_enum(self, ln):
        if self.ahead().kind != "name":
            return None
        self.i += 2
        self.i = self.pair.get(self.i, self.i) + 1
        return []

    def s_type(self, ln):
        if self.ahead().kind != "name" or not self.same(self.ahead(2), "=", "<"):
            return None
        self.i += 2
        if self.at("<"):
            self.angles()
        self.need("=")
        self.type()
        self.eat(";")
        return []

    def s_namespace(self, ln):
        if self.ahead().kind not in ("name", "str"):
            return None
        while not self.at("{"):
            if self.tok.kind == "eof" or self.at(";"):
                raise SourceError("bad namespace")
            self.i += 1
        return self.braces()

    s_module = s_namespace

    def s_declare(self, ln):
        if self.ahead().kind != "name" or self.ahead().nl:
            return None
        self.i += 1
        if self.at("global"):
            self.i += 1
            return self.braces()
        return self.stmt()

    # functions and classes
    def function(self):
        ln = self.tok.line
        self.need("function")
        self.eat("*")
        name = self.ident() if self.tok.kind == "name" else ""
        return self.rest_of_function(ln, name)

    def rest_of_function(self, ln, name):
        if self.at("<"):
            self.angles()
        params, extra = self.params()
        if self.eat(":"):
            self.type()
        if not self.at("{"):               # an overload or an abstract method
            self.eat(";")
            return Func(ln, name, params, [])
        keep, self.in_cond = self.in_cond, False
        body = extra + self.braces()
        self.in_cond = keep
        return Func(ln, name, params, body)

    def params(self):
        out, extra = [], []
        self.need("(")
        while not self.eat(")"):
            while self.eat("@"):
                self.postfix(self.primary())
            prop = False
            while self.at("public", "private", "protected", "readonly", "override") \
                    and self.ahead().kind == "name":
                self.i += 1
                prop = True
            self.eat("...")
            ln = self.tok.line
            target = self.postfix_free()
            self.eat("?")
            if self.eat(":"):
                self.type()
            default = self.assign() if self.eat("=") else None
            out.append(Param(target, default))
            if prop and isinstance(target, Name):
                extra.append(Assign(ln, Attr(ln, Name(ln, "this"), target.id), target))
            if not self.eat(",") and not self.at(")"):
                raise SourceError(f"bad parameter list on line {self.tok.line}")
        return out, extra

    def class_(self):
        ln = self.tok.line
        self.need("class")
        name = ""
        if self.tok.kind == "name" and not self.at("extends", "implements"):
            name = self.ident()
        if self.at("<"):
            self.angles()
        bases = []
        if self.eat("extends"):
            bases = [self.postfix(self.primary())]
            if self.at("<"):
                self.angles()
        if self.eat("implements"):
            self.type()
            while self.eat(","):
                self.type()
        self.need("{")
        body = []
        while not self.eat("}"):
            if self.tok.kind == "eof":
                raise SourceError("unclosed class")
            if not self.eat(";"):
                body.extend(self.member())
        return Class(ln, name, bases, body)

    def member(self):
        while self.eat("@"):
            self.postfix(self.primary())
        ln, static = self.tok.line, False
        while self.at(*_MODIFIERS) and not self.same(self.ahead(), "(", "=", ";", ":", "?", "!", "<", "}", ","):
            static = static or self.at("static")
            self.i += 1
            if static and self.at("{"):
                return self.braces()
        self.eat("*")
        if self.at("["):
            end = self.pair.get(self.i, self.i)
            self.i, key = end + 1, "[]"
        else:
            key = self.tok.value
            self.i += 1
        self.eat("?", "!")
        if self.at("(", "<"):
            f = self.rest_of_function(ln, key)
            f.static = static
            return [f]
        if self.eat(":"):
            self.type()
        value = self.assign() if self.eat("=") else None
        if not self.eat(";") and not self.tok.nl and not self.at("}"):
            raise SourceError(f"bad class member on line {ln}")
        return [Assign(ln, Name(ln, key), value, decl=True)] if value is not None else []

    # types: read and dropped
    def angles(self):
        """Skip a balanced <...>."""
        self.need("<")
        depth = 1
        while depth:
            if self.tok.kind == "eof" or self.at(";") or self.at(")", "]", "}"):
                raise SourceError(f"unclosed < on line {self.tok.line}")
            if self.at("(", "[", "{"):
                self.i = self.pair.get(self.i, len(self.t) - 2)
            depth += self.at("<") - self.at(">")
            self.i += 1

    def type(self):
        self.eat("|", "&")
        while True:
            while self.at(*_TYPE_PREFIX) and (self.ahead().kind != "op" or self.same(self.ahead(), "(", "{", "[")):
                self.i += 1
            if self.at("<"):
                self.angles()
            if self.at("(", "[", "{"):
                call = self.at("(")
                self.i = self.pair.get(self.i, len(self.t) - 2) + 1
                if call and self.eat("=>"):
                    self.type()
            elif self.eat("-"):
                self.i += 1
            elif self.tok.kind in ("name", "str", "num"):
                self.i += 1
                while self.eat("."):
                    self.i += 1
                if self.at("<"):
                    self.angles()
                if self.at("is") and not self.tok.nl:
                    self.i += 1
                    self.type()
            else:
                raise SourceError(f"bad type on line {self.tok.line}")
            while self.at("[") and not self.tok.nl:
                self.i = self.pair.get(self.i, len(self.t) - 2) + 1
            if self.at("extends"):             # A extends B ? C : D
                self.i += 1
                self.type()
                if self.eat("?"):
                    self.type()
                    self.need(":")
                    self.type()
            if not self.eat("|", "&"):
                return

    # expressions
    def expr(self):
        e = self.assign()
        if self.at(","):
            items = [e]
            while self.eat(","):
                items.append(self.assign())
            return Many(e.line, items)
        return e

    def assign(self):
        if f := self.arrow():
            return f
        ln = self.tok.line
        if self.at("yield"):
            self.i += 1
            self.eat("*")
            if self.tok.nl or self.at(")", "]", "}", ";", ","):
                return Lit(ln)
            return Yield(ln, self.assign())
        left = self.cond()
        if self.tok.kind == "op" and self.tok.value in _ASSIGN:
            op = self.tok.value
            self.i += 1
            return Assign(ln, left, self.assign(), aug=op != "=")
        return left

    def cond(self):
        test = self.binary(0)
        if not self.at("?"):
            return test
        self.i += 1
        keep, self.in_cond = self.in_cond, True
        a = self.assign()
        self.in_cond = keep
        self.need(":")
        return IfExp(test.line, test, a, self.assign())

    def inside(self, close):
        """Comma-separated expressions up to `close`, holes and spreads allowed."""
        keep, self.in_cond = self.in_cond, False
        out = []
        while not self.eat(close):
            if self.eat(","):
                out.append(Lit(self.tok.line))
                continue
            self.eat("...")
            out.append(self.assign())
            if not self.eat(",") and not self.at(close):
                raise SourceError(f"expected , or {close} on line {self.tok.line}")
        self.in_cond = keep
        return out

    def arrow(self):
        start, ln = self.i, self.tok.line
        if self.at("async") and not self.ahead().nl and (
                self.ahead().kind == "name" or self.same(self.ahead(), "(", "<")):
            self.i += 1
        if self.tok.kind == "name" and self.same(self.ahead(), "=>"):
            params = [Param(Name(ln, self.ident()))]
            self.i += 1
            return self.arrow_body(ln, params)
        try:
            if self.ts and self.at("<"):
                self.angles()
            if self.at("("):
                after = self.t[min(self.pair.get(self.i, len(self.t) - 2) + 1, len(self.t) - 1)]
                if self.same(after, "=>") or (self.ts and self.same(after, ":")):
                    # In `a ? (b) : c => d` the colon belongs to the conditional, so a
                    # typed arrow there counts only if another colon follows it.
                    guess = self.in_cond and self.same(after, ":")
                    params, _ = self.params()
                    if self.eat(":"):
                        self.type()
                    if self.eat("=>"):
                        f = self.arrow_body(ln, params)
                        if not guess or self.at(":"):
                            return f
        except SourceError:
            pass
        self.i = start
        return None

    def arrow_body(self, ln, params):
        keep, self.in_cond = self.in_cond, False
        if self.at("{"):
            body = self.braces()
            self.in_cond = keep
        else:
            self.in_cond = keep
            value = self.assign()
            body = [Return(value.line, value)]
        return Func(ln, "<arrow>", params, body)

    def binary(self, floor):
        left = self.unary()
        while True:
            t = self.tok
            prec = _PREC.get(t.value) if t.kind in ("op", "name") else None
            if prec is None or prec < floor or (t.value in ("as", "satisfies") and (not self.ts or t.nl)):
                return left
            self.i += 1
            if t.value in ("<", ">"):          # shifts are lexed one character at a time
                while self.eat(t.value):
                    pass
                self.eat("<=", ">=")
            if t.value in ("as", "satisfies"):
                if not self.eat("const"):
                    self.type()
                continue
            right = self.binary(prec + 1)
            if t.value in ("==", "===", "!=", "!=="):
                left = Cmp(t.line, "==" if t.value[0] == "=" else "!=", left, right)
            elif t.value in ("<", ">", "<=", ">=", "instanceof", "in"):
                left = Cmp(t.line, "other", left, right)
            elif t.value == "&&":
                left = IfExp(t.line, left, right, None)
            else:
                left = Many(t.line, [left, right], concat=t.value == "+")

    def unary(self):
        ln = self.tok.line
        if self.at("typeof"):
            self.i += 1
            return Cmp(ln, "other", self.unary(), Lit(ln))
        if self.eat("await", "...") or self.eat("++", "--", "void", "delete", "+", "-", "~"):
            return self.unary()
        if self.eat("!"):
            return Many(ln, [self.unary()])
        if self.ts and self.at("<"):
            self.angles()
            return self.unary()
        return self.postfix(self.primary())

    def postfix(self, e, calls=True):
        while True:
            ln = self.tok.line
            if self.eat("."):
                e = Attr(ln, e, self.tok.value)
                self.i += 1
            elif self.eat("?."):
                if self.at("[", "("):
                    continue
                e = Attr(ln, e, self.tok.value)
                self.i += 1
            elif self.at("["):
                self.i += 1
                keys = self.inside("]")
                e = Index(ln, e, keys[-1] if keys else Lit(ln))
            elif calls and self.at("("):
                self.i += 1
                e = Call(ln, e, self.inside(")"))
            elif self.ts and self.at("!") and not self.tok.nl:
                self.i += 1
            elif self.ts and calls and self.at("<"):
                save = self.i
                try:
                    self.angles()
                except SourceError:
                    self.i = save
                    return e
                if not self.at("("):
                    self.i = save
                    return e
            elif self.at("++", "--") and not self.tok.nl:
                self.i += 1
            else:
                return e

    def primary(self):
        t, ln = self.tok, self.tok.line
        if t.kind in ("str", "re"):
            self.i += 1
            return Lit(ln, t.value)
        if t.kind == "num":
            self.i += 1
            return Lit(ln)
        if t.kind == "name":
            if t.value == "function" or (t.value == "async" and self.same(self.ahead(), "function")):
                self.eat("async")
                return self.function()
            if t.value == "class":
                return self.class_()
            if t.value == "new":
                return self.new(ln)
            if t.value in _BEFORE_EXPR - {"of", "default"} or t.value in ("const", "if", "for", "while"):
                raise SourceError(f"unexpected {t.value!r} on line {ln}")
            self.i += 1
            if t.value in ("null", "true", "false", "undefined"):
                return Lit(ln)
            return Name(ln, t.value)
        if self.at("("):
            self.i += 1
            items = self.inside(")")
            return items[0] if len(items) == 1 else Many(ln, items)
        if self.at("["):
            self.i += 1
            return Many(ln, self.inside("]"))
        if self.at("{"):
            return self.object(ln)
        raise SourceError(f"unexpected {t.value!r} on line {ln}")

    def new(self, ln):
        self.i += 1
        if self.eat("."):                  # new.target
            self.i += 1
            return Lit(ln)
        callee = self.postfix(self.primary(), calls=False)
        if self.ts and self.at("<"):
            self.angles()
        args = self.inside(")") if self.eat("(") else []
        return Call(ln, callee, args, new=True)

    def object(self, ln):
        self.need("{")
        keep, self.in_cond = self.in_cond, False
        pairs = []
        while not self.eat("}"):
            if self.eat("..."):
                pairs.append((None, self.assign()))
            else:
                pairs.append(self.member_pair())
            if not self.eat(",") and not self.at("}"):
                raise SourceError(f"bad object on line {self.tok.line}")
        self.in_cond = keep
        return Obj(ln, pairs)

    def member_pair(self):
        ln = self.tok.line
        while self.at("async", "get", "set") and not self.same(self.ahead(), "(", ":", ",", "}", "=", "<"):
            self.i += 1
        self.eat("*")
        if self.eat("["):
            keys, key = self.inside("]"), None
            if len(keys) == 1 and isinstance(keys[0], Lit):
                key = keys[0].value
        else:
            key = self.tok.value
            if self.tok.kind == "op":
                raise SourceError(f"bad object key on line {ln}")
            self.i += 1
        if self.at("(", "<"):
            return key, self.rest_of_function(ln, key or "")
        if self.eat(":"):
            return key, self.assign()
        value = Name(ln, key)
        if self.eat("="):                  # a default inside a pattern
            self.assign()
        return key, value
