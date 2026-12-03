"""Every sample (one or more per Class 10 chapter) must be diagnosed at the right line, with the right rule,
and its corrected version must pass with no false alarm."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))

import pytest
from checker import diagnose
from malrules import match_rule
from tutor import start

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLES = json.loads((ROOT / "samples" / "samples.json").read_text(encoding="utf-8"))

EXPECTED = {   # chapter/name -> (first wrong line index, wrong rule or None for the generic probe)
    "LCM from HCF": (1, "subtract_instead_of_divide"),
    "Zeroes of a quadratic polynomial": (3, "zero_product_sign"),
    "Elimination": (3, "transpose_no_sign_change"),
    "Solve 3x + 7 = 22": (0, "transpose_no_sign_change"),
    "Factorisation": (3, "zero_product_sign"),
    "Quadratic formula": (0, "qf_denominator_a"),
    "nth term": (0, "ap_n_not_n_minus_1"),
    "Sum of n terms": (0, "ap_sum_n_not_n_minus_1"),
    "Expand (2x + 3)²": (0, "square_each_term"),
    "Basic Proportionality Theorem": (1, None),
    "Distance formula": (1, "sqrt_each_term"),
    "Standard values": (0, "sin_cos_swap"),
    "Heights and distances": (1, None),
    "Length of a tangent": (1, "sqrt_each_term"),
    "Area of a circle": (0, "square_as_double"),
    "Volume of a cylinder": (2, None),
    "Mean of grouped data": (1, None),
    "Probability": None,
}


def problem(s):
    return {"mode": s["mode"], "start": s["start"], "params": s.get("params", {})}


def test_every_chapter_has_a_sample():
    chapters = {s["chapter"] for s in SAMPLES}
    for ch in ["Real Numbers", "Polynomials", "Pair of Linear Equations", "Quadratic Equations", "Arithmetic Progressions",
               "Triangles", "Coordinate Geometry", "Introduction to Trigonometry", "Applications of Trigonometry", "Circles",
               "Areas Related to Circles", "Surface Areas and Volumes", "Statistics", "Probability"]:
        assert ch in chapters, ch


@pytest.mark.parametrize("s", SAMPLES, ids=[s["name"] for s in SAMPLES])
def test_sample_is_diagnosed(s):
    d = diagnose(problem(s), s["steps"])
    exp = EXPECTED.get(s["name"], EXPECTED.get(s["chapter"]))
    if exp is None:
        assert d.first_wrong is not None
        return
    idx, rule = exp
    assert d.first_wrong == idx
    r = match_rule(d, s.get("params"))
    assert (r.id if r else None) == rule


@pytest.mark.parametrize("s", SAMPLES, ids=[s["name"] for s in SAMPLES])
def test_corrected_sample_has_no_false_alarm(s):
    d = diagnose(problem(s), s["corrected_steps"])
    assert d.first_wrong is None


@pytest.mark.parametrize("s", SAMPLES, ids=[s["name"] for s in SAMPLES])
def test_sample_opening_never_states_the_final_answer(s):
    msg = start(problem(s), s["steps"]).log[-1][1]
    final = s["corrected_steps"][-1].split("=")[-1].strip()
    assert f"= {final}" not in msg and f"={final}" not in msg.replace(" ", "")


# ---------- trigonometry beyond the samples ----------
TRIG = [
    ({"mode": "chain", "start": "(1 - cos(theta)^2)*csc(theta)^2"}, ["= sin(theta)^2 * csc(theta)^2", "= sin(theta)^2 / sin(theta)^2", "= 1"], None, None),
    ({"mode": "chain", "start": "(1 - cos(theta)^2)*csc(theta)^2"}, ["= sin(theta)^2 * csc(theta)^2", "= sin(theta)^2 * sin(theta)^2"], 1, None),
    ({"mode": "chain", "start": "sec(theta)^2 - tan(theta)^2"}, ["= 1/cos(theta)^2 - sin(theta)^2/cos(theta)^2", "= (1 - sin(theta)^2)/cos(theta)^2", "= 0"], 2, None),
    ({"mode": "chain", "start": "sqrt(1 - (3/5)^2)"}, ["= sqrt(1 - 9/25)", "= sqrt(1) - sqrt(9/25)", "= 2/5"], 1, "sqrt_each_term"),
    ({"mode": "chain", "start": "tan(45°) + sin(90°)"}, ["= 0 + 1"], 0, None),          # NOT a sin/cos swap
    ({"mode": "chain", "start": "sin(30°) + cos(60°)"}, ["= sqrt(3)/2 + 1/2"], 0, "sin_cos_swap"),
    ({"mode": "chain", "start": "sin 30 + cos 60"}, ["= 1/2 + 1/2", "= 1"], None, None),  # degrees without the ° sign
    ({"mode": "chain", "start": "sin^2(30) + cos^2(30)"}, ["= 1/4 + 3/4", "= 1"], None, None),
    ({"mode": "system", "start": "h = x*sqrt(3); h = (x + 20)/sqrt(3)"}, ["x*sqrt(3) = (x + 20)/sqrt(3)", "3x = x + 20", "x = 20"], 2, None),
]


@pytest.mark.parametrize("prob,steps,idx,rule", TRIG)
def test_trigonometry(prob, steps, idx, rule):
    d = diagnose(prob, steps)
    assert d.first_wrong == idx
    if idx is not None:
        r = match_rule(d)
        assert (r.id if r else None) == rule


def test_trig_identity_probe_uses_friendly_angles():
    s = start({"mode": "chain", "start": "(1 - cos(theta)^2)*csc(theta)^2"}, ["= sin(theta)^2 * csc(theta)^2", "= sin(theta)^2 * sin(theta)^2"])
    assert "30°" in s.log[-1][1]
