"""Flashcard deck building (genanki) + AI prompts for cards/summary/quiz."""
import random

import genanki

_MODEL = genanki.Model(
    1727392319001,
    "StudyTools Basic",
    fields=[{"name": "Front"}, {"name": "Back"}],
    templates=[{
        "name": "Card 1",
        "qfmt": "<div class='front'>{{Front}}</div>",
        "afmt": "{{Front}}<hr id='answer'>{{Back}}",
    }],
    css=(
        ".card{font-family:Arial;font-size:20px;text-align:center;color:#222;"
        "background-color:#f7f7f7;padding:24px;}"
        ".front{font-weight:bold;}"
    ),
)


def build_apkg(pairs: list, deck_name: str, out_path: str) -> int:
    """pairs: [(front, back), ...]. Returns number of cards written."""
    deck = genanki.Deck(abs(hash(deck_name)) % (10 ** 9), deck_name)
    for front, back in pairs:
        deck.add_note(genanki.Note(model=_MODEL, fields=[str(front), str(back)]))
    genanki.Package(deck).write_to_file(out_path)
    return len(pairs)


# --------------------------------------------------------------- AI prompts ----
CARDS_SYSTEM = (
    "You are an expert medical-exam content creator (FMGE/NEET-PG level). "
    "You generate precise, high-yield, exam-focused flashcards. "
    "Respond ONLY with valid JSON, no markdown fences."
)

CARDS_PROMPT = """From the study material below, create {n} flashcards.

Rules:
- One clear fact per card. Front is a focused question or prompt; back is a concise answer (1-3 sentences max).
- Cover the most exam-relevant, high-yield points. Prefer clinically important facts, values, drug choices, classifications.
- No duplicates, no filler cards.
- Respond with ONLY this JSON structure:
{{"cards": [{{"front": "...", "back": "..."}}, ...]}}
- Exactly {n} card objects in the array.

Study material:
{material}"""

SUMMARY_SYSTEM = (
    "You are an expert tutor who writes clear, high-yield study summaries "
    "(FMGE/NEET-PG level). Be factual, structured, and concise."
)

SUMMARY_PROMPT = """Summarize the study material below for exam revision.

Structure the output as:
1. **High-Yield Points** — bullet list of the most exam-relevant facts
2. **Key Values & Classifications** — tables/lists of numbers, cut-offs, drug choices, staging
3. **One-Liner Recall** — 5-10 rapid-fire one-liners

Keep it under 800 words. No preamble.

Study material:
{material}"""

QUIZ_SYSTEM = (
    "You are an expert medical-exam question writer (FMGE/NEET-PG style). "
    "Respond ONLY with valid JSON, no markdown fences."
)

QUIZ_PROMPT = """From the study material below, write {n} multiple-choice questions.

Rules:
- Clinical-vignette or conceptual one-best-answer style, FMGE/NEET-PG level.
- Exactly 4 options (A-D). Exactly one correct answer.
- Spread questions across the whole material.
- Respond with ONLY this JSON structure:
{{"questions": [{{"q": "...", "options": ["A-text", "B-text", "C-text", "D-text"], "answer": "A|B|C|D", "explanation": "one line why"}}, ...]}}

Study material:
{material}"""
