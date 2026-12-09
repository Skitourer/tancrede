"""What a conversation message asks for, found by deterministic rules (SPEC §14).

The rules only route the message; they never write anything themselves. Anything
that is not recognised is a question.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from tancrede.domain.dates import parse_due
from tancrede.domain.text import normalize


class IntentKind(StrEnum):
    GREETING = "greeting"
    THANKS = "thanks"
    HELP = "help"
    NOTE = "note"
    TASK = "task"
    PROJECT = "project"
    BRAIN_DUMP = "brain_dump"
    BREAKDOWN = "breakdown"  # break one task into small steps (T-BREAK-01)
    BRIEF = "brief"
    QUESTION = "question"


@dataclass(frozen=True)
class Intent:
    kind: IntentKind
    text: str  # the useful part: note text, task title, dump content or the whole question
    project: str | None = None
    due: date | None = None


SHORT_MESSAGE_WORDS = 6  # a greeting or a thank-you is short; longer = real request
BRIEF_MESSAGE_WORDS = 14

GREETINGS = frozenset(
    "bonjour bonsoir salut coucou hello hi hey yo re bjr slt".split()  # noqa: SIM905
)
SMALL_TALK = (
    "ca va",
    "comment vas tu",
    "comment allez vous",
    "comment ca va",
    "how are you",
    "quoi de neuf",
)
THANKS = ("merci", "thanks", "thank you", "ok merci")
THANKS_ALONE = frozenset({"parfait", "super", "genial", "top", "nickel", "cool", "great"})
# Words that may follow a greeting without making it a request.
GREETING_FILLER_WORDS = (
    "tancrede toi vous tout tous le monde a matin there ca va comment vas tu allez bien et"
    " how are you quoi de neuf"
)
GREETING_FILLERS = frozenset(GREETING_FILLER_WORDS.split())
HELP = (
    "aide",
    "help",
    "que peux tu faire",
    "que sais tu faire",
    "qu'est ce que tu sais faire",
    "qu'est ce que tu peux faire",
    "comment ca marche",
    "comment tu fonctionnes",
    "what can you do",
)
BRIEF = (
    "ma journee",
    "ma semaine",
    "mes priorites",
    "priorites",
    "par quoi commencer",
    "par quoi je commence",
    "que dois je faire",
    "qu'est ce que je fais",
    "qu'est ce que je dois faire",
    "quoi faire",
    "point du jour",
    "mes taches",
    "charge mentale",
    "ma charge",
    "surcharge",
    "deborde",
    "trop de choses",
    "organiser ma",
    "mon planning",
    "my day",
    "priorities",
    "what should i do",
    "brief",
)

NOTE_RE = re.compile(
    r"^\s*(?:notes?\s*:|note\s+que\b|retiens\s+que\b|[àa]\s+retenir\s*:|remember(?:\s+that)?\s*:?)"
    r"\s*(?P<text>.+)$",
    re.IGNORECASE | re.DOTALL,
)
TASK_RE = re.compile(
    r"^\s*(?:ajoute|ajouter|rajoute|cr[ée]e|cr[ée]er|nouvelle|add|create)\s+"
    r"(?:une\s+|la\s+|a\s+|new\s+)?(?:nouvelle\s+)?(?:t[âa]che|task)\s*:?\s*(?P<rest>.+)$",
    re.IGNORECASE | re.DOTALL,
)
PROJECT_RE = re.compile(
    r"^\s*(?:cr[ée]e|cr[ée]er|ouvre|nouveau|create|start)\s+(?:un\s+|le\s+|a\s+|new\s+)?"
    r"(?:nouveau\s+)?(?:projet|project)\s*:?\s*(?P<title>.+)$",
    re.IGNORECASE | re.DOTALL,
)
DUMP_RE = re.compile(
    r"^\s*(?:vide[- ]t[êe]te|vider\s+(?:ma|la)\s+t[êe]te|en\s+vrac|brain\s*dump|"
    r"j'ai\s+(?:plein|beaucoup|trop)\s+de\s+(?:choses|trucs)\s+[àa]\s+faire|"
    r"(?:ma\s+)?liste\s+(?:de\s+choses\s+)?[àa]\s+faire)\s*:?\s*(?P<text>.*)$",
    re.IGNORECASE | re.DOTALL,
)
BREAKDOWN_RE = re.compile(
    r"^\s*(?:d[ée]coupe[rz]?|d[ée]compose[rz]?|break\s+down|split)\s+"
    r"(?:(?:la|ma|cette|the|my|this)\s+)?(?:t[âa]che\s+|task\s+)?(?P<text>.+?)\s*[.!]?\s*$",
    re.IGNORECASE | re.DOTALL,
)
DUE_RE = re.compile(r"\s+(?:pour|avant|d'ici|due|by|for)\s+(?P<due>[^,;]+?)\s*$", re.IGNORECASE)
PROJECT_PART_RE = re.compile(
    r"\s+(?:au|dans\s+le|pour\s+le|sur\s+le|du|to(?:\s+the)?|in(?:\s+the)?)\s+"
    r"(?:projet|project)\s+(?P<project>.+?)\s*$",
    re.IGNORECASE,
)
BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S", re.MULTILINE)
QUOTES = " \t\"'«»“”"


def _flat(text: str) -> str:
    """Normalized words separated by single spaces, apostrophes kept."""
    lowered = normalize(text.replace("’", "'"))
    return " ".join(re.findall(r"[\w']+", lowered))


def _is_short(flat: str, starters: tuple[str, ...]) -> bool:
    if not flat or len(flat.split()) > SHORT_MESSAGE_WORDS:
        return False
    return any(flat == s or flat.startswith(s + " ") for s in starters)


def _is_greeting(flat: str) -> bool:
    words = flat.split()
    if not words or len(words) > SHORT_MESSAGE_WORDS:
        return False
    if words[0] in GREETINGS:
        return all(w in GREETINGS or w in GREETING_FILLERS for w in words[1:])
    return any(flat == s or flat.startswith(s + " ") for s in SMALL_TALK) and all(
        w in GREETING_FILLERS for w in words
    )


def _split_task(rest: str, today: date) -> Intent:
    """`<title> [au projet <project>] [pour <date>]`, in either order."""
    title, project, due = rest.strip().rstrip(".!"), None, None
    for _ in range(2):
        if due is None and (match := DUE_RE.search(title)):
            found = parse_due(match.group("due"), today)
            if found is not None:
                due, title = found, title[: match.start()]
                continue
        if project is None and (match := PROJECT_PART_RE.search(title)):
            project, title = match.group("project").strip(QUOTES + ".!"), title[: match.start()]
    return Intent(IntentKind.TASK, title.strip(QUOTES), project or None, due)


def detect_intent(message: str, today: date) -> Intent:
    text = message.strip()
    flat = _flat(text)
    if match := NOTE_RE.match(text):
        return Intent(IntentKind.NOTE, match.group("text").strip())
    if match := PROJECT_RE.match(text):
        return Intent(IntentKind.PROJECT, match.group("title").strip(QUOTES + ".!"))
    if match := TASK_RE.match(text):
        return _split_task(match.group("rest"), today)
    if match := BREAKDOWN_RE.match(text):
        return Intent(IntentKind.BREAKDOWN, match.group("text").strip(QUOTES))
    if match := DUMP_RE.match(text):
        return Intent(IntentKind.BRAIN_DUMP, match.group("text").strip() or text)
    if len(BULLET_RE.findall(text)) >= 2 and "?" not in text:
        return Intent(IntentKind.BRAIN_DUMP, text)
    if _is_greeting(flat):
        return Intent(IntentKind.GREETING, text)
    if _is_short(flat, THANKS) or flat in THANKS_ALONE:
        return Intent(IntentKind.THANKS, text)
    if _is_short(flat, HELP):
        return Intent(IntentKind.HELP, text)
    if len(flat.split()) <= BRIEF_MESSAGE_WORDS and any(
        re.search(rf"(?:^| ){re.escape(phrase)}(?: |$)", flat) for phrase in BRIEF
    ):
        return Intent(IntentKind.BRIEF, text)
    return Intent(IntentKind.QUESTION, text)
