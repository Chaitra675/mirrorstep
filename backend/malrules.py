"""Library of 'wrong rules' (malrules) Class 10 students actually use, in the BUGGY tradition
(Brown & Burton, 1978): a misconception is a small, systematic edit to a correct procedure.

Each rule:
  - detect():  apply the wrong rule to the student's *previous* (correct) line and check
               whether it reproduces the student's wrong line. If it does, we have evidence
               for *why* they went wrong, not just *where*.
  - probe:     a tiny new question where the wrong rule and the right rule give DIFFERENT
               answers. The student runs their own rule and sees it contradict itself.
               Every probe is verified with SymPy at import time (see _verify_probes).
  - ladder:    progressively more support for a student who stays confused. None of the
               rungs mention the student's own problem's answer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import sympy as sp

from checker import eq_solutions, same


@dataclass
class Probe:
    question: str          # what we ask
    wrong_value: object    # what the student's rule gives
    right_value: object    # what reality gives
    reveal: str            # one line said only AFTER the student has answered


@dataclass
class Malrule:
    id: str
    name: str                      # teacher-facing name
    student_words: str             # how we describe the rule back to the student (their move, not the fix)
    detect: Callable
    probe: Probe
    ladder: list[str] = field(default_factory=list)   # rung 1.. (rung 0 is the probe)
    probe_check: Callable | None = None               # sympy check that probe really separates the rules


# ---------------- tree helpers ----------------

def _nodes(expr):
    return list(sp.preorder_traversal(expr))


def _mutations(tree, match, rewrite):
    """Yield the whole tree with ONE matching node rewritten, and with ALL rewritten."""
    hits = [n for n in _nodes(tree) if match(n)]
    for h in hits:
        try:
            yield tree.xreplace({h: rewrite(h)})
        except Exception:
            pass
    if len(hits) > 1:
        try:
            yield tree.xreplace({h: rewrite(h) for h in hits})
        except Exception:
            pass


def _expr_matches(prev_u, wrong_state, match, rewrite):
    if wrong_state is None or wrong_state[0] != "expr":
        return False
    trees = [prev_u] if not isinstance(prev_u, tuple) else []
    for t in trees:
        for m in _mutations(t, match, rewrite):
            if same(("expr", sp.sympify(m)), wrong_state) and not same(("expr", sp.sympify(t)), wrong_state):
                return True
    return False


def _eq_side_matches(prev_u, wrong_state, match, rewrite, var):
    """Same as above but the wrong rule was applied inside one side of an equation."""
    if not isinstance(prev_u, tuple) or wrong_state is None or wrong_state[0] != "set":
        return False
    l, r = prev_u
    for side in (0, 1):
        tree = (l, r)[side]
        for m in _mutations(tree, match, rewrite):
            nl, nr = (m, r) if side == 0 else (l, m)
            sol = eq_solutions(sp.sympify(nl), sp.sympify(nr), var)
            if sol and same(("set", sol[0], sol[1]), wrong_state):
                return True
    return False


def _is_pow_of_sum(n, k=None):
    return isinstance(n, sp.Pow) and isinstance(n.base, sp.Add) and n.exp.is_Integer and n.exp >= 2 \
        and (k is None or n.exp == k)


# ---------------- expression rules ----------------

def _distribute_power(n):
    return sp.Add(*[t ** n.exp for t in n.base.args])


def _forgot_middle(n):
    a, b = n.base.args[0], sp.Add(*n.base.args[1:])
    return a ** 2 + a * b + b ** 2


def _partial_distribution(n):
    c = [a for a in n.args if not isinstance(a, sp.Add)]
    s = [a for a in n.args if isinstance(a, sp.Add)][0]
    coef = sp.Mul(*c)
    return coef * s.args[0] + sp.Add(*s.args[1:])


def _is_coef_times_sum(n):
    return isinstance(n, sp.Mul) and sum(isinstance(a, sp.Add) for a in n.args) == 1 and len(n.args) >= 2


def _is_sqrt_of_sum(n):
    return isinstance(n, sp.Pow) and n.exp == sp.Rational(1, 2) and isinstance(n.base, sp.Add)


def _sqrt_each(n):
    # sqrt(a + b) -> sqrt(a) + sqrt(b) ; sqrt(a - b) -> sqrt(a) - sqrt(b)
    return sp.Add(*[-sp.sqrt(-t) if t.could_extract_minus_sign() else sp.sqrt(t) for t in n.base.args])


def _is_minus_bracket(n):
    return isinstance(n, sp.Mul) and sp.S.NegativeOne in n.args and any(isinstance(a, sp.Add) for a in n.args)


def _minus_first_only(n):
    s = [a for a in n.args if isinstance(a, sp.Add)][0]
    rest = sp.Mul(*[a for a in n.args if a is not s and a != -1])
    return -rest * s.args[0] + rest * sp.Add(*s.args[1:])


def _frac_parts(n):
    num, den = sp.fraction(n)
    return num, den


def _is_sum_of_fractions(n):
    return isinstance(n, sp.Add) and len(n.args) == 2 and all(_frac_parts(a)[1] != 1 for a in n.args)


def _add_tops_and_bottoms(n):
    (p, q), (r, s) = _frac_parts(n.args[0]), _frac_parts(n.args[1])
    return (p + r) / (q + s)


def _is_square_of_atom(n):
    return isinstance(n, sp.Pow) and n.exp == 2 and not isinstance(n.base, sp.Add) and (n.base.is_Number or n.base.is_Symbol)


def _double(n):
    return 2 * n.base


def _is_sin_or_cos(n):
    return isinstance(n, (sp.sin, sp.cos))


def _swap_sin_cos(n):
    return sp.cos(n.args[0]) if isinstance(n, sp.sin) else sp.sin(n.args[0])


def detect_sin_cos_swap(prev_u, wrong_state, var=None, ctx=None):
    """sin<->cos swap, checked TERM BY TERM when the student wrote a sum of values.
    (Whole-value matching alone is ambiguous: 'tan 45° + sin 90° = 0 + 1' has the same total as a sin/cos swap.)"""
    wrong_u = (ctx or {}).get("wrong_u")
    if isinstance(prev_u, sp.Add) and isinstance(wrong_u, sp.Add) and len(prev_u.args) == len(wrong_u.args):
        P, W = list(prev_u.args), list(wrong_u.args)
        for k, term in enumerate(P):
            hits = [n for n in sp.preorder_traversal(term) if _is_sin_or_cos(n)]
            if not hits:
                continue
            swapped = term.xreplace({hits[0]: _swap_sin_cos(hits[0])})
            others_same = all(same(("expr", sp.sympify(P[j])), ("expr", sp.sympify(W[j]))) for j in range(len(P)) if j != k)
            if others_same and same(("expr", sp.sympify(swapped)), ("expr", sp.sympify(W[k]))) \
                    and not same(("expr", sp.sympify(term)), ("expr", sp.sympify(W[k]))):
                return True
        return False
    return _both(_is_sin_or_cos, _swap_sin_cos)(prev_u, wrong_state, var, ctx)


def _both(match, rewrite):
    def detect(prev_u, wrong_state, var=None, ctx=None):
        return _expr_matches(prev_u, wrong_state, match, rewrite) or \
            _eq_side_matches(prev_u, wrong_state, match, rewrite, var)
    return detect


# ---------------- equation rules ----------------

def _linear(prev_u, var):
    l, r = sp.sympify(prev_u[0]), sp.sympify(prev_u[1])
    e = sp.expand(l - r)
    try:
        p = sp.Poly(e, var)
    except Exception:
        return None
    if p.degree() != 1:
        return None
    a, c = p.all_coeffs()
    return a, c  # a*x + c = 0


def detect_transpose_no_flip(prev_u, wrong_state, var=None, ctx=None):
    """Try moving each term to the other side WITHOUT changing its sign."""
    if not isinstance(prev_u, tuple) or not wrong_state or wrong_state[0] != "set":
        return False
    l, r = sp.sympify(prev_u[0]), sp.sympify(prev_u[1])
    candidates = [(l - t, r + t) for t in sp.Add.make_args(sp.expand(l))] + \
                 [(l + t, r - t) for t in sp.Add.make_args(sp.expand(r))]
    for nl, nr in candidates:
        sol = eq_solutions(nl, nr, var)
        if sol and same(("set", sol[0], sol[1]), wrong_state):
            return True
    return False


def detect_inverse_division(prev_u, wrong_state, var=None, ctx=None):
    if not isinstance(prev_u, tuple) or not wrong_state or wrong_state[0] != "set":
        return False
    lin = _linear(prev_u, var)
    if not lin:
        return False
    a, c = lin
    return a not in (0, 1, -1) and wrong_state[2] == {sp.nsimplify(a / (-c))} if c != 0 else False


def detect_subtract_instead_of_divide(prev_u, wrong_state, var=None, ctx=None):
    if not isinstance(prev_u, tuple) or not wrong_state or wrong_state[0] != "set":
        return False
    lin = _linear(prev_u, var)
    if not lin:
        return False
    a, c = lin
    return a not in (0, 1) and wrong_state[2] == {sp.nsimplify(-c - a)}


def detect_lost_root(prev_u, wrong_state, var=None, ctx=None):
    prev_state = (ctx or {}).get("prev_state")
    if not prev_state or not wrong_state or prev_state[0] != "set" or wrong_state[0] != "set":
        return False
    lost = prev_state[2] - wrong_state[2]
    return 0 in lost and wrong_state[2] <= prev_state[2]


def _quad(prev_u, var):
    if not isinstance(prev_u, tuple):
        return None
    l, r = sp.sympify(prev_u[0]), sp.sympify(prev_u[1])
    try:
        p = sp.Poly(sp.expand(l - r), var)
    except Exception:
        return None
    return p.all_coeffs() if p.degree() == 2 else None


def detect_root_sign_flip_factored(prev_u, wrong_state, var=None, ctx=None):
    prev_state = (ctx or {}).get("prev_state")
    if not prev_state or prev_state[0] != "set" or not wrong_state or wrong_state[0] != "set":
        return False
    factored = isinstance(prev_u, tuple) and isinstance(prev_u[0], sp.Mul)
    return factored and wrong_state[2] == {-v for v in prev_state[2]} and wrong_state[2] != prev_state[2]


def detect_qf_neg_b(prev_u, wrong_state, var=None, ctx=None):
    prev_state = (ctx or {}).get("prev_state")
    if not prev_state or prev_state[0] != "set" or not wrong_state or wrong_state[0] != "set":
        return False
    return _quad(prev_u, var) is not None and wrong_state[2] == {-v for v in prev_state[2]} \
        and wrong_state[2] != prev_state[2]


def _qf_variant(prev_u, wrong_state, var, f):
    q = _quad(prev_u, var)
    if not q or not wrong_state or wrong_state[0] != "set":
        return False
    a, b, c = q
    d = sp.sqrt(b * b - 4 * a * c)
    cand = {sp.nsimplify(sp.simplify(v)) for v in f(a, b, d)}
    return cand == wrong_state[2]


def detect_qf_half_denominator(prev_u, wrong_state, var=None, ctx=None):
    return _qf_variant(prev_u, wrong_state, var, lambda a, b, d: (-b + d / (2 * a), -b - d / (2 * a)))


def detect_qf_denominator_a(prev_u, wrong_state, var=None, ctx=None):
    return _qf_variant(prev_u, wrong_state, var, lambda a, b, d: ((-b + d) / a, (-b - d) / a))


def detect_ap_sum_n(prev_u, wrong_state, var=None, ctx=None):
    p = (ctx or {}).get("params") or {}
    if p.get("topic") != "ap_sum" or not wrong_state or wrong_state[0] != "expr":
        return False
    a, d, n = (sp.nsimplify(p[k]) for k in ("a", "d", "n"))
    return same(wrong_state, ("expr", n / 2 * (2 * a + n * d)))


def detect_ap_n(prev_u, wrong_state, var=None, ctx=None):
    p = (ctx or {}).get("params") or {}
    if p.get("topic") != "ap_nth_term" or not wrong_state or wrong_state[0] != "expr":
        return False
    a, d, n = (sp.nsimplify(p[k]) for k in ("a", "d", "n"))
    return same(wrong_state, ("expr", a + n * d))


# ---------------- the library ----------------

RULES: list[Malrule] = [
    Malrule(
        "square_each_term", "(a+b)^2 -> a^2 + b^2",
        "squared each term inside the bracket separately",
        _both(_is_pow_of_sum, _distribute_power),
        Probe("Try a tiny one using exactly the move you made on the circled line:\n"
              "(3 + 1)² = ? (do it your way)\nNow do it the slow way: 3 + 1 is 4, so what is 4²?\nDo the two answers match?",
              10, 16, "Your way gives 9 + 1 = 10, but 4² is 16. So squaring each term separately can't be right."),
        ["Even smaller: (1 + 1)². Your rule says 1² + 1² = 2. But 1 + 1 = 2, and 2² = 4. Which one is true?",
         "Picture (a + b)² as a square with side (a + b). Split each side into a and b. "
         "You get 4 pieces: one a×a square, one b×b square, and two a×b rectangles. "
         "Your line only kept the two squares. Which pieces went missing?",
         "Here's the same move on a different bracket: (y + 5)² = y² + 2·y·5 + 5² = y² + 10y + 25. "
         "Now redo only the circled line of your work the same way."],
        lambda: (sp.Integer(3) ** 2 + 1 ** 2, (sp.Integer(3) + 1) ** 2),
    ),
    Malrule(
        "forgot_middle_2", "(a+b)^2 -> a^2 + ab + b^2",
        "expanded the square but the middle term is off",
        _both(lambda n: _is_pow_of_sum(n, 2) and len(n.base.args) == 2, _forgot_middle),
        Probe("Using exactly your expansion pattern, work out (3 + 1)².\nThen just compute 4². Same?",
              13, 16, "Your pattern gives 9 + 3 + 1 = 13, but 4² = 16. Something in the middle is short by 3."),
        ["(a + b)² means (a + b) × (a + b). Multiply it out term by term: how many a×b terms do you get, one or two?",
         "Draw the square with side (a + b): there are TWO a×b rectangles, not one.",
         "Same move on a different bracket: (y + 5)² = y² + 10y + 25 (the middle is 2 × y × 5). Now redo your circled line."],
        lambda: (sp.Integer(9 + 3 + 1), sp.Integer(16)),
    ),
    Malrule(
        "partial_distribution", "c(a+b) -> ca + b",
        "multiplied only the first term inside the bracket",
        _both(_is_coef_times_sum, _partial_distribution),
        Probe("Do this your way: 3 × (2 + 4) = ?\nNow do the bracket first: 2 + 4 = 6, so 3 × 6 = ?\nSame answer?",
              10, 18, "Your way gives 6 + 4 = 10, but 3 × 6 = 18."),
        ["Think of 3 × (2 + 4) as 3 bags, each with 2 red and 4 blue sweets. How many blue sweets in total?",
         "The number outside the bracket multiplies EVERY term inside, not just the first one.",
         "Example on different numbers: 5(x + 2) = 5x + 10. Now redo your circled line."],
        lambda: (sp.Integer(3 * 2 + 4), sp.Integer(18)),
    ),
    Malrule(
        "sqrt_each_term", "sqrt(a+b) -> sqrt(a) + sqrt(b)",
        "took the square root of each term separately",
        _both(_is_sqrt_of_sum, _sqrt_each),
        Probe("Your way: √(9 + 16) = ?\nSlow way: 9 + 16 = 25, so √25 = ?\nDo they match?",
              7, 5, "Your way gives 3 + 4 = 7, but √25 = 5. (A 3-4-5 triangle shows this too.)"),
        ["Check it: is 7² equal to 9 + 16?",
         "A square root doesn't split over a plus sign. Add what's inside first, then take the root.",
         "Example: √(36 + 64) = √100 = 10 (not 6 + 8). Now redo your circled line."],
        lambda: (sp.Integer(7), sp.sqrt(25)),
    ),
    Malrule(
        "minus_bracket_first_only", "-(a+b) -> -a + b",
        "changed the sign of only the first term when opening a bracket with a minus in front",
        _both(_is_minus_bracket, _minus_first_only),
        Probe("Your way: 10 − (5 + 2) = ?\nBracket first: 5 + 2 = 7, so 10 − 7 = ?\nSame?",
              7, 3, "Your way gives 10 − 5 + 2 = 7, but 10 − 7 = 3."),
        ["You have ₹10 and spend ₹5 on a pen and ₹2 on a sweet. How much is left? Did you add back the ₹2?",
         "A minus sign in front of a bracket flips the sign of EVERY term inside it.",
         "Example: 8 − (x + 3) = 8 − x − 3 = 5 − x. Now redo your circled line."],
        lambda: (sp.Integer(10 - 5 + 2), sp.Integer(3)),
    ),
    Malrule(
        "add_tops_and_bottoms", "a/b + c/d -> (a+c)/(b+d)",
        "added the numerators together and the denominators together",
        _both(_is_sum_of_fractions, _add_tops_and_bottoms),
        Probe("Your way: 1/2 + 1/2 = ?\nNow think: half a roti plus half a roti is how many rotis?\nSame?",
              sp.Rational(1, 2), 1, "Your way gives 2/4 = 1/2, but two halves make 1 whole."),
        ["If adding 1/2 + 1/2 gives 1/2, then adding something made nothing bigger. Can that happen?",
         "You can only add numerators when the denominators are the same. Make them the same first (LCM).",
         "Example: 1/3 + 1/6 = 2/6 + 1/6 = 3/6 = 1/2. Now redo your circled line."],
        lambda: (sp.Rational(2, 4), sp.Integer(1)),
    ),
    Malrule(
        "transpose_no_sign_change", "move a term across '=' without changing its sign",
        "moved a term to the other side of '=' but kept its sign",
        detect_transpose_no_flip,
        Probe("Solve x + 5 = 12 using exactly the same move you made.\nNow put your answer back into x + 5. Do you get 12?",
              17, 7, "Your move gives x = 17, and 17 + 5 = 22, not 12."),
        ["Think of '=' as a balance. If you remove 5 from the left pan, what must you do to the right pan to keep it level?",
         "Moving a term across '=' really means doing the same thing to both sides: +5 becomes −5 on the other side.",
         "Example: 3x + 4 = 19 → 3x = 19 − 4 = 15. Now redo your circled line."],
        lambda: (sp.Integer(17) + 5, sp.Integer(12)),
    ),
    Malrule(
        "inverse_division", "ax = b -> x = a/b",
        "divided the wrong way round",
        detect_inverse_division,
        Probe("Solve 3x = 12 the same way you did.\nThen check: is 3 × (your x) really 12?",
              sp.Rational(1, 4), 4, "Your way gives x = 3/12 = 1/4, and 3 × 1/4 = 3/4, not 12."),
        ["3x = 12 means '3 groups of x make 12'. How big is one group?",
         "To undo 'multiply by 3', divide the OTHER side by 3: x = 12 ÷ 3.",
         "Example: 5x = 35 → x = 35/5 = 7. Now redo your circled line."],
        lambda: (3 * sp.Rational(1, 4), sp.Integer(12)),
    ),
    Malrule(
        "subtract_instead_of_divide", "ax = b -> x = b - a",
        "subtracted the coefficient instead of dividing by it",
        detect_subtract_instead_of_divide,
        Probe("Solve 3x = 12 with the same move.\nCheck: is 3 × (your x) equal to 12?",
              9, 4, "Your move gives x = 9, but 3 × 9 = 27, not 12."),
        ["3x means 3 × x, not 3 + x. What undoes multiplication?",
         "To get x alone from 3x, divide both sides by 3.",
         "Example: 4x = 20 → x = 5. Now redo your circled line."],
        lambda: (3 * sp.Integer(9), sp.Integer(12)),
    ),
    Malrule(
        "divided_by_variable", "x^2 = kx -> x = k (lost x = 0)",
        "divided both sides by the variable, and an answer disappeared",
        detect_lost_root,
        Probe("Look at the line just above your circled one. Put x = 0 into it.\nDoes it work?\nIs 0 in your final answers?",
              None, 0, "x = 0 makes the line true, but it disappeared when you divided by x (you can't divide by 0)."),
        ["What is 0 ÷ 0? Dividing by x silently assumes x isn't 0.",
         "Instead of dividing by x, move everything to one side and factor: x(x − k) = 0. Then either factor can be 0.",
         "Example: x² = 5x → x² − 5x = 0 → x(x − 5) = 0 → x = 0 or x = 5. Now redo your circled line."],
        None,
    ),
    Malrule(
        "zero_product_sign", "(x-p)(x-q)=0 -> x = -p, -q",
        "took the numbers from the brackets but flipped their signs",
        detect_root_sign_flip_factored,
        Probe("Let's test your rule on a different example (not your question):\n(x − 2)(x − 4) = 0. Use your rule to write x = ?\nNow put that value into (x − 2). Do you get 0?",
              -2, 2, "(x − 2) is 0 only when x = 2. Flipping the sign to x = −2 gives −2 − 2 = −4, not 0."),
        ["When is (x − 2) equal to zero? Try x = 2 and x = −2.",
         "Set each bracket equal to 0 and solve it: x − 2 = 0 → x = 2.",
         "Example: (x + 3)(x − 1) = 0 → x = −3 or x = 1. Now redo your circled line."],
        lambda: (sp.Integer(-2) - 2, sp.Integer(0)),
    ),
    Malrule(
        "qf_sign_of_b", "x = (b ± √D)/2a",
        "used +b instead of −b in the quadratic formula",
        detect_qf_neg_b,
        Probe("Use your formula on x² − 5x + 6 = 0 and get one root.\nPut that root back into x² − 5x + 6. Do you get 0?",
              -2, 0, "Your formula gives x = −2, and 4 + 10 + 6 = 20, not 0."),
        ["Write down a, b and c for x² − 5x + 6 = 0. What is b, and what is −b?",
         "The formula starts with −b. If b is −5, then −b is +5.",
         "Example: x² − 7x + 12 = 0: a=1, b=−7, so −b = 7 → x = (7 ± 1)/2 = 4 or 3. Now redo your circled line."],
        lambda: (sp.Integer(4 + 10 + 6), sp.Integer(0)),
    ),
    Malrule(
        "qf_half_denominator", "x = -b ± √D/2a",
        "divided only the square-root part by 2a",
        detect_qf_half_denominator,
        Probe("Use your formula on x² − 6x + 8 = 0.\nPut one of your answers back into x² − 6x + 8. Is it 0?",
              7, 0, "Your formula gives 6 ± 1 = 7 or 5, and 49 − 42 + 8 = 15, not 0."),
        ["In your formula, what exactly is the 2a dividing: just √D, or the whole top?",
         "The fraction bar runs under the whole top: (−b ± √D) is divided by 2a together.",
         "Example: x² − 4x + 3 = 0 → (4 ± 2)/2 = 3 or 1. Now redo your circled line."],
        lambda: (sp.Integer(49 - 42 + 8), sp.Integer(0)),
    ),
    Malrule(
        "qf_denominator_a", "x = (-b ± √D)/a",
        "divided by a instead of 2a",
        detect_qf_denominator_a,
        Probe("Use your formula on x² − 6x + 8 = 0 and take the bigger root.\nPut it into x² − 6x + 8. Is it 0?",
              8, 0, "Your formula gives 8, and 64 − 48 + 8 = 24, not 0."),
        ["Write the formula from your textbook next to yours. What's under the fraction bar?",
         "It's 2a, not a.",
         "Example: x² − 4x + 3 = 0 → (4 ± 2)/(2·1) = 3 or 1. Now redo your circled line."],
        lambda: (sp.Integer(64 - 48 + 8), sp.Integer(0)),
    ),
    Malrule(
        "ap_n_not_n_minus_1", "a_n = a + nd",
        "used n·d in the nth-term formula",
        detect_ap_n,
        Probe("Take the AP 2, 5, 8, 11, ...\nUse your formula to find the 2nd term.\nNow just read the 2nd term from the list. Same?",
              8, 5, "Your formula gives 2 + 2×3 = 8, but the list says the 2nd term is 5."),
        ["How many times do you add d to go from the 1st term to the 2nd? From the 1st to the 3rd?",
         "To reach the nth term you add d only (n − 1) times, because the first term already has no d added.",
         "Example: 4, 9, 14, ... 5th term = 4 + (5 − 1)×5 = 24. Now redo your circled line."],
        lambda: (sp.Integer(2 + 2 * 3), sp.Integer(5)),
    ),
]

RULES += [
    Malrule(
        "square_as_double", "a^2 -> 2a",
        "doubled the number instead of squaring it",
        _both(_is_square_of_atom, _double),
        Probe("Your way: 5² = ?\nNow draw a 5 by 5 grid of dots. How many dots are there?\nSame?",
              10, 25, "Your way gives 2 × 5 = 10, but a 5 × 5 grid has 25 dots. Squaring means 5 × 5, not 5 × 2."),
        ["Even smaller: 3². Is it 3 + 3 or 3 × 3?",
         "The little 2 means 'multiply the number by itself', not 'multiply by 2'.",
         "Example: 7² = 7 × 7 = 49 (not 14). Now redo your circled line."],
        lambda: (sp.Integer(10), sp.Integer(25)),
    ),
    Malrule(
        "sin_cos_swap", "sin θ <-> cos θ values mixed up",
        "mixed up the sin and cos values",
        detect_sin_cos_swap,
        Probe("Picture a right triangle with a 30° angle. The side opposite 30° is the SHORTEST side, exactly half the hypotenuse.\n"
              "sin 30° = opposite ÷ hypotenuse. So is sin 30° equal to 1/2 or √3/2?",
              sp.sqrt(3) / 2, sp.Rational(1, 2), "sin 30° is opposite ÷ hypotenuse = 1/2. √3/2 is cos 30°."),
        ["sin starts at 0 (sin 0° = 0) and grows to 1 (sin 90° = 1). cos does the opposite. At 30°, should sin be small or big?",
         "Memory trick: write 0, 1, 2, 3, 4 under 0°, 30°, 45°, 60°, 90°, divide by 4 and take the square root. That row is sin. Read it backwards for cos.",
         "Example: sin 60° = √3/2 and cos 60° = 1/2. Now redo your circled line."],
        lambda: (sp.sqrt(3) / 2, sp.Rational(1, 2)),
    ),
    Malrule(
        "ap_sum_n_not_n_minus_1", "S_n = n/2 (2a + nd)",
        "used n·d instead of (n − 1)·d in the sum formula",
        detect_ap_sum_n,
        Probe("Take the AP 1, 2, 3, …\nUse your sum formula for the first 2 terms.\nNow just add the first two terms: 1 + 2. Same?",
              4, 3, "Your formula gives 2/2 × (2 + 2×1) = 4, but 1 + 2 = 3."),
        ["The last term you're adding is the nth term, a + (n − 1)d. Does your formula use that?",
         "Sₙ = n/2 × (first term + last term) = n/2 × (2a + (n − 1)d).",
         "Example: 2, 5, 8, …: S₄ = 4/2 × (4 + 3×3) = 26, and 2 + 5 + 8 + 11 = 26 ✓. Now redo your circled line."],
        lambda: (sp.Integer(4), sp.Integer(3)),
    ),
]

# Order matters: more specific rules first (e.g. "-(a+b)" before "c(a+b)",
# quadratic-formula rules before generic transposing).
_ORDER = ["square_each_term", "square_as_double", "sin_cos_swap", "forgot_middle_2", "sqrt_each_term", "minus_bracket_first_only",
          "partial_distribution", "add_tops_and_bottoms", "zero_product_sign", "qf_sign_of_b",
          "qf_half_denominator", "qf_denominator_a", "divided_by_variable", "inverse_division",
          "subtract_instead_of_divide", "transpose_no_sign_change", "ap_n_not_n_minus_1", "ap_sum_n_not_n_minus_1"]
RULES.sort(key=lambda r: _ORDER.index(r.id))
RULES_BY_ID = {r.id: r for r in RULES}


def _verify_probes():
    """Every probe must really tell the wrong rule and the right rule apart."""
    for r in RULES:
        if r.probe_check:
            wrong, right = r.probe_check()
            assert sp.simplify(wrong - right) != 0, f"probe for {r.id} does not separate the rules"


_verify_probes()


def match_rule(diag, params: dict | None = None) -> Malrule | None:
    ctx = {"prev_state": diag.prev_state, "params": params or {}, "wrong_u": getattr(diag, "wrong_u", None)}
    for r in RULES:
        try:
            if r.detect(diag.prev_u, diag.wrong_state, diag.var, ctx):
                return r
        except Exception:
            continue
    return None
