"""The tutoring loop.

Rung 0  : probe. The student runs their OWN rule on a tiny question and sees it contradict itself.
Rung 1-3: more support (smaller / concrete -> why it fails -> same move on a different problem).
Rung 4  : only the corrected version of the ONE broken line, never the full solution.

We move up a rung only on evidence: the probe answer still follows the wrong rule, the redo
is still wrong, or the student says they're stuck. A student who spots the contradiction
jumps straight to fixing their own line.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

import sympy as sp

from checker import Diagnosis, check_redo, diagnose, same, state_of
from mathparse import normalize_reply, parse, parse_step
from malrules import Malrule, match_rule
import ravi as ravi_lib

STUCK_WORDS = ("don't know", "dont know", "do not know", "idk", "dunno", "no idea", "no clue", "confused",
               "not sure", "stuck", "help", "hint", "give up", "i can't", "i cant", "huh", "explain", "how",
               "pata nahi", "gottilla", "samajh nahi",
               "ಗೊತ್ತಿಲ್ಲ", "ಗೊತ್ತಾಗ್ತಿಲ್ಲ", "ಅರ್ಥ ಆಗ್ತಿಲ್ಲ", "नहीं पता", "समझ नहीं")
MISMATCH_WORDS = ("not same", "not the same", "different", "don't match", "dont match", "doesn't match",
                  "no", "nope", "nah", "not", "isn't", "false", "doesn't", "wrong", "not equal", "mismatch", "nahi",
                  "ಇಲ್ಲ", "ಬೇರೆ", "ಸರಿ ಇಲ್ಲ", "नहीं", "अलग")
YES_WORDS = ("yes", "yeah", "yep", "same", "match", "matches", "true", "correct", "right", "haan", "ಹೌದು", "हाँ", "हां")
ASK_ANSWER_WORDS = ("tell me the answer", "what is the answer", "what's the answer", "whats the answer",
                    "give me the answer", "give the answer", "give answer", "show the answer", "show answer",
                    "answer please", "answer pls", "solution", "tell me", "just give", "solve it", "solve for me",
                    "show me", "uttara helu", "answer batao", "jawab")
MAX_REPLY = 500


def has_word(low: str, words) -> bool:
    return any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low) for w in words)


def numbers_in(text: str) -> set:
    out = set()
    for m in re.findall(r"-?\d+(?:\.\d+)?(?:\s*/\s*\d+)?", text.replace("−", "-")):
        try:
            out.add(sp.nsimplify(sp.sympify(m.replace(" ", ""))))
        except Exception:
            pass
    return out


@dataclass
class Session:
    id: str
    problem: dict
    steps: list[str]
    corrected: list[str]
    boxes: list
    diag: Diagnosis
    rule: Malrule | None
    rung: int = 0
    phase: str = "probe"          # probe | redo | continue | finished
    accepted: list[str] = field(default_factory=list)
    rungs_used: int = 0
    nudged: bool = False
    stuck_count: int = 0                # 'I don't know' while writing new lines
    offtopic: int = 0
    original: list = field(default_factory=list)   # lines as read from the photo (boxes belong to these)
    trap: Malrule | None = None        # the last wrong rule the student actually hit (for Ravi)
    ravi_state: str | None = None      # None | offered | find | fix | done | declined
    ravi_tries: int = 0
    ravi_fixed_line: str | None = None
    pending_answer: str | None = None   # correct final answer given before fixing the line
    log: list = field(default_factory=list)


SESSIONS: dict[str, Session] = {}
MAX_SESSIONS = 2000


# ---------- messages ----------

def _fmt(v):
    return str(v).replace("**", "^").replace("sqrt", "√")


def generic_probe(diag: Diagnosis) -> str:
    ce = diag.counterexample
    if ce and ce.get("type", "").startswith("system"):
        import system as sysm
        return sysm.probe_text(ce)
    if not ce:
        return "Look closely at the circled line and the line just above it. Pick any small number for the letter and work out both lines. Do they give the same value?"
    if ce["type"] == "value":
        if ce["subs"]:
            var, val = next(iter(ce["subs"].items()))
            var = {"theta": "θ"}.get(var, var)
            return (f"Quick test. Put {var} = {val} into the line just above the circled one, and you get {_fmt(ce['before'])}.\n"
                    f"Now put {var} = {val} into your circled line. What do you get? Is it the same?")
        return ("Work out the line above the circled one as a single number. "
                "Now work out the circled line. Same number?")
    if ce["type"] == "roots":
        v = ce["var"]
        # Always test the STUDENT'S value. Naming a lost root would hand them the answer.
        if ce["gained"]:
            g = ce["gained"][0]
            return (f"Quick test. Your circled line means {v} = {_fmt(g)}.\n"
                    f"Put {v} = {_fmt(g)} into the line just above it. Is that line still true?")
        if ce["lost"]:
            return ("Your circled line has fewer answers than the line above it. "
                    f"Try a few small values of {v} (including 0 and negative numbers) in the line above. "
                    "Does any value work there that your line doesn't allow?")
    return "Work out the line above and your circled line with a small number. Do they agree?"


def _probe_text(s: Session) -> str:
    return s.rule.probe.question if s.rule else generic_probe(s.diag)


def _rung_text(s: Session) -> str:
    if s.rung == 0:
        return _probe_text(s)
    if s.rule and s.rung <= len(s.rule.ladder):
        return s.rule.ladder[s.rung - 1]
    if not s.rule and s.rung == 1:
        return ("Let's slow down. Compare the line above with your circled line. "
                "In words, what did you DO to get from one to the other? (e.g. 'I expanded the bracket', 'I moved 5 across')")
    if not s.rule and s.rung == 2:
        return "Redo just that one move, very slowly, writing every small step. Send me what you get."
    return reveal_step(s)


def reveal_step(s: Session) -> str:
    i = s.diag.first_wrong
    fix = s.corrected[i] if i is not None and i < len(s.corrected) else None
    mode = s.problem.get("mode", "solve")
    if fix and check_redo(s.diag.prev_state, fix, mode, s.diag.var):
        s.phase = "continue"
        s.accepted = s.steps[:i] + [fix]
        return (f"Let's do just this one line together. It should be:\n\n    {fix}\n\n"
                "Compare it with what you wrote. Can you see the difference? Now carry on from here and send me your next lines.")
    # No verified fix available: stay on the parallel example and ask for a redo
    s.phase = "redo"
    return "Let's try it together: rewrite only the circled line, one tiny step at a time, and send it to me."


def _is_question_line(line: str, start: str, mode: str) -> bool:
    """Is this line just the question copied out? Compares the unevaluated maths, so spacing,
    '4x' vs '4*x' and swapped sides don't matter, but '4x = 12' (a real step) is NOT the question."""
    def forms(text):
        out = set()
        try:
            parts = [parse(p, False) for p in _clean_for_compare(text).split("=")]
        except Exception:
            return out
        if len(parts) == 2:
            out.add(sp.srepr(parts[0]) + "|" + sp.srepr(parts[1]))
            out.add(sp.srepr(parts[1]) + "|" + sp.srepr(parts[0]))
        elif len(parts) == 1:
            out.add(sp.srepr(parts[0]))
        return out
    starts = [p for p in re.split(r"[;\n]", start) if p.strip()] if mode == "system" else [start]
    mine = forms(line)
    return bool(mine) and any(mine & forms(st) for st in starts)


