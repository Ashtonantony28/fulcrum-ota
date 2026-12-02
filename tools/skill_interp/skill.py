"""A small SKILL interpreter and linter for checking Fulcrum's SKILL code offline.

Cadence SKILL only runs inside Virtuoso, so this module gives the cloud flow a
way to (1) parse every .il/.ocn file with SKILL's real syntax rules (C-style
calls `f(a b)`, infix operators, `->`/`~>`, quoted lists, Lisp forms), (2) lint
them (unbalanced brackets, unknown functions, locals assigned without being
declared), and (3) *execute* the layout generators against a mock database
layer that records every dbCreateRect/dbCreateLabel/... call.  The recorded
shapes are streamed to GDS so Magic can DRC/extract what the SKILL draws.

It implements the subset of SKILL used in skill/; it is not a full SKILL
implementation.  Passing here means the syntax, the control flow and the
geometry are right.  Whether every Virtuoso API name/argument order matches the
installed IC release is confirmed only by loading the files in the CIW.
"""
from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass, field

# =========================================================================== lexer
@dataclass
class Tok:
    kind: str      # num str sym op lp rp quote key eof
    val: object
    line: int
    ws_before: bool
    ws_after: bool = False


OPS = ["->", "~>", "==", "!=", "<=", ">=", "&&", "||", "**", "<", ">", "+", "-", "*", "/", "=", "!", ":"]
SYM_RE = re.compile(r"[A-Za-z_@\\][A-Za-z0-9_?@.]*")
NUM_RE = re.compile(r"(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?")


class SkillSyntaxError(Exception):
    pass


def lex(src: str, fname="<src>") -> list[Tok]:
    toks: list[Tok] = []
    i, n, line = 0, len(src), 1
    ws = True
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1; i += 1; ws = True; continue
        if c in " \t\r":
            i += 1; ws = True; continue
        if c == ";":
            while i < n and src[i] != "\n":
                i += 1
            ws = True; continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                raise SkillSyntaxError(f"{fname}:{line}: unterminated /* comment")
            line += src.count("\n", i, j); i = j + 2; ws = True; continue
        if toks:
            toks[-1].ws_after = ws
        if c == '"':
            j = i + 1; buf = []
            while j < n and src[j] != '"':
                if src[j] == "\\" and j + 1 < n:
                    esc = src[j + 1]
                    buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(esc, esc)); j += 2; continue
                if src[j] == "\n":
                    line += 1
                buf.append(src[j]); j += 1
            if j >= n:
                raise SkillSyntaxError(f"{fname}:{line}: unterminated string")
            toks.append(Tok("str", "".join(buf), line, ws)); i = j + 1; ws = False; continue
        if c == "(":
            toks.append(Tok("lp", "(", line, ws)); i += 1; ws = False; continue
        if c == ")":
            toks.append(Tok("rp", ")", line, ws)); i += 1; ws = False; continue
        if c == "'":
            toks.append(Tok("quote", "'", line, ws)); i += 1; ws = False; continue
        if c == "?" and i + 1 < n and (src[i + 1].isalpha() or src[i + 1] == "_"):
            m = SYM_RE.match(src, i + 1)
            toks.append(Tok("key", m.group(0), line, ws)); i = m.end(); ws = False; continue
        m = NUM_RE.match(src, i)
        if m and (c.isdigit() or (c == "." and i + 1 < n and src[i + 1].isdigit())):
            txt = m.group(0)
            val = float(txt) if any(ch in txt for ch in ".eE") else int(txt)
            toks.append(Tok("num", val, line, ws)); i = m.end(); ws = False; continue
        m = SYM_RE.match(src, i)
        if m:
            toks.append(Tok("sym", m.group(0), line, ws)); i = m.end(); ws = False; continue
        for op in OPS:
            if src.startswith(op, i):
                toks.append(Tok("op", op, line, ws)); i += len(op); ws = False; break
        else:
            raise SkillSyntaxError(f"{fname}:{line}: unexpected character {c!r}")
    if toks:
        toks[-1].ws_after = True
    toks.append(Tok("eof", None, line, True, True))
    return toks


# =========================================================================== AST
@dataclass
class Node:
    line: int


@dataclass
class Num(Node):
    v: object


@dataclass
class Str(Node):
    v: str


@dataclass
class Var(Node):
    name: str


@dataclass
class Quote(Node):
    datum: object


@dataclass
class Call(Node):
    fn: str
    args: list


@dataclass
class Lisp(Node):          # ( a b c ) -- several forms in parentheses
    items: list


@dataclass
class Group(Node):         # ( expr )
    expr: Node


@dataclass
class BinOp(Node):
    op: str
    a: Node
    b: Node


@dataclass
class Unary(Node):
    op: str
    a: Node


