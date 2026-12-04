"""Turn one line of student work (plain text maths) into something SymPy can check.

A line can be:
  - an equation           "x^2 - 5x + 6 = 0"        (solve mode)
  - an answer line        "x = 2 or x = 3", "x = 2, 3", "x = (5 ± 1)/2"
  - a chain of equalities "(x+3)^2 = x^2 + 9"        (simplify / evaluate mode)
  - a continuation        "= x^2 + 6x + 9"           (chain continues from the line above)
Anything we cannot parse becomes kind="text" and is left to the LLM fallback.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

# Symbols a Class 10 student might use. Everything is assumed real.
_LOCALS = {name: sp.Symbol(name, real=True) for name in "abcdmnpqrstuvwxyz"}
_LOCALS.update({
    "sqrt": sp.sqrt, "pi": sp.pi,
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
    "cot": sp.cot, "sec": sp.sec, "csc": sp.csc, "cosec": sp.csc,
    "theta": sp.Symbol("theta", real=True),
})


def _clean(s: str) -> str:
    s = s.strip()
    replacements = {
        "×": "*", "·": "*", "÷": "/", "−": "-", "–": "-", "—": "-",
        "²": "^2", "³": "^3", "√": "sqrt", "θ": "theta", "π": "pi",
        "\\times": "*", "\\cdot": "*", "\\div": "/", "\\pi": "pi", "\\theta": "theta",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    # \frac{a}{b} -> (a)/(b) ; \sqrt{a} -> sqrt(a)
    for _ in range(5):
        s = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", s)
        s = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", s)
    s = s.replace("{", "(").replace("}", ")").replace("\\", "")
    # Class 10 trig is always in degrees: sin 30°, sin(30), sin 30 -> sin(30*pi/180)
    if "pi/180" not in s:          # _clean can run twice on the same text: convert only once
        s = re.sub(r"\b(sin|cos|tan|cot|sec|cosec|csc)\s*\(?\s*(\d+(?:\.\d+)?)\s*°?\s*\)?", r"\1(\2*pi/180)", s)
        s = re.sub(r"(\d+(?:\.\d+)?)\s*°", r"(\1*pi/180)", s)
    s = re.sub(r"sqrt\s*(\d+)", r"sqrt(\1)", s)          # "sqrt 25" -> sqrt(25)
    s = re.sub(r"\b([a-z])_?(\d+)\b", r"\1_\2", s)      # a10 / a_10 -> label symbol
    s = s.rstrip(".;,?! ")                              # "x=3?" / "x = 3!" -> x=3
    return s


_MATH_WORDS = {"sqrt", "sin", "cos", "tan", "cot", "sec", "csc", "cosec", "pi", "theta", "or", "and", "pm"}


def normalize_reply(text: str) -> str:
    """Pull the maths out of ONE line of a chatty student reply.
    'i think x = 3 right?' -> 'x = 3' ; 'x is 3' -> 'x = 3' ; 'X : 3 cm ✓' -> 'x = 3' ; 'x 3 aayega' -> 'x = 3'
    Single letters are kept (they are variables); words of 2+ letters that aren't maths are dropped."""
    t = text.lower().strip()
    for k, v in {"−": "-", "–": "-", "×": "*", "÷": "/", "½": "1/2", "¼": "1/4", "¾": "3/4", "²": "^2", "³": "^3",
                 "√": "sqrt", "+-": "±", "+/-": "±"}.items():
        t = t.replace(k, v)
    t = re.sub(r"\.{2,}", " ", t)                                # 'no..it' -> 'no it'
    # 'x is 3' -> 'x = 3', but 'it will be 22' stays words: only after a variable, number or bracket
    t = re.sub(r"(\b[a-z]\b|[0-9)])\s+(?:is|equals|equal to|will be|becomes|comes)\s+", r"\1 = ", t)
    t = t.replace(":", "=")
    t = re.sub(r"[^a-z0-9=+\-*/^().±,_ ]", " ", t)           # emoji, ticks, ?, !, other scripts ...
    tokens = []
    for tok in t.split():
        word = tok.strip("().,")
        if word.isalpha() and (len(word) >= 2 and word not in _MATH_WORDS or word == "i"):
            continue
        tokens.append(tok)
    out = " ".join(tokens).strip(" ,.")
    out = re.sub(r"=(\s*=)+", "=", out)                        # 'x is = 3' -> 'x = 3'
    if out.startswith("=") and out.count("=") >= 2:            # 'answer is x = 3' -> 'x = 3'
        out = out[1:].strip()
    m = re.fullmatch(r"([a-z])\s+(-?[0-9][0-9./]*)", out)       # 'x 3' (from 'x 3 aayega') -> 'x = 3'
    if m:
        out = f"{m.group(1)} = {m.group(2)}"
    out = re.sub(r"=\s*\+\s*(?=\d)", "= ", out)                # 'x=+3' -> 'x= 3'
    return out


