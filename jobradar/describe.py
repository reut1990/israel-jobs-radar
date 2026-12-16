"""Turn a job description into what the board shows: one sentence and a few skills.

No AI and no cost: the summary is a sentence picked from the description itself
(the first one that says what the person in the job will do, skipping sentences
about the company), and the skills come from the fixed skill list in skills.py.
"""
from __future__ import annotations

import html as htmllib
import re

from .skills import find_skills

MAX_SUMMARY = 220

_BLOCK_TAGS = re.compile(r"<\s*(br|/p|/div|/li|/h\d|/ul|/ol|/tr|li|p|h\d)\b[^>]*>", re.I)
_TAGS = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style)\b.*?</\1>", re.S | re.I)


def html_to_text(html: str) -> str:
    """Plain text with one line per paragraph, heading or list item."""
    if not html:
        return ""
    text = htmllib.unescape(html)          # some APIs send the HTML itself escaped
    text = _SCRIPT.sub(" ", text)
    text = _BLOCK_TAGS.sub("\n", text)
    text = htmllib.unescape(_TAGS.sub(" ", text))
    lines = [re.sub(r"[ \t ]+", " ", ln).strip(" •·-–*\t") for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


# Headings that start the part about the job itself.
_ROLE_HEADING = re.compile(
    r"^(about the (role|position|job|team|opportunity)|the role|the position|role (overview|description)|"
    r"(job|position) (description|summary|overview)|overview|what you(?:'|’)ll (do|be doing)|your role|"
    r"in this role|the opportunity|responsibilities|key responsibilities|what will you do|"
    r"תיאור (ה)?משרה|תיאור (ה)?תפקיד|על התפקיד|מה תעשו|תחומי אחריות)\b",
    re.I,
)
# Sentences that describe the job (who we look for / what you will do).
_ROLE_SENTENCE = re.compile(
    r"\b(we(?:'|’)re (looking|seeking|hiring)|we are (looking|seeking|hiring)|looking for an?|seeking an?|"
    r"you will|you(?:'|’)ll|as an? |as our|in this role|this role|the role|will be responsible|responsible for|"
    r"join (our|the|us)|is looking for|are looking for|is seeking|"
    r"דרוש|דרושה|דרוש/ה|מחפשים|מחפשת|מחפש|את/ה|תהיה אחראי|התפקיד כולל|במסגרת התפקיד)",
    re.I,
)
# Sentences about the company, perks or legal text: never the summary.
_NOT_SUMMARY = re.compile(
    r"\b(founded|headquarter|is a (leading|global|fast[- ]growing)|we are a (leading|global)|"
    r"backed by|raised|series [a-e]\b|unicorn|customers (include|worldwide)|equal opportunity|"
    r"privacy|cookies|benefits|perks|apply now|click|recruitment agenc|"
    r"המשרה מיועדת לנשים וגברים|פונה לנשים וגברים|המשרה פונה)",
    re.I,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z֐-׿\"“(])")


def _sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        out += [s.strip() for s in _SENTENCE_SPLIT.split(line) if s.strip()]
    return out


def _clean(sentence: str) -> str:
    s = re.sub(r"\s+", " ", sentence).strip(" :;-–")
    if len(s) > MAX_SUMMARY:
        cut = s[:MAX_SUMMARY].rsplit(" ", 1)[0].rstrip(",;:-– ")
        s = cut + "…"
    return s


def _good(sentence: str) -> bool:
    words = len(sentence.split())
    return (6 <= words <= 90 and not _NOT_SUMMARY.search(sentence)
            and not sentence.rstrip().endswith((":", "?")))


def summarize(description: str) -> str:
    """One sentence that says what the job is, taken from the description; "" if none fits."""
    text = description if "\n" in description or "<" not in description else html_to_text(description)
    if not text:
        return ""
    lines = text.splitlines()
    # 1. The first good sentence under a heading such as "About the role".
    for i, line in enumerate(lines):
        if _ROLE_HEADING.match(line) and len(line) < 60:
            for s in _sentences("\n".join(lines[i + 1:i + 6])):
                if _good(s):
                    return _clean(s)
    # 2. The first good sentence that talks about the job.
    sentences = _sentences(text)
    for s in sentences:
        if _ROLE_SENTENCE.search(s) and _good(s):
            return _clean(s)
    return ""


def describe(description_html_or_text: str) -> tuple[str, list[str]]:
    """(summary, skills) for a job description given as HTML or plain text."""
    raw = description_html_or_text or ""
    text = html_to_text(raw) if "<" in raw or "&lt;" in raw else raw
    return summarize(text), find_skills(text)