@dataclass
class Prop(Node):
    obj: Node
    name: str
    arrow: str


@dataclass
class Key(Node):
    name: str


class Sym:
    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name

    def __eq__(self, o):
        return isinstance(o, Sym) and o.name == self.name

    def __hash__(self):
        return hash(("sym", self.name))

    def __repr__(self):
        return self.name


BP = {"=": 1, "||": 2, "&&": 3, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7,
      "+": 9, "-": 9, "*": 10, "/": 10, "**": 12, ":": 5}


class Parser:
    def __init__(self, toks, fname):
        self.t = toks
        self.i = 0
        self.f = fname

    def peek(self, k=0):
        return self.t[self.i + k]

    def next(self):
        tk = self.t[self.i]; self.i += 1; return tk

    def err(self, msg, tk=None):
        tk = tk or self.peek()
        raise SkillSyntaxError(f"{self.f}:{tk.line}: {msg}")

    def program(self):
        out = []
        while self.peek().kind != "eof":
            if self.peek().kind == "rp":
                self.err("unbalanced ')'")
            out.append(self.expr(0))
        return out

    def datum(self):
        tk = self.next()
        if tk.kind == "lp":
            items = []
            while self.peek().kind != "rp":
                if self.peek().kind == "eof":
                    self.err("unbalanced '(' in quoted list", tk)
                items.append(self.datum())
            self.next()
            return items
        if tk.kind == "num" or tk.kind == "str":
            return tk.val
        if tk.kind == "sym":
            if tk.val == "nil":
                return None
            if tk.val == "t":
                return True
            return Sym(tk.val)
        if tk.kind == "op" and tk.val == "-" and self.peek().kind == "num":
            return -self.next().val
        if tk.kind == "quote":
            return [Sym("quote"), self.datum()]
        self.err(f"bad quoted datum {tk.val!r}", tk)

    def primary(self, in_args):
        tk = self.next()
        if tk.kind == "num":
            return Num(tk.line, tk.val)
        if tk.kind == "str":
            return Str(tk.line, tk.val)
        if tk.kind == "key":
            return Key(tk.line, tk.val)
        if tk.kind == "quote":
            return Quote(tk.line, self.datum())
        if tk.kind == "sym":
            nx = self.peek()
            if nx.kind == "lp" and not nx.ws_before:
                self.next()
                args = []
                while self.peek().kind != "rp":
                    if self.peek().kind == "eof":
                        self.err(f"unbalanced '(' in call to {tk.val}", tk)
                    args.append(self.expr(0, in_args=True))
                self.next()
                return Call(tk.line, tk.val, args)
            return Var(tk.line, tk.val)
        if tk.kind == "lp":
            items = []
            while self.peek().kind != "rp":
                if self.peek().kind == "eof":
                    self.err("unbalanced '('", tk)
                items.append(self.expr(0, in_args=True))
            self.next()
            if len(items) == 1:
                return Group(tk.line, items[0])
            return Lisp(tk.line, items)
        if tk.kind == "op" and tk.val in ("-", "!", "+"):
            a = self.expr(11, in_args)
            return Unary(tk.line, tk.val, a)
        self.err(f"unexpected token {tk.val!r}", tk)

    def expr(self, min_bp, in_args=False):
        left = self.primary(in_args)
        while True:
            tk = self.peek()
            if tk.kind != "op":
                break
            op = tk.val
            if op in ("->", "~>"):
                self.next()
                nm = self.next()
                if nm.kind != "sym":
                    self.err(f"expected property name after {op}", nm)
                left = Prop(tk.line, left, nm.val, op)
                continue
            if op not in BP:
                break
            # inside an argument list, " -x" (space before, none after) starts a new argument
            if in_args and op in ("-", "+") and tk.ws_before and not tk.ws_after:
                break
            bp = BP[op]
            if bp < min_bp:
                break
            self.next()
            right = self.expr(bp if op == "=" else bp + 1, in_args)
            left = BinOp(tk.line, op, left, right)
        return left


def parse(src, fname="<src>"):
    return Parser(lex(src, fname), fname).program()


# =========================================================================== runtime
class SkillError(Exception):
    pass


class ReturnSignal(Exception):
    def __init__(self, v):
        self.v = v


@dataclass
class Proc:
    name: str
    params: list          # (name, default_node_or_None, kind)  kind: req|opt|key|rest
    body: list
    env: "Env | None" = None


