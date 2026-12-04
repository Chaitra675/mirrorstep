"""Run: python -m pytest tests -q   (from the repo root)"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))

import pytest
from checker import diagnose
from malrules import match_rule

AP = {"topic": "ap_nth_term", "a": 3, "d": 4, "n": 10}

CASES = [
    # (problem, steps, expected first wrong index, expected rule id)
    ({"mode": "chain", "start": "(x+3)^2"}, ["(x+3)^2 = x^2 + 9"], 0, "square_each_term"),
    ({"mode": "chain", "start": "(x+3)^2"}, ["= x^2 + 3x + 9"], 0, "forgot_middle_2"),
    ({"mode": "chain", "start": "4(x+2) - 3"}, ["= 4x + 2 - 3"], 0, "partial_distribution"),
    ({"mode": "chain", "start": "sqrt(x^2+16)"}, ["= x + 4"], 0, "sqrt_each_term"),
    ({"mode": "chain", "start": "10 - (x + 3)"}, ["= 10 - x + 3"], 0, "minus_bracket_first_only"),
    ({"mode": "chain", "start": "1/x + 2/3"}, ["= 3/(x+3)"], 0, "add_tops_and_bottoms"),
    ({"mode": "solve", "start": "2x + 5 = 13"}, ["2x = 13 + 5", "x = 9"], 0, "transpose_no_sign_change"),
    ({"mode": "solve", "start": "4x = 20"}, ["x = 4/20"], 0, "inverse_division"),
    ({"mode": "solve", "start": "4x = 20"}, ["x = 16"], 0, "subtract_instead_of_divide"),
    ({"mode": "solve", "start": "x^2 = 3x"}, ["x = 3"], 0, "divided_by_variable"),
    ({"mode": "solve", "start": "x^2 - 5x + 6 = 0"}, ["(x-2)(x-3)=0", "x = -2 or x = -3"], 1, "zero_product_sign"),
    ({"mode": "solve", "start": "x^2 - 5x + 6 = 0"}, ["x = -2, -3"], 0, "qf_sign_of_b"),
    ({"mode": "solve", "start": "2x^2 - 7x + 3 = 0"}, ["x = 7 ± sqrt(25)/4"], 0, "qf_half_denominator"),
    ({"mode": "solve", "start": "2x^2 - 7x + 3 = 0"}, ["x = (7 ± 5)/2"], 0, "qf_denominator_a"),
    ({"mode": "chain", "start": "3 + (10-1)*4"}, ["a_10 = 3 + 10*4", "= 43"], 0, "ap_n_not_n_minus_1"),
    ({"mode": "chain", "start": "(x+3)^2"}, ["= x^2 + 6x + 10"], 0, None),   # unknown slip -> generic probe
]


@pytest.mark.parametrize("problem,steps,idx,rule", CASES)
def test_diagnosis(problem, steps, idx, rule):
    d = diagnose(problem, steps)
    assert d.first_wrong == idx
    r = match_rule(d, AP)
    assert (r.id if r else None) == rule


def test_correct_solutions_pass():
    assert diagnose({"mode": "solve", "start": "x^2-5x+6=0"}, ["(x-2)(x-3)=0", "x = 2 or x = 3"]).first_wrong is None
    assert diagnose({"mode": "chain", "start": "(x+3)^2"}, ["= x^2 + 6x + 9"]).first_wrong is None
    assert diagnose({"mode": "solve", "start": "2x^2-7x+3=0"}, ["x = (7 ± 5)/4"]).first_wrong is None


def test_generic_probe_never_names_the_answer():
    """Regression: 4x = 12 -> x = 2 used to say 'put x = 3 into the line above', giving away the answer."""
    from tutor import start
    s = start({"mode": "solve", "start": "4x = 12"}, ["x = 2"])
    assert s.rule is None
    assert "3" not in s.log[-1][1]


def test_trailing_punctuation_in_student_reply():
    """Regression: a hesitant 'x=3?' was rejected as unparseable."""
    from checker import check_redo, diagnose
    d = diagnose({"mode": "solve", "start": "4x = 12"}, ["x = 2"])
    for reply in ("x=3?", "x = 3!", "x=3."):
        assert check_redo(d.prev_state, reply, "solve", d.var)



def test_side_calculation_does_not_hide_a_later_slip():
    """Regression: after 'D = 49 - 48 = 1', a wrong root line used to be compared with the number 1 and missed."""
    P = {"mode": "solve", "start": "x^2 - 7x + 12 = 0"}
    assert diagnose(P, ["D = 49 - 48 = 1", "x = (7 ± 3)/2", "x = 5, x = 2"]).first_wrong == 1
    assert diagnose(P, ["D = 49 - 48 = 2", "x = (7 ± 1)/2"]).first_wrong == 0          # wrong discriminant
    assert diagnose(P, ["D = 49 - 48 = 1", "x = (7 ± 1)/2", "x = 4, x = 3"]).first_wrong is None
