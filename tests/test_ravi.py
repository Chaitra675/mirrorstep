"""'Now you be the teacher': Ravi makes the student's own mistake on a new question."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))

import pytest
import ravi
from malrules import RULES
from tutor import public_state, reply, start

LINEAR = ({"mode": "solve", "start": "3x + 7 = 22"}, ["3x = 22 + 7", "3x = 29", "x = 29/3"], ["3x = 22 - 7"])


def finish(case=LINEAR, path=("They don't match", "3x = 22 - 7", "x = 5")):
    s = start(*case)
    for t in path:
        s, m = reply(s.id, t)
    return s, m


def test_every_rule_has_a_verified_ravi_problem():
    # ravi.py verifies each problem with SymPy at import; here we check coverage
    assert {r.id for r in RULES} == set(ravi.BY_RULE)


def test_offer_after_finishing():
    s, m = finish()
    assert s.phase == "finished" and s.ravi_state == "offered" and "Ravi" in m
    st = public_state(s)
    assert st["can_reply"] and "Yes, show me" in st["quick"]


def test_ravi_uses_the_same_wrong_rule():
    s, _ = finish()
    s, m = reply(s.id, "yes")
    card = public_state(s)["ravi"]
    assert s.trap.id == "transpose_no_sign_change"
    assert card["question"] == "Solve 5x + 4 = 29" and card["circled"] is None   # not revealed yet


@pytest.mark.parametrize("pick", ["2", "line 2", "the second one", "2nd line", "Line 2?"])
def test_find_then_fix(pick):
    s, _ = finish()
    reply(s.id, "yes")
    s, m = reply(s.id, pick)
    assert s.ravi_state == "fix" and public_state(s)["ravi"]["circled"] == 1
    s, m = reply(s.id, "5x = 29 - 4")
    assert s.ravi_state == "done" and "really stuck" in m
    assert public_state(s)["ravi"]["fixed"] == "5x = 29 - 4" and not public_state(s)["can_reply"]


def test_fix_in_one_go():
    s, _ = finish()
    reply(s.id, "yes")
    s, m = reply(s.id, "i think 5x = 25")
    assert s.ravi_state == "done" and "in one go" in m


def test_wrong_guesses_then_line_is_revealed_and_fix_still_asked():
    s, _ = finish()
    reply(s.id, "yes")
    s, m = reply(s.id, "3")
    assert s.ravi_state == "find" and "Line 3 is fine" in m
    s, m = reply(s.id, "1")
    assert s.ravi_state == "fix" and "line 2" in m.lower()
    s, m = reply(s.id, "5x = 29 + 4")                 # repeats Ravi's mistake
    assert s.ravi_state == "fix" and "Not quite" in m
    s, m = reply(s.id, "idk")
    assert s.ravi_state == "done" and "5x = 29 - 4" in m


def test_declining_ends_politely():
    s, _ = finish()
    s, m = reply(s.id, "no thanks")
    assert s.ravi_state == "declined" and not public_state(s)["can_reply"]


def test_no_ravi_for_an_unknown_slip():
    s, m = finish(({"mode": "solve", "start": "4x = 12"}, ["x = 2"], []), ("no, 8 not 12", "x = 3"))
    assert s.phase == "finished" and s.ravi_state is None and "Ravi" not in m