class DbObj:
    """Mock database object (cellview, shape, net, term, instance...)."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def get(self, k):
        return self.__dict__.get(k)

    def __repr__(self):
        return f"db:{self.__dict__.get('objType', 'obj')}"


class Env:
    def __init__(self, parent=None):
        self.v = {}
        self.parent = parent

    def lookup(self, name):
        e = self
        while e:
            if name in e.v:
                return e
            e = e.parent
        return None


def truthy(x):
    return not (x is None or x is False or (isinstance(x, list) and len(x) == 0))


def skill_repr(x):
    if x is None:
        return "nil"
    if x is True:
        return "t"
    if isinstance(x, str):
        return '"' + x + '"'
    if isinstance(x, float):
        return ("%g" % x) if abs(x) >= 1e-4 or x == 0 else "%g" % x
    if isinstance(x, list):
        return "(" + " ".join(skill_repr(e) for e in x) + ")"
    return str(x)


def to_list(x):
    if x is None:
        return []
    if isinstance(x, list):
        return x
    raise SkillError(f"expected a list, got {skill_repr(x)}")


def fmt(fmtstr, args):
    out, ai, i = [], 0, 0
    while i < len(fmtstr):
        c = fmtstr[i]
        if c != "%":
            out.append(c); i += 1; continue
        m = re.match(r"%([-+ 0#]*\d*(?:\.\d+)?)([dfgsLnPe%x])", fmtstr[i:])
        if not m:
            out.append(c); i += 1; continue
        flags, conv = m.group(1), m.group(2)
        i += m.end()
        if conv == "%":
            out.append("%"); continue
        a = args[ai] if ai < len(args) else None
        ai += 1
        if conv in "LP":
            out.append(skill_repr(a))
        elif conv == "n":
            out.append(str(a))
        elif conv == "d":
            if not isinstance(a, (int, float)) or isinstance(a, bool):
                raise SkillError(f"format %d given {skill_repr(a)}")
            out.append(("%" + flags + "d") % int(a))
        elif conv == "s":
            if not isinstance(a, (str, Sym)):
                raise SkillError(f"format %s given {skill_repr(a)}")
            out.append(("%" + flags + "s") % (a if isinstance(a, str) else a.name))
        else:
            out.append(("%" + flags + conv) % float(a))
    return "".join(out)


class Interp:
    def __init__(self):
        self.g = Env()
        self.out = sys.stdout
        self.shapes = []           # every dbCreateRect etc.
        self.labels = []
        self.pcells = {}
        self.ports = {}
        self.ports_n = 0
        self.edit_cv = None
        self.selset = []
        self.called = set()
        self._install()

    # ------------------------------------------------------------ evaluation
    def run(self, src, fname="<src>"):
        res = None
        for node in parse(src, fname):
            res = self.ev(node, self.g)
        return res

    def ev(self, n, env):
        t = type(n)
        if t is Num or t is Str:
            return n.v
        if t is Var:
            if n.name == "nil":
                return None
            if n.name == "t":
                return True
            e = env.lookup(n.name)
            if e is None:
                raise SkillError(f"line {n.line}: unbound variable {n.name}")
            return e.v[n.name]
        if t is Quote:
            return n.datum
        if t is Group:
            return self.ev(n.expr, env)
        if t is Lisp:
            if isinstance(n.items[0], Var):
                return self.call(Call(n.line, n.items[0].name, n.items[1:]), env)
            res = None
            for it in n.items:
                res = self.ev(it, env)
            return res
        if t is Call:
            return self.call(n, env)
        if t is BinOp:
            return self.binop(n, env)
        if t is Unary:
            a = self.ev(n.a, env)
            if n.op == "-":
                return -a
            if n.op == "+":
                return a
            return True if not truthy(a) else None
        if t is Prop:
            obj = self.ev(n.obj, env)
            return self.getprop(obj, n.name, n.arrow)
        if t is Key:
            return Sym("?" + n.name)
        raise SkillError(f"cannot evaluate {n}")

    def getprop(self, obj, name, arrow="->"):
        if obj is None:
            return None
        if isinstance(obj, list):
            if arrow == "~>" and (not obj or obj[0] is not None):
                return [self.getprop(o, name, "~>") for o in obj]
            # disembodied property list: (nil key val key val ...)
            for k in range(1, len(obj) - 1, 2):
                if isinstance(obj[k], Sym) and obj[k].name == name:
                    return obj[k + 1]
            return None
        if isinstance(obj, DbObj):
            return obj.get(name)
        raise SkillError(f"cannot take ->{name} of {skill_repr(obj)}")

    def setprop(self, obj, name, val):
        if isinstance(obj, DbObj):
            setattr(obj, name, val); return val
        if isinstance(obj, list) and obj and obj[0] is None:
            for k in range(1, len(obj) - 1, 2):
                if isinstance(obj[k], Sym) and obj[k].name == name:
                    obj[k + 1] = val; return val
            obj.extend([Sym(name), val]); return val
        raise SkillError(f"cannot set ->{name} on {skill_repr(obj)}")

    def assign(self, target, val, env):
        if isinstance(target, Var):
            e = env.lookup(target.name)
            (e or self.g).v[target.name] = val
            return val
        if isinstance(target, Prop):
            return self.setprop(self.ev(target.obj, env), target.name, val)
        raise SkillError(f"line {target.line}: cannot assign to {target}")

    def binop(self, n, env):
        op = n.op
        if op == "=":
            return self.assign(n.a, self.ev(n.b, env), env)
        if op == "&&":
            a = self.ev(n.a, env)
            return self.ev(n.b, env) if truthy(a) else None
        if op == "||":
            a = self.ev(n.a, env)
            return a if truthy(a) else self.ev(n.b, env)
        a, b = self.ev(n.a, env), self.ev(n.b, env)
        try:
            if op == "+": return a + b
            if op == "-": return a - b
            if op == "*": return a * b
            if op == "/":
                if isinstance(a, int) and isinstance(b, int):
                    return int(a / b)            # SKILL integer division truncates
                return a / b
            if op == "**": return a ** b
            if op == "==": return True if self.equal(a, b) else None
            if op == "!=": return None if self.equal(a, b) else True
            if op == "<": return True if a < b else None
            if op == ">": return True if a > b else None
            if op == "<=": return True if a <= b else None
            if op == ">=": return True if a >= b else None
        except TypeError as e:
            raise SkillError(f"line {n.line}: {skill_repr(a)} {op} {skill_repr(b)}: {e}")
        raise SkillError(f"line {n.line}: operator {op} not supported")

    @staticmethod
    def equal(a, b):
        if a is None and b == []:
            return True
        if b is None and a == []:
            return True
        return a == b

    # ------------------------------------------------------------ calls
    def call(self, n: Call, env):
        fn = n.fn
        self.called.add(fn)
        sf = SPECIAL.get(fn)
        if sf:
            return sf(self, n, env)
        target = self.g.v.get(("fn", fn))
        if target is None:
            raise SkillError(f"line {n.line}: undefined function {fn}")
        # evaluate args, collecting ?key value pairs
        pos, kw = [], {}
        it = iter(n.args)
        for a in it:
            if isinstance(a, Key):
                kw[a.name] = self.ev(next(it), env)
            else:
                pos.append(self.ev(a, env))
        if isinstance(target, Proc):
            return self.apply(target, pos, kw, n.line)
        try:
            return target(self, *pos, **kw) if kw else target(self, *pos)
        except SkillError:
            raise
        except ReturnSignal:
            raise
        except TypeError as e:
            raise SkillError(f"line {n.line}: {fn}: {e}")

    def apply(self, p: Proc, pos, kw, line=0):
        env = Env(p.env or self.g)
        pi = 0
        for name, default, kind in p.params:
            if kind == "req":
                if pi >= len(pos):
                    raise SkillError(f"line {line}: {p.name}: too few arguments")
                env.v[name] = pos[pi]; pi += 1
            elif kind == "opt":
                if pi < len(pos):
                    env.v[name] = pos[pi]; pi += 1
                else:
                    env.v[name] = self.ev(default, env) if default is not None else None
            elif kind == "key":
                env.v[name] = kw[name] if name in kw else (self.ev(default, env) if default is not None else None)
            elif kind == "rest":
                env.v[name] = pos[pi:] or None; pi = len(pos)
        if pi < len(pos):
            raise SkillError(f"line {line}: {p.name}: too many arguments ({len(pos)})")
        res = None
        for b in p.body:
            res = self.ev(b, env)
        return res

    def callable_value(self, f):
        """Turn a lambda / symbol / Proc into a Python callable."""
        if isinstance(f, Proc):
            return lambda *a: self.apply(f, list(a), {})
        if isinstance(f, Sym):
            tgt = self.g.v.get(("fn", f.name))
            if isinstance(tgt, Proc):
                return lambda *a: self.apply(tgt, list(a), {})
            return lambda *a: tgt(self, *a)
        raise SkillError(f"not a function: {skill_repr(f)}")

    # ------------------------------------------------------------ builtins
    def _install(self):
        g = self.g.v
        for name, f in BUILTINS.items():
            g[("fn", name)] = f
        g["poport"] = sys.stdout
        g["stdout"] = sys.stdout


# --------------------------------------------------------------------------- special forms
def parse_params(nodes):
    params, kind = [], "req"
    for p in nodes:
        if isinstance(p, Var) and p.name.startswith("@"):
            kind = {"@optional": "opt", "@key": "key", "@rest": "rest"}.get(p.name)
            if kind is None:
                raise SkillError(f"unknown parameter marker {p.name}")
            continue
        if isinstance(p, Var):
            params.append((p.name, None, kind))
        elif isinstance(p, (Lisp,)) and isinstance(p.items[0], Var):
            params.append((p.items[0].name, p.items[1] if len(p.items) > 1 else None, kind))
        elif isinstance(p, Group) and isinstance(p.expr, Var):
            params.append((p.expr.name, None, kind))
        elif isinstance(p, Call):         # (x 1) written as x(1)? not valid; keep for safety
            params.append((p.fn, p.args[0] if p.args else None, kind))
        else:
            raise SkillError(f"bad parameter {p}")
    return params


def binding_list(node):
    """let((a (b 1)) ...) -> [(name, init_node_or_None)]"""
    if isinstance(node, Group):
        items = [node.expr]
    elif isinstance(node, Lisp):
        items = node.items
    elif isinstance(node, Var) and node.name == "nil":
        items = []
    else:
        raise SkillError(f"line {node.line}: bad binding list")
    out = []
    for it in items:
        if isinstance(it, Var):
            out.append((it.name, None))
        elif isinstance(it, Lisp) and isinstance(it.items[0], Var):
            out.append((it.items[0].name, it.items[1]))
        elif isinstance(it, Group) and isinstance(it.expr, Var):
            out.append((it.expr.name, None))
        else:
            raise SkillError(f"line {node.line}: bad binding {it}")
    return out


def sf_procedure(I, n, env):
    head = n.args[0]
    if not isinstance(head, Call):
        raise SkillError(f"line {n.line}: procedure needs name(args)")
    p = Proc(head.fn, parse_params(head.args), n.args[1:], None)
    I.g.v[("fn", head.fn)] = p
    return Sym(head.fn)


def sf_lambda(I, n, env):
    head = n.args[0]
    if isinstance(head, Group):
        params = parse_params([head.expr])
    elif isinstance(head, Lisp):
        params = parse_params(head.items)
    else:
        params = []
    return Proc("lambda", params, n.args[1:], env)


def sf_let(I, n, env):
    e = Env(env)
    for name, init in binding_list(n.args[0]):
        e.v[name] = I.ev(init, env) if init is not None else None
    res = None
    for b in n.args[1:]:
        res = I.ev(b, e)
    return res


def sf_prog(I, n, env):
    try:
        return sf_let(I, n, env)
    except ReturnSignal as r:
        return r.v


def sf_return(I, n, env):
    raise ReturnSignal(I.ev(n.args[0], env) if n.args else None)


def sf_progn(I, n, env):
    res = None
    for b in n.args:
        res = I.ev(b, env)
    return res


def sf_if(I, n, env):
    cond = I.ev(n.args[0], env)
    rest = n.args[1:]
    names = [a.name if isinstance(a, Var) else None for a in rest]
    if "then" in names or "else" in names:
        ti = names.index("then") if "then" in names else -1
        ei = names.index("else") if "else" in names else len(rest)
        then_b = rest[ti + 1:ei]
        else_b = rest[ei + 1:] if ei < len(rest) else []
    else:
        if len(rest) > 2:
            raise SkillError(f"line {n.line}: if() with more than two branches needs then/else")
        then_b = rest[:1]
        else_b = rest[1:2]
    res = None
    for b in (then_b if truthy(cond) else else_b):
        res = I.ev(b, env)
    return res


def sf_when(I, n, env):
    if truthy(I.ev(n.args[0], env)):
        return sf_progn(I, Call(n.line, "progn", n.args[1:]), env)
    return None


def sf_unless(I, n, env):
    if not truthy(I.ev(n.args[0], env)):
        return sf_progn(I, Call(n.line, "progn", n.args[1:]), env)
    return None


def clause_items(c):
    if isinstance(c, Lisp):
        return c.items
    if isinstance(c, Group):
        return [c.expr]
    if isinstance(c, Call):        # (t x) parsed oddly? keep generic
        return [Var(c.line, c.fn)] + c.args
    raise SkillError(f"line {c.line}: bad cond/case clause")


def sf_cond(I, n, env):
    for c in n.args:
        items = clause_items(c)
        v = I.ev(items[0], env)
        if truthy(v):
            res = v
            for b in items[1:]:
                res = I.ev(b, env)
            return res
    return None


def sf_case(I, n, env):
    key = I.ev(n.args[0], env)
    for c in n.args[1:]:
        items = clause_items(c)
        h = items[0]
        hv = True if isinstance(h, Var) and h.name == "t" else I.ev(h, env) if not isinstance(h, Var) else h.name
        match = hv is True or I.equal(hv, key) or (isinstance(hv, list) and key in hv)
        if match:
            res = None
            for b in items[1:]:
                res = I.ev(b, env)
            return res
    return None


def sf_foreach(I, n, env):
    var = n.args[0]
    if not isinstance(var, Var):
        raise SkillError(f"line {n.line}: foreach needs a loop variable")
    lst = to_list(I.ev(n.args[1], env))
    e = Env(env)
    for item in list(lst):
        e.v[var.name] = item
        for b in n.args[2:]:
            I.ev(b, e)
    return lst or None


def sf_for(I, n, env):
    var = n.args[0]
    lo, hi = I.ev(n.args[1], env), I.ev(n.args[2], env)
    e = Env(env)
    i = lo
    while i <= hi:
        e.v[var.name] = i
        for b in n.args[3:]:
            I.ev(b, e)
        i += 1
    return True


def sf_while(I, n, env):
    guard = 0
    while truthy(I.ev(n.args[0], env)):
        for b in n.args[1:]:
            I.ev(b, env)
        guard += 1
        if guard > 10_000_000:
            raise SkillError("while: runaway loop")
    return True


def sf_setq(I, n, env):
    return I.assign(n.args[0], I.ev(n.args[1], env), env)


def sf_and(I, n, env):
    res = True
    for a in n.args:
        res = I.ev(a, env)
        if not truthy(res):
            return None
    return res


def sf_or(I, n, env):
    for a in n.args:
        v = I.ev(a, env)
        if truthy(v):
            return v
    return None


def sf_quote(I, n, env):
    a = n.args[0]
    return Sym(a.name) if isinstance(a, Var) else I.ev(a, env)


def sf_pcDefinePCell(I, n, env):
    """Mock: evaluate the PCell body once with the default (or overridden) params."""
    master = I.ev(n.args[0], env)
    lib, cell, view = master
    specs = n.args[1]
    items = specs.items if isinstance(specs, Lisp) else [specs.expr]
    e = Env(env)
    overrides = I.g.v.get("__pcell_overrides__") or {}
    names = []
    for it in items:
        it_items = it.items if isinstance(it, Lisp) else [it.expr]
        name = it_items[0].name
        names.append(name)
        e.v[name] = overrides.get(name, I.ev(it_items[-1], env))
    cv = new_cellview(I, getattr(lib, "name", "lib"), cell, view)
    e.v["pcCellView"] = cv
    for b in n.args[2:]:
        I.ev(b, e)
    I.pcells[cell] = dict(cv=cv, params=names)
    return cv


SPECIAL = {
    "procedure": sf_procedure, "defun": sf_procedure, "lambda": sf_lambda,
    "let": sf_let, "prog": sf_prog, "return": sf_return, "progn": sf_progn,
    "if": sf_if, "when": sf_when, "unless": sf_unless, "cond": sf_cond, "case": sf_case,
    "foreach": sf_foreach, "for": sf_for, "while": sf_while, "setq": sf_setq,
    "and": sf_and, "or": sf_or, "quote": sf_quote, "pcDefinePCell": sf_pcDefinePCell,
}


# --------------------------------------------------------------------------- builtin functions
def _cxr(path):
    def f(I, x):
        for ch in reversed(path):
            x = to_list(x)
            if not x:
                return None
            x = x[0] if ch == "a" else (x[1:] or None)
        return x
    return f


def new_cellview(I, lib, cell, view):
    return DbObj(objType="cellView", libName=lib, cellName=cell, viewName=view,
                 shapes=[], instances=[], nets=[], terminals=[])


def b_dbCreateRect(I, cv, lpp, bbox):
    if not (isinstance(lpp, list) and len(lpp) == 2 and all(isinstance(s, str) for s in lpp)):
        raise SkillError(f"dbCreateRect: bad layer-purpose {skill_repr(lpp)}")
    (x1, y1), (x2, y2) = bbox
    if x2 <= x1 or y2 <= y1:
        raise SkillError(f"dbCreateRect: empty or inverted box {skill_repr(bbox)}")
    r = DbObj(objType="rect", layerName=lpp[0], purpose=lpp[1], lpp=lpp, bBox=bbox, cellView=cv)
    cv.shapes.append(r)
    I.shapes.append(r)
    return r


def b_dbCreateLabel(I, cv, lpp, pt, text, just, orient, font, height):
    lab = DbObj(objType="label", lpp=lpp, xy=pt, theLabel=text, justify=just, orient=orient, height=height)
    cv.shapes.append(lab)
    I.labels.append(lab)
    return lab


def b_dbMakeNet(I, cv, name):
    for n in cv.nets:
        if n.name == name:
            return n
    net = DbObj(objType="net", name=name, cellView=cv, pins=[])
    cv.nets.append(net)
    return net


def b_dbFindTermByName(I, cv, name):
    for t in cv.terminals:
        if t.name == name:
            return t
    return None


def b_dbCreateTerm(I, net, name, direction):
    t = DbObj(objType="term", name=name, net=net, direction=direction)
    net.cellView.terminals.append(t)
    return t


def b_dbCreatePin(I, net, fig, *rest):
    p = DbObj(objType="pin", net=net, fig=fig)
    net.pins.append(p)
    return p


def b_sprintf(I, port, f, *args):
    s = fmt(f, args)
    return s


def b_printf(I, f, *args):
    I.out.write(fmt(f, args)); return True


def b_fprintf(I, port, f, *args):
    port.write(fmt(f, args)); return True


def b_outfile(I, name, *mode):
    try:
        return open(name, "w")
    except OSError:
        return None


def b_close(I, port):
    port.close(); return True


def b_parseString(I, s, sep=" \t\n"):
    if sep == "":
        return list(s) or None
    parts = re.split("[" + re.escape(sep) + "]+", s)
    return [p for p in parts if p] or None


def b_substring(I, s, start, length=None):
    st = start - 1 if start > 0 else len(s) + start
    return s[st:] if length is None else s[st:st + length]


def b_error(I, f, *args):
    raise SkillError("error(): " + fmt(f, args).strip())


def b_nth(I, k, lst):
    lst = to_list(lst)
    return lst[k] if 0 <= k < len(lst) else None


def b_last(I, lst):
    lst = to_list(lst)
    return [lst[-1]] if lst else None


def b_append(I, a, b):
    return (to_list(a) + to_list(b)) or None


def b_append1(I, a, x):
    return to_list(a) + [x]


def b_cons(I, x, lst):
    return [x] + to_list(lst)


def b_assoc(I, key, alist):
    for e in to_list(alist):
        if isinstance(e, list) and e and I.equal(e[0], key):
            return e
    return None


def b_remove(I, x, lst):
    return [e for e in to_list(lst) if not I.equal(e, x)] or None


def b_member(I, x, lst):
    lst = to_list(lst)
    for i, e in enumerate(lst):
        if I.equal(e, x):
            return lst[i:]
    return None


def b_mapcar(I, f, lst):
    fn = I.callable_value(f)
    return [fn(e) for e in to_list(lst)] or None


def b_sort(I, lst, cmp):
    import functools
    fn = I.callable_value(cmp)
    return sorted(to_list(lst), key=functools.cmp_to_key(lambda a, b: -1 if truthy(fn(a, b)) else 1)) or None


def b_get(I, obj, key):
    return I.getprop(obj, key.name if isinstance(key, Sym) else key)


def b_round(I, x):
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def b_fix(I, x):
    return int(x)


def b_rexMatchp(I, pat, s):
    return True if re.search(pat, s) else None


def b_ddGetObj(I, lib, *rest):
    return DbObj(objType="ddLib", name=lib)


def b_geGetEditCellView(I, *rest):
    return I.edit_cv


def b_geGetSelSet(I, *rest):
    return I.selset or None


def b_evenp(I, x):
    return True if x % 2 == 0 else None


def b_oddp(I, x):
    return True if x % 2 == 1 else None


def pred(f):
    return lambda I, *a: True if f(*a) else None


BUILTINS = {
    "list": lambda I, *a: list(a) or None,
    "car": _cxr("a"), "cdr": _cxr("d"), "cadr": _cxr("ad"), "caddr": _cxr("add"),
    "caar": _cxr("aa"), "cadar": _cxr("ada"), "caadr": _cxr("aad"), "cadadr": _cxr("adad"),
    "cddr": _cxr("dd"), "nth": b_nth, "last": b_last, "length": lambda I, x: len(to_list(x)),
    "append": b_append, "append1": b_append1, "cons": b_cons, "reverse": lambda I, x: list(reversed(to_list(x))) or None,
    "assoc": b_assoc, "remove": b_remove, "member": b_member, "mapcar": b_mapcar, "sort": b_sort,
    "get": b_get, "sprintf": b_sprintf, "printf": b_printf, "fprintf": b_fprintf,
    "outfile": b_outfile, "close": b_close, "strcat": lambda I, *a: "".join(a),
    "substring": b_substring, "strlen": lambda I, s: len(s), "parseString": b_parseString,
    "rexMatchp": b_rexMatchp, "alphalessp": pred(lambda a, b: a < b),
    "abs": lambda I, x: abs(x), "min": lambda I, *a: min(a), "max": lambda I, *a: max(a),
    "round": b_round, "fix": b_fix, "float": lambda I, x: float(x), "sqrt": lambda I, x: math.sqrt(x),
    "floor": lambda I, x: math.floor(x), "ceiling": lambda I, x: math.ceil(x),
    "mod": lambda I, a, b: a % b, "evenp": b_evenp, "oddp": b_oddp,
    "null": pred(lambda x: not truthy(x)), "listp": pred(lambda x: x is None or isinstance(x, list)),
    "stringp": pred(lambda x: isinstance(x, str)), "numberp": pred(lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)),
    "equal": pred(lambda a, b: Interp.equal(a, b)), "eq": pred(lambda a, b: a is b or a == b),
    "error": b_error, "warn": lambda I, f, *a: I.out.write("*WARNING* " + fmt(f, a)) and None,
    "println": lambda I, x: I.out.write(skill_repr(x) + "\n") and None,
    "dbCreateRect": b_dbCreateRect, "dbCreateLabel": b_dbCreateLabel, "dbMakeNet": b_dbMakeNet,
    "dbFindTermByName": b_dbFindTermByName, "dbCreateTerm": b_dbCreateTerm, "dbCreatePin": b_dbCreatePin,
    "ddGetObj": b_ddGetObj, "geGetEditCellView": b_geGetEditCellView, "geGetSelSet": b_geGetSelSet,
}

# Virtuoso / OCEAN functions that the linter accepts by name but the mock does not run.
KNOWN_EXTERNAL = {
    "simulator", "design", "resultsDir", "modelFile", "desVar", "temp", "analysis", "save", "run",
    "selectResult", "v", "value", "dB20", "unityGainFreq", "phaseMargin", "slewRate",
    "dbOpenCellViewByType", "dbSave", "dbClose", "hiGetCurrentWindow", "leHiCreateInst",
}


# =========================================================================== linter
@dataclass
class LintMsg:
    file: str
    line: int
    level: str
    msg: str

    def __str__(self):
        return f"{self.file}:{self.line}: {self.level}: {self.msg}"


def lint(files: dict[str, str]) -> list[LintMsg]:
    msgs: list[LintMsg] = []
    asts = {}
    for f, src in files.items():
        try:
            asts[f] = parse(src, f)
        except SkillSyntaxError as e:
            msgs.append(LintMsg(f, 0, "error", str(e)))
    defined = set(BUILTINS) | set(SPECIAL) | KNOWN_EXTERNAL
    globals_ = set()
    for f, ast in asts.items():
        for node in ast:
            if isinstance(node, Call) and node.fn in ("procedure", "defun"):
                defined.add(node.args[0].fn)
            if isinstance(node, BinOp) and node.op == "=" and isinstance(node.a, Var):
                globals_.add(node.a.name)

    def walk(node, scope, f, in_proc):
        if isinstance(node, list):
            for x in node:
                walk(x, scope, f, in_proc)
            return
        if isinstance(node, Call):
            fn = node.fn
            if fn not in defined:
                msgs.append(LintMsg(f, node.line, "error", f"unknown function {fn}()"))
            if fn in ("procedure", "defun"):
                ps = {p[0] for p in parse_params(node.args[0].args)}
                walk(node.args[1:], scope | ps, f, True)
                return
            if fn in ("let", "prog"):
                names = {b[0] for b in binding_list(node.args[0])}
                for _, init in binding_list(node.args[0]):
                    if init is not None:
                        walk(init, scope, f, in_proc)
                walk(node.args[1:], scope | names, f, in_proc)
                return
            if fn == "lambda":
                head = node.args[0]
                ps = parse_params([head.expr] if isinstance(head, Group) else head.items if isinstance(head, Lisp) else [])
                walk(node.args[1:], scope | {p[0] for p in ps}, f, in_proc)
                return
            if fn in ("foreach", "for"):
                walk(node.args[1:], scope | {node.args[0].name}, f, in_proc)
                return
            if fn == "pcDefinePCell":
                specs = node.args[1]
                items = specs.items if isinstance(specs, Lisp) else [specs.expr]
                ps = {(it.items[0] if isinstance(it, Lisp) else it.expr).name for it in items}
                walk(node.args[2:], scope | ps | {"pcCellView"}, f, in_proc)
                return
            walk(node.args, scope, f, in_proc)
            return
        if isinstance(node, BinOp):
            if node.op == "=" and isinstance(node.a, Var) and in_proc:
                if node.a.name not in scope and node.a.name not in globals_:
                    msgs.append(LintMsg(f, node.line, "warning",
                                        f"assignment to undeclared variable {node.a.name} (add it to let())"))
            walk(node.a, scope, f, in_proc)
            walk(node.b, scope, f, in_proc)
            return
        if isinstance(node, Var) and in_proc:
            if node.name not in scope and node.name not in globals_ and node.name not in (
                    "t", "nil", "then", "else", "poport", "stdout", "pi") and not node.name.startswith("@"):
                msgs.append(LintMsg(f, node.line, "warning", f"reference to undeclared variable {node.name}"))
            return
        for attr in ("a", "b", "expr", "obj"):
            if hasattr(node, attr):
                walk(getattr(node, attr), scope, f, in_proc)
        if isinstance(node, Lisp):
            if node.items and isinstance(node.items[0], Var) and in_proc:
                # (test expr...) clauses: the head may be an expression
                pass
            walk(node.items, scope, f, in_proc)

    for f, ast in asts.items():
        walk(ast, set(), f, False)
    return msgs