def _clean_for_compare(text: str) -> str:
    return normalize_reply(text) if "=" in text else text


def _only_question(s: Session) -> bool:
    """No working yet: nothing written, or every line is just the question copied out."""
    if not s.steps:
        return True
    start = s.problem.get("start")
    if not start:
        return False
    mode = s.problem.get("mode", "solve")
    return all(_is_question_line(line, start, mode) for line in s.steps)


def opening(s: Session) -> str:
    d = s.diag
    mode = s.problem.get("mode", "solve")
    if d.first_wrong is None:
        if _only_question(s):
            # Nothing to check yet: switch to "work alongside" mode, every new line gets checked.
            s.phase = "continue"
            s.accepted = []
            return ("I can see the question, but no working yet. That's fine! "
                    "Write your first step and send it to me. I'll check every line as you go, without giving the answer.")
        unfinished = (not d.final_correct) if mode == "system" else not _is_final_line(s.steps[-1], mode) if s.steps else True
        if not s.steps or unfinished:
            s.phase = "continue"
            return ("Every line so far is correct ✓, but you haven't reached the final answer yet. "
                    "Send me your next line and I'll check it.")
        s.phase = "finished"
        return "I checked every line. Each one follows correctly from the one above. Nice work! ✓"
    n = d.first_wrong + 1
    ok = "" if n == 1 else ("Line 1 is correct ✓. " if n == 2 else f"Lines 1–{n - 1} are correct ✓. ")
    return (f"{ok}I've circled line {n}: something changes there that shouldn't.\n"
            f"I won't tell you what yet. Try this first:\n\n{_probe_text(s)}")