def parse(expr: str, evaluate: bool = True) -> sp.Expr:
    expr = _clean(expr)
    local = dict(_LOCALS)
    for tok in re.findall(r"\b[a-z]_\d+\b", expr):
        local[tok] = sp.Symbol(tok, real=True)
    return parse_expr(expr, local_dict=local, transformations=TRANSFORMS, evaluate=evaluate)


@dataclass
class Step:
    raw: str
    kind: str = "text"                  # eq | answer | chain | text
    lhs: sp.Expr | None = None
    rhs: sp.Expr | None = None
    lhs_u: sp.Expr | None = None        # unevaluated trees (for bug matching)
    rhs_u: sp.Expr | None = None
    chain: list = field(default_factory=list)
    chain_u: list = field(default_factory=list)
    var: sp.Symbol | None = None
    values: set | None = None           # for answer lines
    continuation: bool = False
    error: str | None = None


_ANSWER_PART = re.compile(r"^\s*([a-z])\s*=\s*(.+)$")


def _expand_pm(text: str) -> list[str]:
    for pm in ("±", "+-", "+/-", "\\pm", " pm "):
        if pm in text:
            i = text.index(pm)
            a, b = text[:i], text[i + len(pm):]
            return _expand_pm(a + "+" + b) + _expand_pm(a + "-" + b)
    return [text]


def _try_answer(raw: str) -> tuple[sp.Symbol, set] | None:
    """'x = 2 or x = 3' / 'x = 2, 3' / 'x = (5 ± 1)/2' -> (x, {2, 3}). Values must be numbers."""
    s = raw.replace(" or ", ",").replace(" and ", ",").replace(";", ",")
    s = re.sub(r"([0-9a-z)])\s+([a-z]\s*=)", r"\1, \2", s)      # 'x=-2 x=4' -> 'x=-2, x=4'
    s = re.sub(r"(\d)\s+(\d)", r"\1, \2", s)                 # x = -2 4 -> x = -2, 4

    var, values = None, set()
    for part in [p for p in s.split(",") if p.strip()]:
        m = _ANSWER_PART.match(_clean(part)) if "=" in part else None
        if m:
            v, rhs = m.group(1), m.group(2)
            if var is not None and v != var.name:
                return None
            var = _LOCALS.get(v, sp.Symbol(v, real=True))
        else:
            if var is None:
                return None
            rhs = part
        for piece in _expand_pm(rhs):
            try:
                # 'x = 6/2 = 3': every part of the chain must agree; keep the value
                vals = [parse(p) for p in piece.split("=")]
                if any(sp.simplify(v - vals[0]) != 0 for v in vals[1:]):
                    return None
                val = vals[-1]
            except Exception:
                return None
            if val.free_symbols:
                return None
            values.add(sp.nsimplify(sp.simplify(val)))
    if var is None or not values:
        return None
    return var, values


def parse_step(raw: str, mode: str) -> Step:
    """mode: 'solve' (equations) or 'chain' (simplify / evaluate / prove)."""
    st = Step(raw=raw)
    text = raw.strip()
    if text.startswith("="):
        st.continuation = True
        text = text[1:]
    try:
        if mode == "solve" and not st.continuation:
            ans = _try_answer(text)
            if ans:
                st.kind, (st.var, st.values) = "answer", ans
                return st
            parts = _clean(text).split("=")
            if len(parts) == 2:
                st.lhs, st.rhs = parse(parts[0]), parse(parts[1])
                st.lhs_u, st.rhs_u = parse(parts[0], False), parse(parts[1], False)
                st.kind = "eq"
                return st
        parts = [p for p in _clean(text).split("=")]
        # 'PT = ...', 'Area = ...', 'S_10 = ...': a word on the left is a label, not maths to check
        if len(parts) > 1 and re.fullmatch(r"\s*([A-Z][A-Za-z]*|[A-Za-z]{2,}|[A-Za-z]+_\w+)\s*", parts[0]) \
                and parts[0].strip() not in ("pi", "theta"):
            parts = parts[1:]
        exprs = [parse(p) for p in parts]
        exprs_u = [parse(p, False) for p in parts]
        if not all(isinstance(e, sp.Basic) for e in exprs + exprs_u):   # 'a = 1, b = -7' -> tuples: not one expression
            raise ValueError("list of values, not a single expression")
        # "a_10 = 3 + 9*4" : a lone label on the left is not maths to check
        if len(exprs) > 1 and isinstance(exprs[0], sp.Symbol) and "_" in exprs[0].name:
            exprs, exprs_u = exprs[1:], exprs_u[1:]
        st.chain, st.chain_u, st.kind = exprs, exprs_u, "chain"
    except Exception as e:  # unparseable handwriting / prose
        st.kind, st.error = "text", str(e)
    return st
