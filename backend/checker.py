"""Deterministic step checker.

Idea: a student's work is a chain of *states*. In solve mode the state is the solution set
of the equation on that line; in chain mode it is the value of the expression. A correct
step never changes the state. The first line whose state differs from the line before it
is where the student's thinking broke. We trust SymPy for this, not the LLM.
"""
from __future__ import annotations

from dataclasses import dataclass

import sympy as sp

from mathparse import Step, parse, parse_step


# ---------- states ----------

def eq_solutions(lhs: sp.Expr, rhs: sp.Expr, var: sp.Symbol | None = None):
    expr = sp.simplify(lhs - rhs)
    syms = sorted(expr.free_symbols, key=lambda s: s.name)
    if var is None:
        if len(syms) != 1:
            return None
        var = syms[0]
    try:
        sols = sp.solve(sp.Eq(expr, 0), var)
        return var, {sp.nsimplify(sp.simplify(s)) for s in sols}
    except Exception:
        return None


def state_of(step: Step, var=None):
    """Return ('set', var, values) / ('expr', expr) / None."""
    if step.kind == "answer":
        return ("set", step.var, step.values)
    if step.kind == "eq":
        r = eq_solutions(step.lhs, step.rhs, var)
        return ("set", r[0], r[1]) if r else None
    if step.kind == "chain":
        return ("expr", step.chain[-1])
    return None


def first_state_of(step: Step, var=None):
    if step.kind == "chain":
        return ("expr", step.chain[0])
    return state_of(step, var)


def same(a, b) -> bool:
    if a is None or b is None:
        return True  # can't judge -> don't accuse the student
    if a[0] == "set" and b[0] == "set":
        return {sp.nsimplify(v) for v in a[2]} == {sp.nsimplify(v) for v in b[2]}
    if a[0] == "expr" and b[0] == "expr":
        try:
            if sp.simplify(sp.expand(a[1] - b[1])) == 0:
                return True
            # numeric fallback (trig etc.)
            syms = list((a[1] - b[1]).free_symbols)
            for trial in (0.3, 1.7, 2.9):
                v = complex((a[1] - b[1]).subs({s: trial + i * 0.11 for i, s in enumerate(syms)}).evalf())
                if abs(v) > 1e-9:
                    return False
            return True
        except Exception:
            return True
    return True


# ---------- counterexample: proof that a step is wrong, built from the student's own lines ----------

def counterexample(prev_state, cur_state):
    """A concrete number that shows the two lines are not the same.
    Returns a dict the tutor can turn into a question, or None."""
    if prev_state is None or cur_state is None:
        return None
    if prev_state[0] == "expr" and cur_state[0] == "expr":
        a, b = prev_state[1], cur_state[1]
        syms = sorted((a - b).free_symbols, key=lambda s: s.name)
        if not syms:
            return {"type": "value", "subs": {}, "before": sp.nsimplify(a), "after": sp.nsimplify(b)}
        for v in (1, 2, 3, -1, 4, 5):
            subs = {s: v for s in syms}
            va, vb = sp.nsimplify(a.subs(subs)), sp.nsimplify(b.subs(subs))
            if va != vb and va.is_finite and vb.is_finite:
                return {"type": "value", "subs": {str(k): v for k, v in subs.items()}, "before": va, "after": vb}
    if prev_state[0] == "set" and cur_state[0] == "set":
        prev_vals, cur_vals = prev_state[2], cur_state[2]
        lost = sorted(prev_vals - cur_vals, key=lambda v: abs(complex(v)))
        gained = sorted(cur_vals - prev_vals, key=lambda v: abs(complex(v)))
        return {"type": "roots", "var": str(prev_state[1]), "lost": lost, "gained": gained}
    return None


# ---------- whole-solution check ----------

def _unevaluated(st: Step):
    if st.kind == "chain":
        return st.chain_u[-1]
    if st.kind == "eq":
        return (st.lhs_u, st.rhs_u)
    return None


@dataclass
class Diagnosis:
    first_wrong: int | None          # index into steps, None = all correct
    steps: list[Step]
    states: list
    prev_state: object               # state just before the wrong step
    wrong_state: object
    counterexample: dict | None
    final_correct: bool | None
    unchecked: list[int]
    reason: str
    prev_u: object = None            # unevaluated tree of the line before (for bug matching)
    var: object = None


def diagnose(problem: dict, raw_steps: list[str]) -> Diagnosis:
    """problem = {"mode": "solve"|"chain", "start": "x^2-5x+6=0" or "(x+3)^2", "answer": optional}"""
    mode = problem.get("mode", "solve")
    steps = [parse_step(s, mode) for s in raw_steps]
    unchecked = [i for i, s in enumerate(steps) if s.kind == "text"]

    start_state, var = None, None
    if problem.get("start"):
        st0 = parse_step(problem["start"], mode)
        start_state = state_of(st0)
        if start_state and start_state[0] == "set":
            var = start_state[1]

    prev = start_state
    prev_u = _unevaluated(st0) if problem.get("start") else None
    states = []
    for i, st in enumerate(steps):
        cur_first = first_state_of(st, var)
        cur_last = state_of(st, var)
        states.append(cur_last)
        if cur_first is None:
            continue
        # 1) transition from the line above
        if prev is not None and not same(prev, cur_first):
            return Diagnosis(i, steps, states, prev, cur_first, counterexample(prev, cur_first),
                             False, unchecked, "line does not follow from the line above", prev_u, var)
        # 2) inside a chain "A = B = C"
        if st.kind == "chain":
            for j in range(1, len(st.chain)):
                a, b = ("expr", st.chain[j - 1]), ("expr", st.chain[j])
                if not same(a, b):
                    return Diagnosis(i, steps, states, a, b, counterexample(a, b), False, unchecked,
                                     "the two sides of this line are not equal", st.chain_u[j - 1], var)
        prev = cur_last
        prev_u = _unevaluated(st)

    final_ok = None
    if prev is not None and start_state is not None:
        final_ok = same(prev, start_state)
    if problem.get("answer") is not None and prev is not None:
        ref = parse_step(problem["answer"], mode)
        final_ok = same(prev, state_of(ref, var))
    return Diagnosis(None, steps, states, None, None, None, final_ok, unchecked,
                     "every checkable line follows from the one above", prev_u, var)


def _finite(state) -> bool:
    vals = state[2] if state[0] == "set" else [state[1]]
    return all(not sp.sympify(v).has(sp.zoo, sp.nan, sp.oo, -sp.oo) for v in vals)


def check_redo(prev_state, attempt: str, mode: str, var=None) -> bool:
    """Is the student's rewritten line consistent with the last correct line?
    STRICT: unlike diagnose() (which never accuses when unsure), a fix is only accepted when
    SymPy can positively confirm it: same kind of state, finite, and equal."""
    if prev_state is None:
        return False
    st = parse_step(attempt, mode)
    s = first_state_of(st, var)
    if s is None or s[0] != prev_state[0] or not _finite(s):
        return False
    if not same(prev_state, s):
        return False
    if st.kind == "chain":
        return all(same(("expr", st.chain[j - 1]), ("expr", st.chain[j])) for j in range(1, len(st.chain)))
    return True
