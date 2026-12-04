# 🪞 MirrorStep

**Snap a photo of your maths working. MirrorStep circles the one line where your thinking broke, then helps you fix it yourself. It never hands you the answer.**

Built for Class 10 students (CBSE, all 14 chapters) as the Seekho AI Intern assignment.

![MirrorStep: the broken line is circled in red, and the tutor asks a tiny test question](docs/screenshot.jpeg)

🎥 **Demo video (under 5 min):** [Watch on YouTube](https://youtu.be/wFls35ckATk)

---

## Try it in 2 minutes

**Mac / Linux**
```bash
git clone https://github.com/Chaitra675/mirrorstep.git && cd mirrorstep
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then paste your Gemini API key into .env
uvicorn backend.app:app --reload
```

**Windows (PowerShell)**
```powershell
git clone https://github.com/Chaitra675/mirrorstep.git; cd mirrorstep
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # then paste your Gemini API key into .env
uvicorn backend.app:app --reload
```

Open **http://localhost:8000**.
- **No key yet?** Click any chapter chip (e.g. *Linear Equations*) to try a sample wrong attempt. Samples work without a key.
- **With a key** (free at [aistudio.google.com/apikey](https://aistudio.google.com/apikey)): upload a photo of your own working, and switch the tutor to Kannada, Hindi, Tamil, Telugu or Malayalam.

Run the tests: `python -m pytest tests -q` (232 tests).

---

## What it does

1. **Reads your handwriting.** Each line of your photo is shown back to you so you can fix anything it misread.
2. **Finds the first broken line.** Every line must mean the same maths as the line above it. The first one that doesn't gets a red circle; everything above it gets a tick.
3. **Gives you a tiny test, not an explanation.** It works out *which wrong rule* you used (e.g. "(a + b)² = a² + b²") and gives you a small example where that rule obviously fails: *"Do (3 + 1)² your way. Now just do 4². Same?"* You see the contradiction yourself.
4. **Lets you fix your own line.** When you rewrite it correctly, you carry on, and finish with a "Fixed it yourself" stamp.

## The two students

The assignment asks how the tutor handles a student who gets it quickly and one who stays confused. MirrorStep only gives more help when there is **evidence** the student is still stuck:

| | What happens |
|---|---|
| **Student A (quick)** | Answers the tiny test ("17 + 5 = 22, not 12, they don't match") → rewrites the circled line → done. No hints used. |
| **Student B (confused)** | Repeats the same mistake in the test, says "idk", or rewrites the line wrongly → the tutor steps up one level at a time: a simpler example → why the rule fails → the same step done on a different question → only at the very end, the corrected version of that **one** line (never the whole solution). |

The "Hints used" dots show how much help was needed. **Teacher view** shows what the tutor diagnosed (which wrong rule, which help level).

**Then: "now you be the teacher".** After fixing their own line, the student can help a pretend classmate, **Ravi**, who made *the same mistake* on a new question. Finding and fixing someone else's mistake is a good sign the idea really stuck.

**Nothing written yet?** If the photo only has the question, MirrorStep checks each line as the student writes it, with hints that get more concrete each time they say "I don't know", and still never the answer.

---

## How it works

```
photo ──► Gemini reads the lines (+ where each line is on the photo)        backend/llm.py
             │  student confirms the lines
             ▼
        SymPy checks every line against the one above ──► first broken line   backend/checker.py, system.py
             │
             ▼
        18 known wrong rules ──► which one did the student use? which test?   backend/malrules.py
             │
             ▼
        help ladder ──► message ──► optional translation (can't add numbers)  backend/tutor.py, llm.py
```

- **The AI reads; maths software judges.** Gemini only turns handwriting into text. Whether a line is right is decided by **SymPy** (a maths library), so the answer is checked, not guessed.
- **Known wrong rules.** Common Class 10 mistakes (sign flips, √ split over +, n instead of n − 1, sin/cos mixed up …) are stored as small "wrong rules". Each one comes with its tiny test and its Ravi question, and SymPy checks all of them when the app starts.
- **Unknown mistakes still get a test**, built from the student's own lines: *"Your line says x = 2. Put x = 2 into the line above. Is it still true?"*
- **The answer never leaks.** The tests use the student's values, not the correct answer, and a translation that adds any new number is thrown away.

## What it covers (CBSE Class 10, 14 chapters)

Every chapter has a sample wrong attempt in the app.

| Chapter | Finds the broken line | Names the mistake (+ Ravi) |
|---|---|---|
| Real Numbers | ✅ | ✅ subtracting instead of dividing |
| Polynomials | ✅ | ✅ sign of zeroes from factors |
| Pair of Linear Equations | ✅ every line must stay true at the solution | ✅ when a step has one variable |
| Quadratic Equations | ✅ (incl. `D = b² − 4ac` lines) | ✅ factor signs, −b, 2a, dividing by x |
| Arithmetic Progressions | ✅ | ✅ n vs (n − 1) in aₙ and Sₙ |
| Triangles (ratios) | ✅ the algebra | general test |
| Coordinate Geometry | ✅ | ✅ √ split over + |
| Introduction to Trigonometry | ✅ values and identities, in degrees | ✅ sin/cos swapped |
| Applications of Trigonometry | ✅ once the equation is set up | general test |
| Circles | ✅ | ✅ √ split over − |
| Areas Related to Circles, Surface Areas & Volumes | ✅ | ✅ squaring as doubling |
| Statistics, Probability | ✅ the calculation | general test |

**Not covered:** written geometry proofs (statements + reasons), reading statistics tables or graphs, and judging whether a word problem was *set up* correctly. For word problems, Gemini writes the correct starting equation and MirrorStep checks the working against it.

## Testing

**232 automated tests, all passing.**

| Test file | What it proves |
|---|---|
| `test_core.py` | The broken line and the wrong rule are found for each rule; correct solutions get no false alarm |
| `test_samples.py` | Every chapter sample is caught at the right line, its corrected version passes, and the answer never appears in the tutor's first message |
| `test_ravi.py` | Every Ravi question is checked; find / fix / decline flows work |
| `test_edge_cases.py` | ~100 real ways students type: `x=3?`, `i think x is 3`, `x=-2 x=4`, `idk`, `just tell me the answer`, Kannada/Hindi replies, emoji, junk |
| My own handwritten photos | `4x + 3 = 15` with a sign mistake: the red box landed on the right line ✅ · question-only photo: step-by-step checking ✅ |

<details>
<summary><b>Design notes: research, safety, production, limitations</b></summary>

### Why not just ask an AI to check the work?
| What research found | What MirrorStep does |
|---|---|
| Vision-language models misread handwritten maths and do better on printed text ([FERMAT](https://arxiv.org/abs/2501.07244), ACL 2025) | The student confirms every line before anything is judged |
| LLMs struggle to find the *first* wrong step, even with the correct solution ([2025](https://arxiv.org/abs/2509.01395)) | SymPy finds it; the LLM only transcribes |
| AI tutors give the answer away too early (MathDial, EMNLP 2023) | Replies come from a fixed help ladder; translation can't add numbers |
| Mistakes are usually consistent wrong rules (Brown & Burton, *BUGGY*, 1978) | 18 wrong rules, each with a test that makes the rule contradict itself |

### Safety (each has a test)
- A correct answer is never called wrong; a wrong or unreadable line is never ticked.
- The tutor never states the answer to the student's question.
- A fix is accepted only when SymPy can confirm it; if it can't read a line, it asks for a clearer one.

### Production readiness
- 10-second limit on every check, so nothing hangs; per-IP rate limits; caps on input size.
- Photos are shrunk in the browser before upload; clear errors for blurry photos, HEIC files, timeouts.
- Works on phones; keyboard and screen-reader friendly; respects reduced motion.
- **Next steps:** store sessions in Redis/Postgres, queue and cache photo reading, logins, a teacher dashboard of the most common wrong rules, and a "can you simplify 12/4?" nudge before finishing.

### Limitations
- 18 hand-written wrong rules; other mistakes get the general test.
- Student replies are read with rules and keywords (English, Kannada, Hindi, Hinglish), not an LLM. That's predictable, but very unusual phrasing can be misread; when unsure, the tutor asks the student to rewrite the line.
- Photo reading depends on Gemini; that's why the student confirms each line.
- Teacher view is a demo toggle; a real version would sit behind a teacher login.

</details>

## Credits

- [SymPy](https://www.sympy.org) (BSD), [FastAPI](https://fastapi.tiangolo.com), [google-genai](https://github.com/googleapis/python-genai) (Gemini). Fonts: Kalam and Hind by Indian Type Foundry (Google Fonts).
- Ideas from: Brown & Burton (1978) *Diagnostic models for procedural bugs in basic mathematical skills*; Nath et al. (2025) *FERMAT*; Macina et al. (2023) *MathDial*; Wang et al. (2024) *Bridge*; Zheng et al. (2025) *ProcessBench*; *LLMs cannot spot math errors, even when allowed to peek into the solution* (2025).
- Built with help from an AI coding assistant (allowed by the assignment).
