"""'Now you be the teacher': role reversal after the student fixes their own mistake.

A pretend classmate, Ravi, shows his working on a NEW question, and he has made the SAME wrong
rule the student just fixed. The student has to find Ravi's broken line and correct it.

Why: fixing your own line could be luck; spotting the same trap in someone else's work shows the
idea transferred. Learning by teaching and studying incorrect worked examples are both well-documented
ways to strengthen understanding.

Every Ravi problem is checked with SymPy when this module loads:
  - the first wrong line is exactly where we say it is,
  - the malrule matcher recognises it as the SAME rule,
  - the fix we hold for it really is correct.
A wrong Ravi problem therefore can't ship.
"""
from __future__ import annotations

from dataclasses import dataclass

from checker import check_redo, diagnose
from malrules import match_rule


@dataclass
class RaviProblem:
    rule_id: str
    question: str
    mode: str
    start: str
    lines: list[str]
    wrong: int            # index of Ravi's broken line
    fix: str              # what that line should have been
    params: dict | None = None


PROBLEMS = [
    RaviProblem("square_each_term", "Expand (y + 4)²", "chain", "(y+4)^2",
                ["(y+4)^2 = y^2 + 4^2", "= y^2 + 16"], 0, "(y+4)^2 = y^2 + 8y + 16"),
    RaviProblem("forgot_middle_2", "Expand (a + 3)²", "chain", "(a+3)^2",
                ["(a+3)^2 = a^2 + 3a + 9"], 0, "(a+3)^2 = a^2 + 6a + 9"),
    RaviProblem("partial_distribution", "Simplify 5(x + 3) + 2", "chain", "5(x+3) + 2",
                ["5(x+3) + 2", "= 5x + 3 + 2", "= 5x + 5"], 1, "= 5x + 15 + 2"),
    RaviProblem("sqrt_each_term", "Find √(36 + 64)", "chain", "sqrt(36 + 64)",
                ["sqrt(36 + 64) = sqrt(36) + sqrt(64)", "= 6 + 8", "= 14"], 0, "sqrt(36 + 64) = sqrt(100)"),
    RaviProblem("minus_bracket_first_only", "Simplify 20 − (x + 4)", "chain", "20 - (x + 4)",
                ["20 - (x + 4)", "= 20 - x + 4", "= 24 - x"], 1, "= 20 - x - 4"),
    RaviProblem("add_tops_and_bottoms", "Add 2/5 + 1/x", "chain", "2/5 + 1/x",
                ["2/5 + 1/x = 3/(5 + x)"], 0, "2/5 + 1/x = (2x + 5)/(5x)"),
    RaviProblem("zero_product_sign", "Solve x² − 8x + 15 = 0 by factorisation", "solve", "x^2 - 8x + 15 = 0",
                ["x^2 - 8x + 15 = 0", "x^2 - 3x - 5x + 15 = 0", "x(x - 3) - 5(x - 3) = 0", "(x - 3)(x - 5) = 0",
                 "x = -3, x = -5"], 4, "x = 3, x = 5"),
    RaviProblem("qf_sign_of_b", "Solve x² − 7x + 12 = 0 using the formula", "solve", "x^2 - 7x + 12 = 0",
                ["a = 1, b = -7, c = 12", "D = b^2 - 4ac = 49 - 48 = 1", "x = (-7 ± sqrt(1))/2", "x = (-7 ± 1)/2",
                 "x = -3, x = -4"], 2, "x = (7 ± sqrt(1))/2"),
    RaviProblem("qf_half_denominator", "Solve x² − 8x + 12 = 0 using the formula", "solve", "x^2 - 8x + 12 = 0",
                ["D = 64 - 48 = 16", "x = 8 ± sqrt(16)/2", "x = 8 ± 2", "x = 10, x = 6"], 1, "x = (8 ± sqrt(16))/2"),
    RaviProblem("qf_denominator_a", "Solve 2x² − 5x + 2 = 0 using the formula", "solve", "2x^2 - 5x + 2 = 0",
                ["D = 25 - 16 = 9", "x = (5 ± sqrt(9))/2", "x = (5 ± 3)/2", "x = 4, x = 1"], 1, "x = (5 ± sqrt(9))/4"),
    RaviProblem("divided_by_variable", "Solve x² = 5x", "solve", "x^2 = 5x",
                ["x^2 = 5x", "x = 5"], 1, "x = 0, x = 5"),
    RaviProblem("inverse_division", "Solve 6x = 18", "solve", "6x = 18",
                ["6x = 18", "x = 6/18", "x = 1/3"], 1, "x = 18/6"),
    RaviProblem("subtract_instead_of_divide", "Solve 6x = 18", "solve", "6x = 18",
                ["6x = 18", "x = 18 - 6", "x = 12"], 1, "x = 18/6"),
    RaviProblem("transpose_no_sign_change", "Solve 5x + 4 = 29", "solve", "5x + 4 = 29",
                ["5x + 4 = 29", "5x = 29 + 4", "5x = 33", "x = 33/5"], 1, "5x = 29 - 4"),
    RaviProblem("square_as_double", "Find the area of a square of side 6 cm", "chain", "6^2",
                ["6^2 = 12"], 0, "6^2 = 36"),
    RaviProblem("sin_cos_swap", "Evaluate sin 60° + cos 30°", "chain", "sin(60°) + cos(30°)",
                ["= 1/2 + sqrt(3)/2"], 0, "= sqrt(3)/2 + sqrt(3)/2"),
    RaviProblem("ap_sum_n_not_n_minus_1", "Find the sum of the first 8 terms of the AP 3, 7, 11, …", "chain",
                "8/2*(2*3 + (8-1)*4)", ["S_8 = 8/2 * (2*3 + 8*4)", "= 4 * 38", "= 152"], 0,
                "S_8 = 8/2 * (2*3 + (8-1)*4)", {"topic": "ap_sum", "a": 3, "d": 4, "n": 8}),
    RaviProblem("ap_n_not_n_minus_1", "Find the 8th term of the AP 5, 8, 11, …", "chain", "5 + (8-1)*3",
                ["a_8 = 5 + 8*3", "= 29"], 0, "a_8 = 5 + (8-1)*3",
                {"topic": "ap_nth_term", "a": 5, "d": 3, "n": 8}),
]

BY_RULE = {p.rule_id: p for p in PROBLEMS}


def problem_dict(p: RaviProblem) -> dict:
    return {"mode": p.mode, "start": p.start, "params": p.params or {}}


def _verify():
    for p in PROBLEMS:
        d = diagnose(problem_dict(p), p.lines)
        assert d.first_wrong == p.wrong, f"Ravi/{p.rule_id}: wrong line is {d.first_wrong}, expected {p.wrong}"
        r = match_rule(d, p.params)
        assert r is not None and r.id == p.rule_id, f"Ravi/{p.rule_id}: matched {r.id if r else None}"
        assert check_redo(d.prev_state, p.fix, p.mode, d.var), f"Ravi/{p.rule_id}: fix does not check out"


_verify()