# ---------- the loop ----------

def start(problem: dict, steps: list[str], corrected: list[str] | None = None, boxes=None) -> Session:
    d = diagnose(problem, steps)
    rule = match_rule(d, problem.get("params")) if d.first_wrong is not None else None
    s = Session(uuid.uuid4().hex[:10], problem, steps, corrected or [], boxes or [], d, rule)
    s.original = list(steps)
    s.trap = rule
    s.accepted = steps[: d.first_wrong] if d.first_wrong is not None else list(steps)
    msg = opening(s)
    s.log.append(("tutor", msg))
    SESSIONS[s.id] = s
    while len(SESSIONS) > MAX_SESSIONS:          # in-memory store: drop the oldest (use Redis/SQLite in production)
        SESSIONS.pop(next(iter(SESSIONS)))
    return s


def _climb(s: Session, prefix: str) -> str:
    """Move one rung up. From rung 1 on we wait for the student to rewrite their line."""
    s.rung += 1
    s.rungs_used = max(s.rungs_used, s.rung)
    s.nudged = False
    s.phase = "redo"
    text = _rung_text(s)                       # reveal_step() may switch phase to "continue"
    if s.phase == "redo" and "redo" not in text.lower() and "rewrite" not in text.lower():
        text += "\n\nWhen you think you've got it, rewrite your circled line and send it to me."
    return f"{prefix}\n\n{text}" if prefix else text


def _looks_like_math_line(text: str) -> bool:
    return "=" in text and bool(re.search(r"[a-z0-9]", text))


def _try_redo(s: Session, text: str) -> bool:
    mode = s.problem.get("mode", "solve")
    return check_redo(s.diag.prev_state, text, mode, s.diag.var)


def _answers_probe(s: Session, text: str) -> bool:
    """Did they answer the probe correctly (e.g. 'x = 7') instead of rewriting their own line?"""
    if not s.rule or s.rule.probe.right_value is None:
        return False
    return sp.nsimplify(s.rule.probe.right_value) in numbers_in(text)


def _accept_redo(s: Session, text: str, rest: list[str] | None = None) -> str:
    i, mode = s.diag.first_wrong, s.problem.get("mode", "solve")
    line = text.strip()
    rest = rest or []
    jumped_to_answer = not rest and _is_final_line(line, mode) and not _is_final_line(s.steps[i], mode)
    if jumped_to_answer and s.pending_answer is None:
        # Right answer, but we haven't seen the broken line fixed. Ask once, never say "wrong".
        s.pending_answer = line
        s.phase = "redo"
        return (f"{line} is correct ✓! One more thing: what would you write instead of line {i + 1}? "
                "That's the line where the slip happened.")
    if s.pending_answer and not jumped_to_answer:
        s.accepted = s.steps[:i] + [line, s.pending_answer]
    else:
        s.accepted = s.steps[:i] + [line]
    s.pending_answer = None
    s.phase = "continue"
    return _check_continue(s, rest, praise="✓ That line is right now. You fixed it yourself.")


