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

# Words that may legitimately appear twice in a row: grammar ("had had") and the
# interjections and echo words of informal writing ("knock knock", "blah blah").
_DOUBLED_OK = {
    "had", "that", "very", "really", "no", "yes", "ha", "bye", "mm", "so",
    "ho", "hee", "hmm", "knock", "night", "there", "now", "well", "blah", "yada", "choo",
    "beep", "ring", "go", "come", "hear", "far", "long", "hip", "hey", "la", "doo", "na",
    "ta", "tom", "pom", "pop", "chop", "kiss", "hug", "love", "joy", "happy", "merry",
    "bam", "bang", "boom", "zap", "tweet", "quack", "woof", "moo", "meow", "clap", "stomp",
    "drip", "drop", "splash", "tick", "tock", "zoom", "zip", "crunch", "tap", "giggle",
    "rumble", "shuffle", "rattle", "trickle", "murmur", "whisper", "chug", "right", "ok", "okay",
    "like", "up", "please", "sorry", "wait", "look", "yeah", "oh", "ah",
}

# Nouns that take a Roman numeral or a letter as a label: "Chapter I is", "the pronoun I is".
_LABELS = {
    "letter", "letters", "word", "pronoun", "numeral", "roman", "variable", "symbol", "character",
    "chapter", "section", "part", "volume", "book", "act", "scene", "line", "row", "column",
    "item", "article", "clause", "paragraph", "page", "verse", "phase", "stage", "step", "figure",
    "table", "appendix", "title", "grade", "note", "clef", "element", "unit", "point", "mark",
    "sign", "digit", "class", "type", "model", "series", "version", "generation", "edition",
    "level", "tier", "rank",
}

# Sentence openers that may stand before the pronoun: "Yesterday I has a question" is still an error.
_OPENERS = {
    "yesterday", "today", "tomorrow", "yes", "no", "so", "but", "and", "now", "then", "still", "also",
    "however", "after", "before", "perhaps", "maybe", "certainly", "actually", "really", "finally",
    "first", "second", "meanwhile", "sometimes", "afterwards", "afterward", "luckily", "unfortunately",
    "fortunately", "honestly", "frankly", "hopefully", "besides", "otherwise",
}

# A word before "and I" that closes a clause: "You are right and I is wrong" has a plain subject.
_CLAUSE_END = {
    "is", "are", "was", "were", "am", "be", "been", "being", "has", "have", "had", "do", "does",
    "did", "can", "could", "will", "would", "shall", "should", "may", "might", "must", "not", "so",
    "too", "also", "here", "there", "now", "then", "yet", "again", "enough", "alone", "away",
    "off", "still", "fine", "ok", "okay", "sure", "right", "wrong", "sorry", "glad", "happy",
    "busy", "tired", "late", "ready", "done", "home", "back", "out", "tall", "short", "hungry",
    "thirsty", "cold", "warm", "hot", "sick", "ill", "confused", "lost", "stuck", "afraid",
    "scared", "excited", "bored", "interested", "surprised", "pleased", "proud", "lucky", "free",
    "single", "married", "guilty", "ahead", "behind", "first", "last", "next", "never",
    "always", "often", "sometimes", "usually", "just", "going", "coming", "leaving", "staying",
    "standing", "sitting", "waiting", "trying", "looking", "feeling",
}

