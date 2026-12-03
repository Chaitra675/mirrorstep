"""Everything that touches an LLM lives here, and the LLM is never the judge of correctness.

1. read_attempt(): photo -> problem + the student's lines (+ a bounding box per line)
                   + a "corrected student solution" that keeps the student's own approach
                   (this alignment trick helps error localisation; see README).
2. restyle():      optional. Rephrase / translate a tutor message (Kannada, Hindi, ...).
                   A guard rejects the output if it introduces ANY number that wasn't in the
                   original message, so translation can never leak an answer.
"""
from __future__ import annotations

import json
import os
import re

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

EXTRACT_PROMPT = """You are reading a photo of a Class 10 (CBSE/State board, India) maths question and a student's handwritten attempt.

Return ONLY JSON with this shape:
{
  "problem_text": "the question as printed/written",
  "mode": "solve" if the task is to solve ONE equation for one variable; "system" for a pair of linear equations in two variables; otherwise "chain" (simplify, expand, evaluate, find a term, area/volume/distance, mean, probability),
  "start": "the problem's starting equation or expression, correctly set up, in plain ASCII maths (use ^ for powers, * for multiply, sqrt(), no LaTeX). For word problems (e.g. an AP term) write the CORRECT numeric setup, e.g. 3 + (10-1)*4",
  "params": {} or for an AP nth-term question {"topic": "ap_nth_term", "a": <first term>, "d": <common difference>, "n": <term number>},
  "steps": [ {"text": "<one line of the student's work, transcribed EXACTLY as written, mistakes included, plain ASCII maths>",
              "box": [ymin, xmin, ymax, xmax] } ],
  "corrected_steps": [ "<same number of lines as steps: the student's OWN approach with only the mistakes fixed>" ]
}

Rules:
- Transcribe what the student WROTE, not what they should have written. Never fix their errors in "steps".
- One entry per handwritten line. A line that starts with '=' continues the line above; keep the '='.
- box is the line's bounding box on the image, normalised to 0-1000.
- If a line is unreadable, transcribe your best guess; the student will confirm it.
- For "system", put both equations in "start" separated by ";", e.g. "x + y = 10; x - y = 4".
- Write angles in degrees with the ° sign, e.g. sin(30°). Use sqrt() for roots and pi or 22/7 exactly as the student did.
- For an AP sum question, params = {"topic": "ap_sum", "a": <first term>, "d": <common difference>, "n": <number of terms>}.
- A word before '=' (like "Area =", "PT =", "S_10 =") is fine to keep; it is treated as a label.
- If the student has written NO working (only the question), return "steps": [] and "corrected_steps": [].
- If there are several questions, use the one the student has worked on most. Ignore crossed-out lines.
- If there is no maths in the image at all, return "start": "" and "steps": [].
"""


def _client():
    from google import genai
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
    return genai.Client(api_key=key)


def _json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    return json.loads(text)


def read_attempt(image_bytes: bytes, mime: str) -> dict:
    from google.genai import types
    client = _client()
    resp = client.models.generate_content(
        model=MODEL,
        contents=[types.Part.from_bytes(data=image_bytes, mime_type=mime), EXTRACT_PROMPT],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
    )
    data = _json(resp.text)
    data.setdefault("params", {})
    data.setdefault("corrected_steps", [])
    data["mode"] = data.get("mode") if data.get("mode") in ("solve", "chain") else "solve"
    return data


# ---------------- restyle / translate with a leak guard ----------------

import logging
import unicodedata

log = logging.getLogger("uvicorn.error")

LANGS = {"en": "English", "kn": "Kannada", "hi": "Hindi", "ta": "Tamil", "te": "Telugu", "ml": "Malayalam"}
SCRIPTS = {"kn": "Kannada script (ಕನ್ನಡ)", "hi": "Devanagari script (हिन्दी)", "ta": "Tamil script (தமிழ்)",
           "te": "Telugu script (తెలుగు)", "ml": "Malayalam script (മലയാളം)"}
_CACHE: dict[tuple[str, str], str] = {}   # tutor messages are mostly fixed templates -> translate once


def _western_digits(text: str) -> str:
    """Kannada/Devanagari/... digits (e.g. ೧೨) -> 12, so the guard compares like with like."""
    return "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in text)


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"[0-9]+(?:\.[0-9]+)?", text))


def leak_guard_ok(original: str, rewritten: str) -> bool:
    """The rewrite may not contain any number that the original didn't already contain."""
    return _numbers(rewritten) <= _numbers(original)


def restyle(text: str, lang: str = "en") -> str:
    if lang == "en" or not os.getenv("GEMINI_API_KEY"):
        return text
    if (text, lang) in _CACHE:
        return _CACHE[(text, lang)]
    try:
        from google.genai import types
        client = _client()
        prompt = (f"Translate this message from a friendly maths tutor to a Class 10 student into simple, spoken {LANGS.get(lang, lang)}, "
                  f"written in {SCRIPTS.get(lang, 'its native script')}, never in English/Latin letters. "
                  "Keep every number, letter-variable and maths expression EXACTLY as written, using Western digits (0-9). "
                  "Do not add any new maths, hints or numbers. Return only the translation.\n\n" + text)
        resp = client.models.generate_content(model=MODEL, contents=prompt,
                                              config=types.GenerateContentConfig(temperature=0.2))
        out = _western_digits((resp.text or "").strip())
        if not out:
            log.warning("translate: empty response, showing English")
            return text
        if not leak_guard_ok(text, out):
            log.warning("translate: leak guard rejected output (new numbers %s), showing English",
                        _numbers(out) - _numbers(text))
            return text
        _CACHE[(text, lang)] = out
        return out
    except Exception as e:
        log.warning("translate failed (%s: %s), showing English", type(e).__name__, e)
        return text
