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

# Words that may legitimately appear twice in a row: grammar ("had had") and sounds ("knock knock").
_DOUBLED_OK = {
    "had", "that", "very", "really", "no", "yes", "ha", "bye", "mm", "so",
    "ho", "hee", "hmm", "knock", "blah", "yada", "choo", "beep", "hip", "hey", "la", "doo", "na", "ta",
    "pom", "bam", "bang", "boom", "zap", "tweet", "quack", "woof", "moo", "meow", "tick", "tock", "chug",
    "ok", "okay", "yeah", "oh", "ah",
}

# These are doubled on purpose only when they stand alone: "There there, it will be all right."
_DOUBLED_ALONE = {
    "there", "now", "well", "right", "look", "come", "go", "hear", "night", "please", "sorry", "wait",
    "ring", "tap", "clap", "drip", "kiss", "hug", "chop", "far", "long", "up", "like",
}

# Two capitalised words in a row are a name ("Bora Bora"), except for words that no name consists of.
_NOT_A_NAME = {
    "a", "an", "the", "this", "these", "those", "and", "or", "but", "if", "of", "in", "on", "at", "to",
    "for", "from", "with", "by", "as", "is", "are", "was", "were", "be", "has", "have", "do", "does",
    "did", "can", "will", "not", "i", "you", "he", "she", "it", "we", "they", "my", "your", "his",
    "her", "its", "our", "their", "when", "what", "where", "which", "who", "how", "why", "there",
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

# Words that open a sentence or clause: "Yesterday I has a question" is still an error.
_OPENERS = {
    "yesterday", "today", "tomorrow", "yes", "no", "so", "but", "and", "or", "now", "then", "still", "also",
    "however", "after", "before", "perhaps", "maybe", "certainly", "actually", "really", "finally",
    "first", "second", "meanwhile", "sometimes", "afterwards", "afterward", "luckily", "unfortunately",
    "fortunately", "honestly", "frankly", "hopefully", "besides", "otherwise", "when", "whenever",
    "while", "where", "if", "unless", "until", "since", "because", "although", "though", "as", "once",
    "what", "why", "how", "that", "think", "thinks", "sadly", "obviously", "clearly", "again", "here",
    "there", "later", "lately", "recently", "usually", "often", "always", "never", "only", "even",
}

# "Tom and I is", "my sister and I is": a subject that is clearly complete before "and". In
# "It rained and I is soaked" a new clause begins instead, so the verb belongs to "I" alone.
_COMPOUND = re.compile(
    r"(?:^|[.!?;:,\n(]|\b(?:%s)\b)[ \t]*"
    r"(?:(?:my|your|his|her|our|their|the)[ \t]+[\w'-]+|he|she|you|they|we|(?-i:[A-Z][\w'-]*))"
    r"[ \t]+$" % "|".join(sorted(_OPENERS)),
    re.I,
)

# a/an is decided by sound; these lists cover the common letter/sound clashes.
_NEEDS_AN = {"herb"}
_SILENT_H = ("hour", "honest", "honor", "honour", "heir")
_NEEDS_A = {"ewe", "ewes", "ewer", "one", "once"}
# Both articles are in use, or the word has two pronunciations.
_EITHER = {"unionized", "unionised", "ushanka"}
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


def _breaks(space: str) -> int:
    return len(re.findall(r"\r\n?|[\n\u2028\u2029]", space))


def _repeat(m: re.Match) -> str | None:
    word, low = m[1], m[1].lower()
    if word.isdigit() or low in _DOUBLED_OK:
        return None
    second = m.string[m.end(2) : m.end(2) + len(word)]
    if low in _DOUBLED_ALONE:
        before, after = m.string[: m.start()].rstrip(" \t"), m.string[m.end(2) + len(word) :]
        if (not before or before[-1] in ".!?;:,\n\"'“‘(—–-") and re.match(r"[.!?,;:…\n\"'”’)]|$", after):
            return None
    if word[:1].isupper() and second[:1].isupper() and low not in _NOT_A_NAME:
        return None
    # One of the two gaps goes away with the word. Keep the one that separates lines or paragraphs.
    after = m[3] or ""
    return word + (m[2] if after and _breaks(m[2]) > _breaks(after) else after)


def _pronoun_i(m: re.Match) -> str | tuple[str, str] | None:
    """Agreement after I. A label ("Chapter I is") and a correct new clause are left alone."""
    verb = m[3].lower()
    before = m.string[: m.start()]
    previous = re.search(r"([\w'-]+)[ \t]+$", before)
    word = previous[1].lower() if previous else ""
    joined = word in {"and", "or", "nor"}
    if word and not joined:
        if word in _LABELS:
            return None  # "the pronoun I is", "section i is"
        if previous[1][:1].isupper() and word not in _OPENERS:
            return None  # "Chapter I is", "Henry I has"
    if verb == "has":
        expected, reason = "have", "Use 'have' with 'I'."
    elif joined and verb == "are":
        return None  # "My sister and I are late"
    elif word == "and" and _COMPOUND.search(before[: previous.start()]):
        expected, reason = "are", "Use 'are' with a compound subject."
    else:
        expected, reason = "am", "Use 'am' with 'I'."
    return m[1] + m[2] + _case_like(m[3], expected), reason


# Verbs that open a clause without "that": "I think he have", "she said they was".
_REPORTS = {"know", "knew", "say", "says", "said", "thought", "believe", "hope", "guess", "wish", "sure", "glad"}
# "You" and "it" can also be the object of these words: "the task before you is hard".
_OBJECT_TOO = {"after", "before", "as", "since"}
# In a question the bare verb is correct: "did he have it?". So it is after the words below that:
# "we insist that he have a seat".
_AUXILIARY = re.compile(
    r"(?:do|does|did|can|could|will|would|shall|should|may|might|must|had|wo|ca|sha)(?:n['’]?t)?$|cannot$|let$", re.I
)
_MANDATIVE = re.compile(
    r"\b(?:recommend|suggest|insist|demand|requir|request|ask|propos|urg|order|prefer|advis|stipulat"
    r"|essential|important|vital|crucial|necessary|imperative)[^.!?\n]*$",
    re.I,
)


def _starts_clause(before: str, pronoun: str, verb: str) -> bool:
    """Whether the pronoun that follows *before* is the whole subject of its clause.

    In "the gift he gave you was nice" and "did he have it?" the verb belongs to other words.
    "You" and "it" can be objects, so they count only where a clause clearly opens.
    """
    before = before.rstrip(" \t")
    if not before or not (before[-1].isalnum() or before[-1] in "'’"):
        return True  # the start of the text, a new line or punctuation
    previous = re.search(r"[\w'’-]+$", before)
    if previous is None:
        return False
    word = previous[0].lower()
    earlier = before[: previous.start()].rstrip(" \t")
    opens = not earlier or not (earlier[-1].isalnum() or earlier[-1] in "'’")
    singular = pronoun in {"he", "she", "it"}
    if word == "but" or (singular and word in {"and", "or", "nor"}):
        return opens  # not "everyone but you is here" or "you and he are friends"
    if word in {"and", "or", "nor"}:
        return True  # "Tom and they was": plural, whatever comes before
    if word in _OBJECT_TOO and pronoun in {"you", "it"}:
        return opens
    if verb in {"have", "don't"} and (
        _AUXILIARY.match(word) or word in {"if", "whether", "lest"} or _MANDATIVE.search(before)
    ):
        return verb == "don't" and word == "if"  # "if it have" can be a subjunctive, "if it don't" not
    if pronoun not in {"you", "it"}:
        return True  # he, she, we and they are never objects
    return word in _OPENERS or word in _REPORTS


def _agree(expected: str):
    def replace(m: re.Match) -> str | None:
        if not _starts_clause(m.string[: m.start()], m[1].lower(), m[3].lower()):
            return None
        return m[1] + m[2] + _case_like(m[3], expected)

    return replace


def _do_not(m: re.Match) -> str | None:
    if not _starts_clause(m.string[: m.start()], m[1].lower(), "don't"):
        return None
    mark = "’" if "’" in m[3] else "'"
    return m[1] + m[2] + _case_like(m[3], "doesn" + mark + "t")


# Words that start with the sound "you" take "a": a unicycle, a user, a utopia, a uranium mine.
# "un-" before an i ("unironic", "unissued") and "us", "usher", "utter", "utmost" start with "uh".
_YOU_SOUND = re.compile(
    r"eu(?!ler)|u(?:"
    r"ni(?:$|[acfgjkopquvx-]|d(?!ea|en|io)|l(?!l)|mod|mol|nu|s(?!s)|t(?!em))"
    r"|t(?!t|m)|s[aeu]|k|bi|r[aeiou]|v)"
)


def _article(m: re.Match) -> str | None:
    word = m[3]
    low = word.lower()
    if (
        any(c.isdigit() for c in word)
        or (word.isupper() and len(word) > 1)
        or re.fullmatch(r"[A-Za-z](?:-.*)?", word)
    ):
        return None  # acronyms, letter grades and code-like tokens
    if low in _EITHER:
        return None
    if low.startswith("one-") or low in _NEEDS_A or _YOU_SOUND.match(low):
        expected = "a"
    elif low in _NEEDS_AN or low.startswith(_SILENT_H):
        expected = "an"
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


def _r(pattern: str, repl, reason: str, group: int = 0, kind: str = "grammar"):
    return (re.compile(pattern, re.I), repl, reason, group, kind)


_RULES = (
    # Subject-verb agreement.
    _r(r"\b(I)(\s+)(is|are|has)\b", _pronoun_i, ""),
    _r(
        r"\b(you|we|they)(\s+)(is)\b",
        _agree("are"),
        "Use 'are' with a plural subject.",
    ),
    _r(
        r"\b(you|we|they)(\s+)(was)\b",
        _agree("were"),
        "Use 'were' with a plural subject.",
    ),
    _r(
        r"\b(he|she|it)(\s+)(have)\b",
        _agree("has"),
        "Use 'has' with a singular third-person subject.",
    ),
    _r(
        r"\b(he|she|it)(\s+)(are)\b",
        _agree("is"),
        "Use 'is' with a singular third-person subject.",
    ),
    _r(
        r"\b(he|she|it)(\s+)(don['’]?t)\b",
        _do_not,
        "Use 'doesn't' with a singular third-person subject.",
    ),
    # Repeated words, including across arbitrary whitespace.
    _r(r"(?<![\w-])(\w+)(\s+)\1\b(?![\w-])(\s+)?", _repeat, "Remove the repeated word."),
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
    _r(r"\b" + typo + r"\b", _typo(fix), "Fix the misspelling '" + typo + "'.", kind="spelling")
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
    for pattern, repl, reason, group, kind in _RULES:
        for m in pattern.finditer(text):
            value = repl(m) if callable(repl) else _case_like(m.group(group), repl)
            if isinstance(value, tuple):
                value, reason = value  # a rule may pick the reason that fits the match
            start, end = m.span(group)
            if value is None or start == end:
                continue
            while value[-1:].isspace() and end > start and value[-1] == text[end - 1]:
                value, end = value[:-1], end - 1  # don't replace whitespace that stays the same
            # German "im" and "an der", for example, can look like English
            # contraction or article errors. Check the entire match, never
            # just the replacement span of a multi-word grammar rule.
            if known_elsewhere and (m[0].isalpha() or repl is _article):
                if known_elsewhere(m[0].split()):
                    continue
            found.append(Edit(start, end, value, reason, kind))
    found = [e for e in found if not _overlaps(e, protected)]
    found.sort(key=lambda e: (e.start, e.end))
    result: list[Edit] = []
    last = -1
    for edit in found:
        if edit.start >= last:
            result.append(edit)
            last = edit.end
    return result