# a/an is decided by sound; these lists cover the common letter/sound clashes.
_NEEDS_AN = {"herb"}
_SILENT_H = ("hour", "honest", "honor", "honour", "heir")
_NEEDS_A = {
    "ewe",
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


def _doubled_ok(word: str) -> bool:
    # "kiss kiss", "goes goes" and "coming coming" count too.
    for suffix in ("", "s", "es", "ed", "ing"):
        if word.endswith(suffix) and word[: len(word) - len(suffix)] in _DOUBLED_OK:
            return True
    return False


def _repeat(m: re.Match) -> str | None:
    word = m[1]
    if word.isdigit() or _doubled_ok(word.lower()):
        return None
    second = m[0][len(word) + len(m[2]) :]
    # Two capitalised words in a row are a name: "a trip to Bora Bora".
    if word != "I" and word[:1].isupper() and second[:1].isupper():
        return None
    return word


def _pronoun_i(m: re.Match) -> str | tuple[str, str] | None:
    """Agreement after I: "I has", "Tom and I is", with a new clause or a label left alone."""
    verb = m[3].lower()
    before = m.string[: m.start()].rstrip()
    previous = re.search(r"([\w'-]+)$", before)
    word = previous[1] if previous else ""
    if word and word.lower() not in {"and", "or", "nor"}:
        if word.lower() in _LABELS:
            return None  # "the pronoun I is", "section i is"
        if word[:1].isupper() and word.lower() not in _OPENERS:
            return None  # "Chapter I is", "Henry I has"
    compound = False
    if word.lower() in {"and", "or", "nor"}:
        earlier = re.search(r"([\w'-]+)[ \t\n]+$", before[: -len(word)])
        last = earlier[1].lower() if earlier else ""
        compound = not (last in _CLAUSE_END or last.endswith("ing"))
    plural = "Use '%s' with a compound subject."
    expected, reason = {
        "has": ("have", "Use 'have' with 'I'."),
        "have": ("have", ""),
        "is": ("are" if compound else "am", plural % "are" if compound else "Use 'am' with 'I'."),
        "am": ("are" if compound else "am", plural % "are"),
        "are": ("are" if compound else "am", plural % "are" if compound else "Use 'am' with 'I'."),
        "was": ("were" if compound else "was", plural % "were"),
        "were": ("were", ""),
    }[verb]
    if verb == expected:
        return None
    return m[1] + m[2] + _case_like(m[3], expected), reason


# "u" and "eu" words that start with the sound "you" take "a". The exceptions start with "uh".
_NOT_YOU = {"utter", "utterance", "utterly", "uttermost", "utmost", "usher", "ushers", "usherette"}


def _you_sound(word: str) -> bool:
    if word.startswith("eu"):
        return True
    if not word.startswith("u") or word in _NOT_YOU:
        return False
    if word.startswith("uni"):
        # a unicycle, an uncle-like "uninformed" or "unidentified"
        return (
            len(word) > 3
            and word[3] not in "nm"
            and not word.startswith(("unidea", "unident", "unidiom", "unill"))
        )
    return word.startswith(("use", "ut", "us", "uk", "ubi"))


def _article(m: re.Match) -> str | None:
    word = m[3]
    low = word.lower()
    if (
        any(c.isdigit() for c in word)
        or (word.isupper() and len(word) > 1)
        or re.fullmatch(r"[A-Za-z](?:-.*)?", word)
    ):
        return None  # acronyms, letter grades and code-like tokens
    if low.startswith("one-") or _you_sound(low) or low in _NEEDS_A:
        expected = "a"
    elif low in _NEEDS_AN or low.startswith(_SILENT_H):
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


def _contraction(m: re.Match) -> str | None:
    # "IM" is also instant messaging. The pronoun follows a start, punctuation or other capitals.
    if m[0] == "IM" and re.search(r"[a-z]\s*$", m.string[: m.start()]):
        return None  # "ping me on IM"
    possessive = r"\b(?:his|her|its|their|my|our|your)\s+$"
    if m[0].lower() == "wont" and re.search(possessive, m.string[: m.start()], re.I):
        return None  # "as is his wont": a habit, not "will not"
    return _case_like(m[0], _CONTRACTIONS[m[0].lower()])


# "saw" is a noun after "have" in a workshop: "the board has saw marks".
_SAW_NOUNS = {
    "mark", "marks", "cut", "cuts", "teeth", "tooth", "blade", "blades", "dust", "mill", "mills", "set",
    "horse", "pit", "frame", "box", "bench", "file", "files", "log", "logs", "handler", "head", "shop",
}


def _participle(m: re.Match) -> str | None:
    if m[3].lower() == "saw" and re.match(r"\s+(?:%s)\b" % "|".join(_SAW_NOUNS), m.string[m.end() :], re.I):
        return None
    return _case_like(m[3], _PARTICIPLE[m[3].lower()])


def _typo(fix: str):
    def replace(m: re.Match) -> str | None:
        # A capitalised misspelling beside another capitalised word is usually a name: "Teh Tarik".
        if m[0][:1].isupper() and (
            re.search(r"\b[A-Z][\w'-]*[ \t]+$", m.string[: m.start()])
            or re.match(r"[ \t]+[A-Z]", m.string[m.end() :])
        ):
            return None
        return _case_like(m[0], fix)

    return replace


def _r(pattern: str, repl, reason: str, group: int = 0):
    return (re.compile(pattern, re.I), repl, reason, group)


_RULES = (
    # Subject-verb agreement.
    _r(r"\b(I)(\s+)(is|are|am|was|were|has|have)\b", _pronoun_i, ""),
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
    _r(r"(?<![\w-])(\w+)(\s+)\1\b(?![\w-])", _repeat, "Remove the repeated word."),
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
        _participle,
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
    # A period that starts a word (".bashrc", ".flatpak") is not punctuation.
    _r(r"(?<!\d)[ \t]+\.(?!\w)", ".", "Remove the space before punctuation."),
    # Unambiguous contractions.
    _r(
        _CONTRACTION_RE.pattern,
        _contraction,
        "Add the apostrophe to the contraction.",
    ),
) + tuple(
    _r(r"\b" + typo + r"\b", _typo(fix), "Fix the misspelling '" + typo + "'.")
    for typo, fix in _TYPOS.items()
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
            if isinstance(value, tuple):
                value, reason = value  # a rule may pick the reason that fits the match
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
