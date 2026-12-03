# 🪞 MirrorStep: find the step where your maths broke

*MirrorStep holds your wrong rule up so you can see it contradict itself.*

A Class 10 student uploads a photo of a question and their handwritten attempt. The app:

1. reads each handwritten line and asks the student to confirm it,
2. finds the **first line where the maths changed** (checked by SymPy, not guessed by an LLM),
3. highlights that exact line on their photo, and
4. instead of explaining, gives a **tiny probe question** where the student's own wrong rule gives a visibly wrong answer, so they catch the mistake themselves.

🎥 **Demo video (≤5 min):** _ADD LINK HERE_

---

## Setup

```bash
git clone <this repo> && cd seekho-tutor
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then put your Gemini API key in .env
uvicorn backend.app:app --reload
```

Open http://localhost:8000. Upload a photo, or choose a **sample** (the samples work without an API key).

Run the tests: `python -m pytest tests -q`

---

## Approach

### The problem with existing AI tutors
They read the photo, solve the problem, and explain. Research backs up three failures I designed around:

| Finding | What I did about it |
|---|---|
| VLMs are unreliable on handwritten maths, and do better on printed text (FERMAT, Nath et al., ACL 2025) | The student **confirms the transcription** (one tap per line) before anything is judged. |
| LLMs struggle to locate the first wrong step even with the reference solution; aligning a corrected version of the *student's own* solution helps ("LLMs cannot spot math errors, even when allowed to peek into the solution", 2025) | The LLM only transcribes and proposes a corrected student solution. **SymPy** decides where the error is: each line must keep the same solution set (equations) or value (expressions) as the line above. The first line that changes it is the break. |
| LLM tutors reveal answers too early (MathDial, Macina et al., EMNLP 2023) | The tutor's words come from a fixed decision ladder. The optional translation step has a **leak guard**: if the LLM output contains any number not already in the message, it is thrown away. |

### The idea: diagnose the *rule*, then let it contradict itself
Following BUGGY (Brown & Burton, 1978), a student's mistake is usually a consistent **wrong rule**, like `(a+b)² → a² + b²` or "move a term across `=` without changing its sign". `backend/malrules.py` holds 18 such rules for Class 10 topics.

When the checker finds the broken line, every rule is **applied to the student's previous (correct) line**. If one reproduces the student's wrong line exactly, that is evidence for *why* it broke, not just *where*.

Each rule has a **probe**: a tiny question where the wrong rule and the correct rule give different answers (verified with SymPy at startup). E.g. for `(a+b)² → a²+b²`: *"Do (3+1)² your way. Now do 4². Same?"* The student gets 10 vs 16 and sees the contradiction themselves.

If no rule matches, a **generic probe** is built from the student's own lines: SymPy finds a number for which the line above and the highlighted line disagree (or a root that was lost/gained) and asks the student to check it.

### Two kinds of students
Support only increases when there is evidence the student is still stuck:

| Rung | What the student sees |
|---|---|
| 0 | Probe (their rule vs reality) |
| 1 | An even simpler / real-life version |
| 2 | Why the rule fails (picture or idea) |
| 3 | The same move done on a **different** problem, then "redo your line" |
| 4 | Only the corrected version of **that one line** (SymPy-verified), never the whole solution |

- **Student 1 (gets it quickly):** answers the probe with "10 and 16, they don't match" → rewrites the line → SymPy accepts it → finishes.
- **Student 2 (stays confused):** answers the probe with the wrong rule again ("10 and 10"), which also **confirms the diagnosis**. The tutor moves up the ladder until the student can rewrite the line.

"Teacher view" shows the hidden diagnosis (which rule, which rung).

### "Now you be the teacher": Ravi
Fixing your own line could be luck. So after the student finishes, MirrorStep offers one more step: a pretend classmate,
**Ravi**, shows his working on a *new* question, and he has made **the same wrong rule** the student just fixed.
The student finds Ravi's broken line and corrects it, so they explain the idea to someone else instead of only repairing their own line.

- Each of the 18 wrong rules has a Ravi problem (`backend/ravi.py`). At startup SymPy checks that Ravi's first wrong
  line is where we say, that the wrong-rule matcher recognises it as the **same** rule, and that our fix is correct.
- The student can answer "line 2", "the second one", or just write the corrected line straight away.
- Based on learning-by-teaching and on studying incorrect worked examples, both well-studied ways to make an idea stick.

### Architecture
```
photo ──► Gemini (transcribe lines + boxes + corrected student solution)   backend/llm.py
             │
             ▼  student confirms lines
        SymPy step checker ──► first wrong line + counterexample            backend/checker.py
             │
             ▼
        wrong-rule library ──► which rule? which probe?                     backend/malrules.py
             │
             ▼
        tutoring ladder (state machine) ──► message ──► optional translate  backend/tutor.py
                                                         (number leak guard)
```

### What MirrorStep covers (CBSE Class 10, 2025-26: 14 chapters)
Every chapter has a sample wrong attempt in the app (pick a chapter chip to try it).