# ---------- Ravi: "now you be the teacher" ----------

YES = ("yes", "yeah", "yep", "ok", "okay", "sure", "show", "go", "haan", "ha", "ಹೌದು", "हाँ", "हां", "let's", "lets")
NO = ("no", "nope", "nah", "later", "skip", "bye", "not now", "ಬೇಡ", "नहीं")
ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "last": -1}


def _ravi(s: Session):
    return ravi_lib.BY_RULE.get(s.trap.id) if s.trap else None


def _offer_ravi(s: Session) -> str:
    if s.ravi_state is None and _ravi(s):
        s.ravi_state = "offered"
        return ("\n\nOne more, to check it really stuck? My friend Ravi tried a similar question "
                "and fell into a trap. Want to find his mistake? (yes / no)")
    return ""


def _ravi_line_number(text: str, n_lines: int) -> int | None:
    low = text.lower()
    for w, k in ORDINALS.items():
        if has_word(low, (w,)):
            return n_lines if k == -1 else k
    m = re.search(r"\b(\d{1,2})\b", low)
    if m and "=" not in low and 1 <= int(m.group(1)) <= n_lines:
        return int(m.group(1))
    return None


def _ravi_reply(s: Session, text: str, c: dict) -> str:
    p = _ravi(s)
    low = c["low"]
    if s.ravi_state == "offered":
        if c["math"] and not has_word(low, YES):
            return "You're all done with your question ✓ Want to try spotting Ravi's mistake? (yes / no)"
        if has_word(low, NO) and not has_word(low, YES):
            s.ravi_state = "declined"
            return "No problem! Great work today. Upload another attempt whenever you like."
        s.ravi_state, s.ravi_tries = "find", 0
        return (f"Here's Ravi's working for: {p.question}\n\n"
                "He says he's finished, but one line is wrong. Which line number did Ravi get wrong?")

    d = diagnose(ravi_lib.problem_dict(p), p.lines)
    if s.ravi_state == "find":
        # a student may jump straight to writing the corrected line
        if c["math"] and check_redo(d.prev_state, c["math"][0], p.mode, d.var):
            return _ravi_done(s, c["math"][0], found_alone=True)
        k = _ravi_line_number(text, len(p.lines))
        if c["stuck"] or k is None:
            s.ravi_tries += 1
            if s.ravi_tries >= 2:
                s.ravi_state, s.ravi_tries = "fix", 0
                return (f"It's line {p.wrong + 1}. Check it against the line above it, like your tiny test. "
                        f"What should Ravi have written on line {p.wrong + 1}?")
            return ("Check Ravi's lines one by one against the line above, exactly like you checked your own. "
                    "Send me the number of the first line that's wrong (for example: 2).")
        if k == p.wrong + 1:
            s.ravi_state, s.ravi_tries = "fix", 0
            return f"Yes! Line {k} is where Ravi slipped. Now be his teacher: what should line {k} say?"
        s.ravi_tries += 1
        if s.ravi_tries >= 2:
            s.ravi_state, s.ravi_tries = "fix", 0
            return (f"Line {k} is actually fine. It's line {p.wrong + 1}. "
                    f"What should Ravi have written on line {p.wrong + 1}?")
        return f"Line {k} is fine. It follows from the line above. Look again: which line is the first one that's wrong?"

    # fix
    if c["math"] and check_redo(d.prev_state, c["math"][0], p.mode, d.var):
        return _ravi_done(s, c["math"][0])
    s.ravi_tries += 1
    if s.ravi_tries >= 2:
        return _ravi_done(s, None)
    hint = s.trap.ladder[-1] if s.trap and s.trap.ladder else "Use the same fix you made on your own line."
    return f"Not quite. Here's a reminder of the same move on other numbers:\n\n{hint.split('Now redo')[0].strip()}\n\nTry Ravi's line again."


