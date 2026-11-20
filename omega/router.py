"""
Query Router for Omega Core.

Classifies every incoming query into exactly one of SEARCH / ACTION / AI /
MEMORY — deterministically and cheaply. LLM is only consulted for
ambiguous action phrasing (handled by the planner's LLM fallback, not here).

The UI uses this to decide which view to show (live, as you type).
"""

import re
from enum import Enum

from jarvis.logger import setup_logger

logger = setup_logger("omega.router")


class Mode(str, Enum):
    SEARCH = "search"
    ACTION = "action"
    AI = "ai"
    MEMORY = "memory"


# Question / memory phrasings -> AI or MEMORY
_QUESTION_STARTERS = (
    "what ", "who ", "why ", "how ", "when ", "where ", "tell me ",
    "explain ", "did i ", "was i ", "summarize", "show my ",
    "what was i", "what am i", "what did i",
)
_MEMORY_HINTS = ("yesterday", "last week", "earlier", "this morning",
                 "last tuesday", "recently", "history")

# Action phrasings -> ACTION
_ACTION_VERBS = (
    "open ", "close ", "launch ", "start ", "activate ", "enable ", "kill ", "quit ", "focus ",
    "switch to", "minimize ", "maximize ", "restore ", "move ", "resize ",
    "snap ", "create ", "rename ", "copy ", "take ", "mute ",
    "unmute ", "set volume", "press ", "type ", "search files", "find file",
    "go to", "lock ", "screenshot", "run ",
)

_URL_RE = re.compile(r"^https?://\S+$", re.I)
_PATH_RE = re.compile(r"^([a-z]:\\\\|~/|/)[^\"*|<>?]*$", re.I)


def _has_memory_hint(t):
    return any(h in t for h in _MEMORY_HINTS)


def route(text):
    """
    Classify text into a Mode. Deterministic; never blocks on the LLM.

    Priority:
      1. URL / path            -> SEARCH (openable)
      2. action verbs          -> ACTION
      3. question starters     -> AI, or MEMORY if it references the past
      4. single short token    -> SEARCH (launcher behavior)
      5. default               -> AI
    """
    t = (text or "").strip().lower()
    if not t:
        return Mode.SEARCH  # empty box shows launcher home

    if _URL_RE.match(t) or _PATH_RE.match(t):
        return Mode.SEARCH

    if any(t.startswith(v) or f" {v}" in t for v in _ACTION_VERBS) or t in ("study mode", "gaming mode", "focus mode"):
        # "what was I working on" contains no action verbs; but
        # "close all apps" does. Action wins over question form.
        return Mode.ACTION

    if t.startswith(_QUESTION_STARTERS):
        if _has_memory_hint(t) or "my " in t:
            return Mode.MEMORY
        return Mode.AI

    # Short single tokens are launcher queries
    if " " not in t and len(t) <= 24:
        return Mode.SEARCH

    return Mode.AI
