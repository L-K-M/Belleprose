"""Offline English grammar and typo rules.

Pure standard library (``re`` only): no network, no dictionary spelling.
``check`` returns sorted, non-overlapping :class:`~belleprose.types.Edit`
objects with Python codepoint offsets. Candidates that fall inside URLs,
e-mail addresses, inline code, quoted text or technical identifiers are
dropped so the engine stays conservative.
"""

from __future__ import annotations

import re

from .types import Edit

__all__ = ["check"]


def _case_like(source: str, target: str) -> str:
    """Copy the letter case of *source* onto *target*."""
    if source.isupper():
        return target.upper()
    if source[:1].isupper():
        return target[:1].upper() + target[1:]
    return target


# Regions where grammar edits are unsafe: links, e-mail, code, quotes, ids.
_FENCE_START = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def fenced_spans(text: str) -> list[tuple[int, int]]:
    """Return Markdown fenced-code regions, including an unclosed trailing fence."""
    spans = []
    start = None
    marker = ""
    width = 0
    position = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        match = _FENCE_START.match(body)
        if start is None:
            if match:
                start = position
                marker = match[1][0]
                width = len(match[1])
        elif match and match[1][0] == marker and len(match[1]) >= width:
            if not body[match.end() :].strip(" \t"):
                spans.append((start, position + len(line)))
                start = None
        position += len(line)
    if start is not None:
        spans.append((start, len(text)))
    return spans


_PROTECTED = (
    re.compile(r"\b(?:https?://|www\.)\S+", re.I),
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"`[^`]*`"),
    re.compile(r'"[^"\n]*"|“[^”\n]*”'),
    re.compile(r"\b\w*_\w+\b"),
    re.compile(r"\b\w+::\w+\b"),
    re.compile(r"\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w+)+\b"),
    re.compile(r"\S*/\S+"),
)

# Contractions whose apostrophe position is unambiguous. Homographs such as
# id, ill, lets, its and were are deliberately excluded.
_CONTRACTIONS = {
    "dont": "don't",
    "wont": "won't",
    "cant": "can't",
    "isnt": "isn't",
    "arent": "aren't",
    "wasnt": "wasn't",
    "werent": "weren't",
    "doesnt": "doesn't",
    "didnt": "didn't",
    "couldnt": "couldn't",
    "shouldnt": "shouldn't",
    "wouldnt": "wouldn't",
    "hasnt": "hasn't",
    "havent": "haven't",
    "hadnt": "hadn't",
    "youre": "you're",
    "youve": "you've",
    "youll": "you'll",
    "theyre": "they're",
    "theyve": "they've",
    "weve": "we've",
    "im": "I'm",
    "ive": "I've",
    "thats": "that's",
    "whats": "what's",
    "theres": "there's",
    "heres": "here's",
    "wheres": "where's",
    "whos": "who's",
    "hows": "how's",
}
_CONTRACTION_RE = re.compile(
    r"\b(?:" + "|".join(sorted(_CONTRACTIONS, key=len, reverse=True)) + r")\b", re.I
)

# Words that may legitimately appear twice in a row.
_DOUBLED_OK = {"had", "that", "very", "really", "no", "yes", "ha", "bye", "mm", "so"}

# a/an is decided by sound; these lists cover the common letter/sound clashes.
_NEEDS_AN = {"hour", "honest", "honestly", "honor", "honour", "heir", "heiress", "herb"}
_NEEDS_A = {
    "university",
    "unicorn",
    "union",
    "unique",
    "unit",
    "united",
    "universal",
    "universe",
    "user",
    "usual",
    "usually",
    "utility",
    "utensil",
    "european",
    "eulogy",
    "euphemism",
    "one",
    "once",
    "ukulele",
    "ubiquitous",
}
_PARTICIPLE = {
    "went": "gone",
    "came": "come",
    "saw": "seen",
    "did": "done",
    "took": "taken",
    "wrote": "written",
    "spoke": "spoken",
    "broke": "broken",
    "drank": "drunk",
    "began": "begun",
    "ran": "run",
    "ate": "eaten",
    "gave": "given",
    "knew": "known",
    "threw": "thrown",
    "drove": "driven",
    "chose": "chosen",
    "forgot": "forgotten",
}
_PARTICIPLE_RE = "|".join(sorted(_PARTICIPLE, key=len, reverse=True))
_TYPOS = {
    "teh": "the",
    "recieve": "receive",
    "seperate": "separate",
    "definately": "definitely",
    "occured": "occurred",
    "occurence": "occurrence",
    "neccessary": "necessary",
    "accomodate": "accommodate",
    "acheive": "achieve",
    "beleive": "believe",
    "wierd": "weird",
    "thier": "their",
    "adress": "address",
    "untill": "until",
    "sucessful": "successful",
    "arguement": "argument",
    "enviroment": "environment",
    "goverment": "government",
    "begining": "beginning",
    "tomorow": "tomorrow",
    "becuase": "because",
    "comitted": "committed",
    "beleif": "belief",
    "collegue": "colleague",
    "comming": "coming",
    "existance": "existence",
    "independant": "independent",
    "occassion": "occasion",
    "recieved": "received",
    "refering": "referring",
    "rythm": "rhythm",
    "tendancy": "tendency",
    "truely": "truly",
    "vaccuum": "vacuum",
    "wich": "which",
    # Deliberately absent: "calender" (the roller machine is a valid word),
    # "publically" and "supercede" (dictionary-listed variants). Replacing
    # those unconditionally would corrupt correct text.
}