def _ravi_done(s: Session, line: str | None, found_alone: bool = False) -> str:
    p = _ravi(s)
    s.ravi_state = "done"
    s.ravi_fixed_line = line or p.fix
    if line is None:
        return (f"Ravi should have written:\n\n    {p.fix}\n\nCompare it with your try. "
                f"It's the same trap you met today: he {s.trap.student_words}.")
    who = "You found AND fixed Ravi's line in one go." if found_alone else "Spot on, that's exactly what Ravi needed."
    return (f"🎓 {who} You just taught someone else the trap you fell into today: "
            f"he {s.trap.student_words}. That's how you know it really stuck.")


def _finish_with_pending(s: Session) -> str:
    """They gave the right answer but couldn't/didn't rewrite the line: accept it, don't punish."""
    s.accepted = s.steps[: s.diag.first_wrong] + [s.pending_answer]
    s.pending_answer = None
    s.phase = "finished"
    bug = f" The slip on that line: you {s.rule.student_words}. Watch for it next time." if s.rule else ""
    return "No problem, your answer is right ✓." + bug + _offer_ravi(s)


def _is_final_line(line: str, mode: str) -> bool:
    """Is this line a finished answer (not just a correct intermediate line)?"""
    if mode == "system":
        import system as sysm
        return bool(sysm.assigned(line))
    last = parse_step(line, mode)
    if mode == "solve":
        return last.kind == "answer"
    if last.kind != "chain":
        return False
    e = last.chain_u[-1]
    if not sp.sympify(e).free_symbols:
        return isinstance(e, sp.Number) or (isinstance(e, sp.Mul) and e.args[0] == -1 and isinstance(e.args[1], sp.Number))
    # expanded: no bracket left that still needs multiplying out
    return not any((isinstance(n, sp.Pow) and isinstance(n.base, sp.Add)) or
                   (isinstance(n, sp.Mul) and any(isinstance(a, sp.Add) for a in n.args))
                   for n in sp.preorder_traversal(e))


def _finished_form(s: Session) -> bool:
    mode = s.problem.get("mode", "solve")
    if mode == "system":
        import system as sysm
        _, _, syms = sysm.solve_system(s.problem["start"])
        got = {}
        for line in s.accepted:
            got.update(sysm.assigned(line))
        return all(k in got for k in syms)
    return _is_final_line(s.accepted[-1], mode)


def _unreadable_line(s: Session, new_lines: list[str]) -> str | None:
    """A new line that SymPy can neither confirm nor flag as wrong (e.g. '= 5' while solving).
    We must not tick it, and we must not call it wrong: ask for it in a clearer form."""
    mode = s.problem.get("mode", "solve")
    trial = list(s.accepted)
    for line in new_lines:
        d = diagnose(s.problem, trial + [line])
        if d.first_wrong is not None:
            return None                       # a real slip: the normal path handles it
        if trial:
            prev = d.states[len(trial) - 1]
        else:                                  # first line of work: compare with the question itself
            prev = state_of(parse_step(s.problem["start"], mode)) if s.problem.get("start") else None
        if prev is not None and not check_redo(prev, line, mode, d.var):
            return line
        trial.append(line)
    return None


FIRST_STEP_HINTS = {
    "solve": ["Start small: what is stuck to the x-term on the left? Do the opposite to BOTH sides to remove it.",
              "Write the question again, then add, subtract, multiply or divide BOTH sides by the same thing, "
              "so x gets a little closer to being on its own. Send me that one line.",
              "Here's the same first step on a different question: 2x + 7 = 13 → 2x = 13 − 7 (the +7 moves across and "
              "becomes −7). Now do that kind of step on yours."],
    "system": ["Look at the two equations. Can you add or subtract them so that one letter disappears?",
               "Line the equations up one under the other and add them. Which letter cancels out? Send me the line you get.",
               "Here's the same first step on a different pair: x + y = 7 and x − y = 1 → adding them gives 2x = 8. "
               "Now try it on yours."],
    "chain": ["Start with the part that has to be done first: a bracket, a power, or a square root. Work out just that part.",
              "Copy the question and replace ONE part of it with its value. Send me that line.",
              "Here's the same first step on a different question: (3 + 2)² → 5² (work out the bracket first). "
              "Now do one step like that on yours."],
}


