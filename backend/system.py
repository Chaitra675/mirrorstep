"""Pair of linear equations in two variables (and other small systems).

Single-variable checking compares solution sets line by line. That doesn't work for systems:
during elimination a new line (e.g. 2x = 14 from adding the equations) is NOT equivalent to the line
above it on its own. What every correct line DOES share: it is still true at the system's solution.

So: solve the system once with SymPy -> point P. A line is correct iff it holds at P.
The first line that is false at P is where the student's thinking broke.

Probes never reveal P. Instead they use the student's OWN line: "if your line were right, together
with equation 1 it would give x = .., y = .. - put those into equation 2. Does it work?"
"""
from __future__ import annotations

import re

import sympy as sp

from mathparse import _clean, parse


def split_start(start: str) -> list[str]:
    return [p.strip() for p in re.split(r"[;\n]|\band\b", start) if "=" in p]


def parse_eqs(text: str) -> list[tuple]:
    """'x = 7, y = 3' -> [(x,7),(y,3)] ; 'y = 10 - 7 = 3' -> [(y,10-7),(10-7,3)] ; '2x + y = 5' -> [(2x+y, 5)]"""
    out = []
    text = re.sub(r"([0-9a-z)])\s+([a-z]\s*=)", r"\1, \2", text)   # 'x = 7 y = 3' -> 'x = 7, y = 3'
    for piece in re.split(r",|;|\band\b|\bor\b", text):
        if "=" not in piece:
            continue
        parts = [parse(p) for p in _clean(piece.strip()).split("=") if p.strip()]
        out += [(parts[k], parts[k + 1]) for k in range(len(parts) - 1)]
    return out


def solve_system(start: str):
    eqs = [parse_eqs(e)[0] for e in split_start(start)]
    syms = sorted(set().union(*[(l - r).free_symbols for l, r in eqs]), key=lambda s: s.name)
    sol = sp.solve([sp.Eq(l, r) for l, r in eqs], syms, dict=True)
    if len(sol) != 1 or len(sol[0]) != len(syms):
        return None, eqs, syms
    return sol[0], eqs, syms


def holds(eq: tuple, P: dict) -> bool:
    l, r = eq
    try:
        return sp.simplify((l - r).subs(P)) == 0
    except Exception:
        return True   # can't judge -> never accuse


def line_ok(text: str, P: dict) -> bool | None:
    """True/False if we can judge, None if the line isn't maths we can read."""
    try:
        eqs = parse_eqs(text.lstrip("= ") if text.strip().startswith("=") else text)
    except Exception:
        return None
    if not eqs:
        return None
    return all(holds(e, P) for e in eqs)


def assigned(text: str) -> dict:
    """Variables this line pins to a number: 'x = 7' -> {x: 7}."""
    out = {}
    try:
        for l, r in parse_eqs(text):
            if isinstance(l, sp.Symbol) and not r.free_symbols:
                out[l] = r
    except Exception:
        pass
    return out


def implied_point(student_eq: tuple, other: tuple, syms):
    """Solve the student's line together with one of the question's equations."""
    try:
        sol = sp.solve([sp.Eq(*student_eq), sp.Eq(*other)], syms, dict=True)
        if len(sol) == 1 and len(sol[0]) == len(syms):
            return sol[0]
    except Exception:
        pass
    return None


def fmt(v) -> str:
    return str(sp.nsimplify(v)).replace("**", "^")


def counterexample(text: str, P: dict, eqs: list, syms, raw_eqs: list[str]) -> dict:
    """A check built from the student's own line that shows it can't be right, without revealing P."""
    vals = assigned(text)
    if vals and len(vals) == len(syms):          # a full answer like 'x = 7, y = 17'
        return {"type": "system_point", "point": {str(k): fmt(v) for k, v in vals.items()}, "eqs": raw_eqs}
    try:
        stu = parse_eqs(text)[0]
    except Exception:
        return {"type": "system_plain", "eqs": raw_eqs}
    for i, e in enumerate(eqs):
        Q = implied_point(stu, e, syms)
        if Q is None:
            continue
        for j, f in enumerate(eqs):
            if j != i and not holds(f, Q):
                return {"type": "system_implied", "with": raw_eqs[i], "check": raw_eqs[j],
                        "point": {str(k): fmt(v) for k, v in Q.items()}}
    return {"type": "system_plain", "eqs": raw_eqs}


def probe_text(ce: dict) -> str:
    if ce["type"] == "system_point":
        pt = ", ".join(f"{k} = {v}" for k, v in ce["point"].items())
        return (f"Quick test. Your answer is {pt}.\nPut these into BOTH equations of the question:\n  "
                + "\n  ".join(ce["eqs"]) + "\nAre both true?")
    if ce["type"] == "system_implied":
        pt = ", ".join(f"{k} = {v}" for k, v in ce["point"].items())
        return (f"Quick test. If your circled line were right, then together with {ce['with']} it would give {pt}.\n"
                f"Put those values into the other equation, {ce['check']}. Does it work?")
    return ("Every correct line must still be true for the numbers that solve BOTH equations of the question. "
            "Check your circled line against the line above it, one small step at a time. What changed?")