def _repeat(m: re.Match) -> str | None:
    word = m[1]
    if word.isdigit() or word.lower() in _DOUBLED_OK:
        return None
    return word


def _article(m: re.Match) -> str | None:
    word = m[3]
    low = word.lower()
    if (word.isupper() and len(word) <= 4) or any(c.isdigit() for c in word):
        return None  # acronyms and code-like tokens
    if low.startswith(("uniqu", "univ", "unif", "use", "eur", "util", "one-")):
        expected = "a"
    elif low in _NEEDS_AN:
        expected = "an"
    elif low in _NEEDS_A:
        expected = "a"
    elif low[0] in "aeiou":
        expected = "an"
    else:
        expected = "a"
    article = m[1]
    if article.lower() == expected:
        return None
    if len(article) > 1 and article.isupper():
        cased = expected.upper()
    elif article[:1].isupper():
        cased = expected.capitalize()
    else:
        cased = expected
    return cased + m[2] + word


def _r(pattern: str, repl, reason: str, group: int = 0):
    return (re.compile(pattern, re.I), repl, reason, group)


_RULES = (
    # Subject-verb agreement.
    _r(r"\b(I)(\s+)(has)\b", lambda m: m[1] + m[2] + _case_like(m[3], "have"), "Use 'have' with 'I'."),
    _r(r"\b(I)(\s+)(is|are)\b", lambda m: m[1] + m[2] + _case_like(m[3], "am"), "Use 'am' with 'I'."),
    _r(
        r"\b(you|we|they)(\s+)(is)\b",
        lambda m: m[1] + m[2] + _case_like(m[3], "are"),
        "Use 'are' with a plural subject.",
    ),
    _r(
        r"\b(you|we|they)(\s+)(was)\b",
        lambda m: m[1] + m[2] + _case_like(m[3], "were"),
        "Use 'were' with a plural subject.",
    ),
    _r(
        r"\b(he|she|it)(\s+)(have)\b",
        lambda m: m[1] + m[2] + _case_like(m[3], "has"),
        "Use 'has' with a singular third-person subject.",
    ),
    _r(
        r"\b(he|she|it)(\s+)(are)\b",
        lambda m: m[1] + m[2] + _case_like(m[3], "is"),
        "Use 'is' with a singular third-person subject.",
    ),
    # Repeated words, including across arbitrary whitespace.
    _r(r"\b(\w+)(\s+)\1\b", _repeat, "Remove the repeated word."),
    # Articles.
    _r(
        r"\b(a|an)([ \t]+)([A-Za-z][A-Za-z'-]*)",
        _article,
        "Use the article that matches the following sound.",
    ),
    # Common misused phrases.
    _r(r"\b(could|should|would|must|might)(\s+)(of)\b", "have", "Use 'have' after a modal verb.", 3),
    _r(
        r"\b(have|has|had|having)(\s+)(" + _PARTICIPLE_RE + r")\b",
        lambda m: _case_like(m[3], _PARTICIPLE[m[3].lower()]),
        "Use the past participle after 'have'.",
        3,
    ),
    _r(r"\balot\b", "a lot", "Write 'a lot' as two words."),
    _r(r"\birregardless\b", "regardless", "Use 'regardless'."),
    _r(
        r"\bfor all intensive purposes\b",
        "for all intents and purposes",
        "The standard phrase is 'for all intents and purposes'.",
    ),
    _r(r"\bbetween you and I\b", "between you and me", "Use the object pronoun 'me' after 'between'."),
    # Spacing around punctuation.
    _r(r"(?<!\d)[ \t]+([,;:!?])", lambda m: m[1], "Remove the space before punctuation."),
    _r(r"(?<!\d)[ \t]+\.(?!\d)", ".", "Remove the space before punctuation."),
    # Unambiguous contractions.
    _r(
        _CONTRACTION_RE.pattern,
        lambda m: _case_like(m[0], _CONTRACTIONS[m[0].lower()]),
        "Add the apostrophe to the contraction.",
    ),
) + tuple(
    _r(r"\b" + typo + r"\b", fix, "Fix the misspelling '" + typo + "'.") for typo, fix in _TYPOS.items()
)


def protected_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for pat in _PROTECTED for m in pat.finditer(text)] + fenced_spans(text)


def _overlaps(edit: Edit, spans: list[tuple[int, int]]) -> bool:
    return any(edit.start < end and start < edit.end for start, end in spans)


def check(text: str, known_elsewhere=None) -> list[Edit]:
    """Return sorted, non-overlapping grammar/typo edits for *text*."""
    protected = protected_spans(text)
    found: list[Edit] = []
    for pattern, repl, reason, group in _RULES:
        for m in pattern.finditer(text):
            value = repl(m) if callable(repl) else _case_like(m.group(group), repl)
            start, end = m.span(group)
            if value is None or start == end:
                continue
            # German "im" and "an der", for example, can look like English
            # contraction or article errors. Check the entire match, never
            # just the replacement span of a multi-word grammar rule.
            if known_elsewhere and (m[0].isalpha() or repl is _article):
                if known_elsewhere(m[0].split()):
                    continue
            found.append(Edit(start, end, value, reason, "grammar"))
    found = [e for e in found if not _overlaps(e, protected)]
    found.sort(key=lambda e: (e.start, e.end))
    result: list[Edit] = []
    last = -1
    for edit in found:
        if edit.start >= last:
            result.append(edit)
            last = edit.end
    return result