def _continue_hint(s: Session) -> str:
    """'I don't know' while writing new lines: a more concrete nudge each time, never the answer."""
    mode = s.problem.get("mode", "solve")
    s.stuck_count += 1
    s.rungs_used = max(s.rungs_used, min(s.stuck_count, 3))          # fill the "Hints used" dots
    start = s.problem.get("start", "")
    only_question = not s.accepted or all(_is_question_line(l, start, mode) for l in s.accepted)
    hints = FIRST_STEP_HINTS.get(mode, FIRST_STEP_HINTS["chain"])
    if only_question:
        return hints[min(s.stuck_count, len(hints)) - 1]
    last = s.accepted[-1]
    if s.stuck_count == 1:
        return f"You're close. Your last correct line is:\n\n    {last}\n\nDo just one small step from it and send me the new line."
    if s.stuck_count == 2:
        return (f"Look at {last}. Which single operation (add, subtract, multiply, divide, expand) brings you closer "
                "to the answer? Write the line after you do just that.")
    return hints[-1]


def _ever_slipped(s: Session) -> bool:
    """Was a wrong line ever circled in this session (as opposed to just working step by step)?"""
    return any("I've circled line" in m or "has a new slip" in m for who, m in s.log if who == "tutor")


def _stamp(s: Session) -> str:
    if s.phase != "finished":
        return ""
    if not _ever_slipped(s):
        return "Solved ✓"
    return "Done ✓" if s.rungs_used >= 4 else "Fixed it yourself"


def _check_continue(s: Session, new_lines: list[str], praise: str = "") -> str:
    new_lines = [l for l in new_lines if l.strip()]
    bad = _unreadable_line(s, new_lines)
    if bad is not None:
        eg = "x = 5" if s.problem.get("mode", "solve") == "solve" else "= 4x^2 + 12x + 9"
        return (f"{praise}\n\n" if praise else "") + \
            f"I couldn't check '{bad}' as a full line. Could you write it as a complete line, like `{eg}`?"
    s.accepted += new_lines
    d = diagnose(s.problem, s.accepted)
    if d.first_wrong is not None:
        # a NEW slip later on: start a fresh cycle on that line
        keep = 0                                       # boxes only fit lines still as read from the photo
        while keep < min(len(s.accepted), len(s.original), len(s.boxes)) and s.accepted[keep] == s.original[keep]:
            keep += 1
        s.diag, s.steps, s.boxes = d, list(s.accepted), s.boxes[:keep]
        s.rule = match_rule(d, s.problem.get("params"))
        s.trap = s.rule or s.trap
        s.rung, s.phase = 0, "probe"
        s.accepted = s.accepted[: d.first_wrong]
        return (f"{praise}\n\n" if praise else "") + \
            f"Good progress, but line {d.first_wrong + 1} has a new slip. Try this:\n\n{_probe_text(s)}"
    if d.final_correct and _finished_form(s):
        s.phase = "finished"
        bug = f" The trap was: you {s.rule.student_words}. Watch for it next time." if s.rule else ""
        had_slip = s.original != s.accepted and _ever_slipped(s)
        if not had_slip:
            head = "🎉 Solved, and every line checks out. No mistakes along the way!"
        elif s.rungs_used >= 4:
            head = "✓ Done, and every line checks out. This one needed a bit of help, and that's completely fine."
        else:
            head = "🎉 Done, and every line checks out. You found and fixed the mistake yourself."
        return (f"{praise}\n\n" if praise else "") + head + bug + _offer_ravi(s)
    return (f"{praise} " if praise else "✓ Correct so far. ") + "Keep going and send me your next line."