| Chapter | Finds the broken line | Names the wrong rule (+ Ravi) |
|---|---|---|
| Real Numbers (HCF × LCM, arithmetic) | ✅ | ✅ dividing vs subtracting |
| Polynomials (zeroes) | ✅ | ✅ sign of zeroes from factors |
| Pair of Linear Equations (two variables) | ✅ each line must stay true at the system's solution | ✅ when a step is single-variable (e.g. transposing) |
| Quadratic Equations | ✅ | ✅ factor signs, −b, 2a, dividing by x |
| Arithmetic Progressions (aₙ, Sₙ) | ✅ | ✅ n vs (n − 1) in both formulas |
| Triangles (ratios from BPT / similarity) | ✅ the algebra | generic probe |
| Coordinate Geometry (distance, section formula) | ✅ | ✅ √ split over + |
| Introduction to Trigonometry (values, identities) | ✅ degrees understood (sin 30°) | ✅ sin/cos swapped; (a+b)² on trig |
| Applications of Trigonometry | ✅ once the equation is set up | generic probe |
| Circles (tangent length) | ✅ | ✅ √ split over − |
| Areas Related to Circles, Surface Areas & Volumes | ✅ | ✅ squaring as doubling |
| Statistics (mean calculation) | ✅ the calculation | generic probe |
| Probability | ✅ the calculation | generic probe |

**Not covered (honest):** written geometry proofs (statements + reasons), reading statistics tables or graphs, and checking
whether a word problem was *set up* correctly. For word problems, the photo reader writes the correct starting equation,
and MirrorStep checks the student's working against it.

### Safety properties (each has a test)
- A correct answer is never called wrong; a wrong or malformed line is never ticked.
- The tutor never states the answer to the student's problem (generic probes test the *student's* value, not the correct one; asking "just tell me the answer" gets a hint).
- Fixes are accepted only when SymPy can positively confirm them; when it can't read a line it asks for a clearer line instead of guessing.

### Production hardening already in place
- Every check runs with a 10 s timeout (SymPy can be slow on odd input), so a request never hangs.
- Per-IP rate limits on photo reading and chat; input caps (30 lines, 300 chars per line, 500 chars per reply).
- Photos are resized in the browser to 1600 px before upload (smaller, faster, same reading quality).
- Clear error messages for: no maths found in the photo, unsupported files (e.g. HEIC), network/time-outs, expired sessions.
- Mobile-first layout, keyboard focus styles, screen-reader labels and live chat region, reduced-motion respected.
- **Next steps for real production:** sessions in Redis/Postgres instead of memory, a queue + cache for photo reading, auth, and analytics on which wrong rules students hit most.

### Limitations (honest)
- The SymPy checker covers algebra, equations, quadratics, AP and arithmetic. Geometry proofs and long word problems fall back to text lines that are not checked.
- The wrong-rule library is hand-written (18 rules). Unknown mistakes get the generic counterexample probe.
- Reading the student's free-text reply uses a deterministic normaliser + keywords (English, Kannada, Hindi, Hinglish), not an LLM. `tests/test_edge_cases.py` covers ~100 real phrasings ("x=3?", "i think x is 3", "idk", "just tell me the answer", emoji, multi-line replies, prompt-injection text). Unusual phrasing can still be misread; when unsure, the tutor asks the student to rewrite the line rather than ticking or rejecting it.

### Evaluation
| Set | Lines | First wrong line found | Rule identified |
|---|---|---|---|
| Unit tests (`tests/test_core.py`) | 16 wrong + 3 correct solutions | 16/16, no false alarms on the 3 | 15/15 known rules, 1 unknown slip → generic probe |
| Chapter samples (`tests/test_samples.py`) | 18 wrong attempts across all 14 Class 10 chapters | right line every time, right rule where one exists, no false alarm on the corrected versions, answer never in the opening message | — |
| Ravi role reversal (`tests/test_ravi.py`) | 18 Ravi problems + flows | every problem verified at startup; find/fix/decline flows tested | each Ravi mistake = same rule as the student's |
| Student-reply edge cases (`tests/test_edge_cases.py`) | ~100 phrasings | correct fixes accepted in any format; wrong / malformed maths never accepted; answer never leaked | — |
| My handwritten photos | _N_ | _?/N_ | _?/N_ |

## Credits
- [SymPy](https://www.sympy.org) (BSD) for symbolic checking, [FastAPI](https://fastapi.tiangolo.com), [google-genai](https://github.com/googleapis/python-genai) for Gemini.
- Ideas from: Brown & Burton (1978) *Diagnostic models for procedural bugs in basic mathematical skills*; Nath et al. (2025) *FERMAT: Can VLMs evaluate handwritten math?*; Macina et al. (2023) *MathDial*; Wang et al. (2024) *Bridging the Novice-Expert Gap (Bridge)*; Zheng et al. (2025) *ProcessBench*; *LLMs cannot spot math errors, even when allowed to peek into the solution* (2025).
- Built with help from an AI coding assistant (allowed by the assignment).