def _classify(s: Session, text: str) -> dict:
    """Decide what kind of reply this is BEFORE any phase logic, so every phase treats edge cases the same."""
    raw = (text or "")[:MAX_REPLY]
    low = raw.strip().lower()
    mode = s.problem.get("mode", "solve")
    var = str(s.diag.var) if s.diag.var is not None else "x"
    lines = []
    for ln in raw.replace(";", "\n").splitlines():
        n = normalize_reply(ln)
        if not n:
            continue
        bare = re.sub(r"[\s?!.,🙂😅]+$", "", ln.strip())
        if "=" not in n and mode == "solve" and re.fullmatch(r"-?[0-9][0-9./±\s()+\-*sqrt^]*", n) \
                and re.fullmatch(r"-?[0-9][0-9./±\s()+\-*√^]*", bare):
            n = f"{var} = {n}"                 # a bare '3' while solving means 'x = 3'
        if "=" not in n and mode == "chain" and re.search(r"[0-9a-z]", n) and len(lines) == 0 and s.phase == "continue":
            n = "= " + n                       # '39' while continuing an evaluation means '= 39'
        lines.append(n)
    math_lines = [l for l in lines if _looks_like_math_line(l)]
    only_marks = "?" in raw and bool(re.fullmatch(r"[\s?.!]*", raw))   # '?' / '???' = confused; empty = off-topic
    stuck = has_word(low, STUCK_WORDS) or only_marks
    asks_answer = has_word(low, ASK_ANSWER_WORDS) and not math_lines and not has_word(low, MISMATCH_WORDS)
    known = has_word(low, MISMATCH_WORDS + YES_WORDS + ("works", "missing", "lost", "zero"))
    offtopic = not stuck and not asks_answer and not known and not re.search(r"\d", low) and not math_lines
    return {"low": low, "math": math_lines, "nums": numbers_in(" ".join(lines) or low),
            "stuck": stuck or asks_answer, "asks_answer": asks_answer, "offtopic": offtopic}


def _help_prefix(c: dict, default: str) -> str:
    if c["asks_answer"]:
        return "I won't hand you the answer, because then you'd miss the 'aha'. Here's a bigger hint instead."
    return "No problem, let's take a smaller step." if c["stuck"] else default


def _try_math(s: Session, c: dict) -> str | None:
    """If the first maths line correctly fixes the circled line, accept it (plus any lines after it)."""
    if c["math"] and _try_redo(s, c["math"][0]):
        return _accept_redo(s, c["math"][0], c["math"][1:])
    return None


def reply(sid: str, text: str) -> tuple[Session, str]:
    s = SESSIONS[sid]
    s.log.append(("student", text))
    c = _classify(s, text)
    low = c["low"]

    if s.phase == "finished" and s.ravi_state in ("offered", "find", "fix"):
        msg = _ravi_reply(s, text, c)

    elif s.phase == "finished":
        msg = "We're done with this one! Upload another attempt whenever you like."

    elif c["offtopic"] and s.offtopic < 2:
        # 'hello', 'ok', 'lol', an empty message... gently steer back, don't count it as confusion
        s.offtopic += 1
        msg = ("Let's stay with this problem 🙂 Have a go at the question above. "
               "You can send a number, rewrite your line, or tap 'I don't know' if you're stuck.")

    elif s.phase == "continue":
        if c["math"]:
            msg = _check_continue(s, c["math"])
        elif c["stuck"]:
            msg = _continue_hint(s)
        else:
            msg = "Send me your next line of working (for example, the next equation you'd write)."

    elif s.phase == "redo":
        accepted = _try_math(s, c)   # a correct line wins, even with "idk" around it
        if accepted:
            msg = accepted
        elif s.pending_answer:
            msg = _finish_with_pending(s)
        elif not c["stuck"] and not s.nudged and _answers_probe(s, " ".join(c["math"]) or low):
            s.nudged = True                    # they solved the small example, not their own line
            msg = ("That's right for the small example! ✓ Now do exactly the same thing to YOUR circled line "
                   "and send me the rewritten line.")
        elif not c["stuck"] and not c["math"] and not s.nudged:
            s.nudged = True                    # they answered the question in words: let them apply it
            msg = "Good thinking. Now use that idea: rewrite your circled line and send it to me."
        else:
            msg = _climb(s, _help_prefix(c, "Not quite yet. That's okay, let's make it easier."))

    else:  # probe
        accepted = _try_math(s, c)   # a correct line wins, even with "idk" around it
        if accepted:
            msg = accepted                     # they jumped straight to the fix
        else:
            nums, noticed = c["nums"], False
            said_mismatch = has_word(low, MISMATCH_WORDS)
            if s.rule and s.rule.probe.right_value is not None:
                right = sp.nsimplify(s.rule.probe.right_value)
                wrong = s.rule.probe.wrong_value
                still_buggy = wrong is not None and sp.nsimplify(wrong) in nums and right not in nums and not said_mismatch
                noticed = (right in nums or said_mismatch) and not still_buggy
            elif s.rule:  # probe with no fixed right value (e.g. lost root): "yes it works"/"0 is missing"
                noticed = has_word(low, ("yes", "works", "missing", "zero", "lost", "0"))
            else:
                ce = s.diag.counterexample or {}
                if ce.get("type", "").startswith("system"):   # "does it work? / are both true?" -> no
                    noticed = said_mismatch
                elif ce.get("type") == "value":
                    noticed = sp.nsimplify(ce["after"]) in nums or said_mismatch
                elif ce.get("gained"):            # "is the line above still true with your value?" -> no
                    noticed = said_mismatch
                else:                              # "does another value work?" -> yes / names it
                    noticed = has_word(low, ("yes", "works", "true", "missing", "lost")) or bool(nums)
            if noticed and not c["stuck"]:
                reveal = s.rule.probe.reveal if s.rule else "The two lines don't agree, so the circled step changed the maths."
                s.phase = "redo"
                msg = (f"Exactly! {reveal}\n\nYou just caught the problem yourself. "
                       f"Now go back to your circled line and rewrite only that line.")
            else:
                msg = _climb(s, _help_prefix(c, "Hmm, let's look at it another way."))

    s.log.append(("tutor", msg))
    return s, msg


def public_state(s: Session) -> dict:
    return {
        "session_id": s.id,
        "phase": s.phase,
        # once the broken line is fixed, show the student's corrected working, not the old wrong lines
        "highlight": None if s.phase in ("continue", "finished") else s.diag.first_wrong,
        "support_level": s.rung,
        "max_support_used": s.rungs_used,
        "diagnosis": {                       # teacher view: never shown in the student chat
            "rule": s.rule.id if s.rule else None,
            "rule_name": s.rule.name if s.rule else "unknown slip (generic counterexample probe)",
            "reason": s.diag.reason,
        },
        "steps": s.accepted if s.phase in ("continue", "finished") and s.accepted else s.steps,
        "boxes": s.boxes,
        "stamp": _stamp(s),
        "can_reply": s.phase != "finished" or s.ravi_state in ("offered", "find", "fix"),
        "quick": _quick(s),
        "ravi": _ravi_card(s),
    }


def _quick(s: Session) -> list[str]:
    if s.phase == "finished":
        return {"offered": ["Yes, show me", "No thanks"], "find": ["I don't know"], "fix": ["I don't know"]}.get(s.ravi_state, [])
    if s.phase == "probe":
        return ["I don't know", "They don't match"]
    return ["I don't know"]


def _ravi_card(s: Session) -> dict | None:
    if s.ravi_state not in ("find", "fix", "done"):
        return None
    p = _ravi(s)
    return {"name": "Ravi", "question": p.question, "lines": p.lines,
            "circled": p.wrong if s.ravi_state in ("fix", "done") else None,
            "fixed": s.ravi_fixed_line if s.ravi_state == "done" else None}
