"""Pure snapshot, suggestion and edit logic. Offsets always count Unicode characters."""

import re
import time
import unicodedata
from dataclasses import dataclass, replace

from . import rules
from .model import LIMIT
from .types import Edit

# Keep a line break and its indentation in one separator so its end
# is the first character of the next sentence.
BOUNDARY = re.compile(r"(?<=[.!?。！？])\s+|[\r\n]\s*")
WORD = re.compile(r"(?<![\w'-])[^\W\d_]+(?:['’][^\W\d_]+)?(?![\w'-])")
STALE = "The text changed. Check it again."
PARTIAL = "Couldn’t verify the change. Check the field and undo if needed."


@dataclass(frozen=True)
class Snapshot:
    text: str
    offset: int
    total: int
    caret: int
    selection: tuple[int, int] | None = None

    def scope(self):
        """Only the selection or complete sentence touching the caret can leave the app."""
        if self.selection:
            lo, hi = self.selection
            start, end = lo - self.offset, hi - self.offset
        else:
            cursor = self.caret - self.offset
            start, end = 0, len(self.text)
            for boundary in BOUNDARY.finditer(self.text):
                at_next_sentence = boundary.end() == cursor and bool(self.text[cursor:].strip())
                if boundary.end() <= cursor and (
                    self.text[boundary.end() : cursor].strip() or at_next_sentence
                ):
                    start = boundary.end()
                elif boundary.start() >= cursor or boundary.end() >= cursor:
                    end = boundary.start()
                    break
            if (start == 0 and self.offset) or (
                end == len(self.text) and self.offset + end < self.total
            ):
                raise ValueError("Select a shorter passage to check.")
        if start < 0 or end > len(self.text):
            # The selection reaches past the text window read around the caret.
            raise ValueError("Select a shorter passage to check.")
        if end - start > LIMIT:
            raise ValueError("Select up to 1,200 characters.")
        part = self.text[start:end]
        if not part.strip():
            raise ValueError("Select some text or place the cursor in a sentence.")
        return self.offset + start + len(part) - len(part.lstrip()), part.strip()


def shift(edit, offset):
    return replace(edit, start=edit.start + offset, end=edit.end + offset)


def merge(primary, others):
    result = list(primary)
    for e in others:
        if not any(p.start < e.end and e.start < p.end for p in result):
            result.append(e)
    return sorted(result, key=lambda e: e.start)


def distance(a, b):
    """Damerau–Levenshtein distance: insertions, deletions, substitutions and neighbouring swaps."""
    previous2 = previous = None
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                current[j] = min(current[j], previous2[j - 2] + 1)
        previous2, previous = previous, current
    return previous[-1]


def swapped(a, b):
    """True when b is a with two neighbouring letters exchanged: the classic typing slip."""
    if len(a) != len(b):
        return False
    wrong = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    return (
        len(wrong) == 2
        and wrong[1] == wrong[0] + 1
        and a[wrong[0]] == b[wrong[1]]
        and a[wrong[1]] == b[wrong[0]]
    )


# A misspelling that ran two words together starts with a short everyday word: "infact", "alot".
_LEADS = frozenset(
    """a an the in on at of to by as is it be for from with and or but not no so up out off due per can
    do go me my we he she they you i may might shall will would could should has have had was were are
    thank good well how what when where who why yes please let us our your their its all any some
    more most much many such than then too very just also even still yet now here there one two""".split()
)


def plain(word):
    return "".join(c for c in unicodedata.normalize("NFKD", word) if not unicodedata.combining(c))


def ranked(word, choices, known, limit=5):
    """Order dictionary suggestions, keep the five worth offering and tell whether they are close.

    Hunspell's own order is the base. Three kinds of suggestion move to the front: the word in other
    capitals or with ß for ss ("English", "groß"), the word with its accents removed and the word
    with two neighbouring letters swapped. Then the rest by edit distance and by the start and end
    they share with the word. Hyphenated variants, far-fetched words and split-ups such as "repo r"
    or "writ en" are dropped. Two words are kept when the first is an everyday word: "in fact",
    "a lot", "due to". If nothing is left, the closest suggestion stays, so that a misspelled word
    never goes unmarked.
    """
    low = word.casefold()
    seen = set()
    unique = []

    def split_ok(choice):
        parts = choice.lower().split()
        return (
            len(parts) == 2
            and parts[0] in _LEADS
            and known(parts[0])
            and known(parts[1])
            and (len(parts[1]) >= 3 or parts[1] in _LEADS)
        )

    def key(item):
        index, choice = item
        other = choice.casefold()
        first = 0 if other in (low, plain(low)) or swapped(low, other) else 1
        start = 0
        while start < min(len(low), len(other)) and low[start] == other[start]:
            start += 1
        end = 0
        while end < min(len(low), len(other)) - start and low[-1 - end] == other[-1 - end]:
            end += 1
        return (first, distance(low, other), -(start + end), index)

    for index, choice in enumerate(choices):
        # "march" and "March" are the same offer, but not when the capital is the whole correction.
        other = choice if choice.casefold() == low else choice.casefold()
        if choice == word or other in seen:
            continue
        seen.add(other)
        unique.append((index, choice))
    far = 2 if len(low) <= 6 else 3
    scored = sorted((key(item), item[1]) for item in unique)
    close = [
        choice
        for (_, edits, _, _), choice in scored
        if edits <= far and "-" not in choice and (" " not in choice or split_ok(choice))
    ]
    return (close[:limit], True) if close else ([choice for _, choice in scored[:1]], False)


def suggestions(word, dictionaries):
    """Up to five replacements for a misspelled word, best first, and whether they are close to it."""
    if any(dictionary.check(word) for dictionary in dictionaries):
        return [], True
    choices = [choice for dictionary in dictionaries for choice in dictionary.suggest(word)]

    def known(part):
        return any(dictionary.check(part) for dictionary in dictionaries)

    return ranked(word, choices, known)


def remaining(edits, index, original, applied=None):
    """The edits left after edits[index] is applied, each with the text it marks.

    Edits before the applied one keep their offsets. Edits after it move by the length change.
    Anything that overlapped the applied span is gone: its text no longer exists. ``applied``
    is the edit as it was applied, which may carry another spelling than the one on screen.
    """
    applied = applied or edits[index]
    delta = len(applied.replacement) - (applied.end - applied.start)
    kept = []
    for position, edit in enumerate(edits):
        if position == index:
            continue
        if edit.end <= applied.start:
            kept.append((edit, original(edit)))
        elif edit.start >= applied.end:
            kept.append((shift(edit, delta), original(edit)))
    return kept


def shifted(positions, applied):
    """Move ignored-word positions past an applied edit; positions inside its span are dropped."""
    delta = len(applied.replacement) - (applied.end - applied.start)
    return [
        (pos + delta if pos >= applied.end else pos, word)
        for pos, word in positions
        if pos < applied.start or pos >= applied.end
    ]


def ignored_spans(text, words):
    """Where the always-ignored words and phrases stand in the text, whatever their case."""
    if not words:
        return []
    longest_first = "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))
    return [m.span() for m in re.finditer(rf"(?<!\w)(?:{longest_first})(?!\w)", text, re.I)]


def local(snapshot, settings, dictionaries):
    text = snapshot.text
    spans = ignored_spans(text, settings.custom_words)
    others = [d for d in dictionaries if not getattr(d, "tag", "en_US").startswith("en_")]

    def known_elsewhere(words):
        return any(all(dictionary.check(word) for word in words) for dictionary in others)

    def touches_mark(start, end):
        # Regex word boundaries split decomposed letters. Skip both fragments
        # without normalizing the snapshot or moving its character offsets.
        return (
            (start > 0 and unicodedata.category(text[start - 1]).startswith("M"))
            or (end < len(text) and unicodedata.category(text[end]).startswith("M"))
        )

    def ignored(start, end):
        return any(a <= start and end <= b for a, b in spans)

    edits = rules.check(text, known_elsewhere if others else None) if settings.grammar else []
    edits = [e for e in edits if not ignored(e.start, e.end)]
    spelling = []
    if dictionaries:
        protected = rules.protected_spans(text)
        for m in WORD.finditer(text):
            if touches_mark(*m.span()) or ignored(*m.span()):
                continue
            word = m[0]
            if (
                len(word) < 2
                or len(word) > 42
                or word.isupper()
                or not (word.islower() or word.istitle())
            ):
                continue
            if any(a < m.end() and m.start() < b for a, b in protected):
                continue
            options, close = suggestions(word, dictionaries)
            if options:
                reason = "" if close else "The dictionary has no close match."
                edit = Edit(*m.span(), options[0], reason, "spelling", tuple(options[1:]), close)
                spelling.append(edit)
            if len(spelling) == 12:
                break
    return [
        shift(e, snapshot.offset)
        for e in merge(edits, spelling)
        if not touches_mark(e.start, e.end)
        and (e.start > 0 or snapshot.offset == 0)
        and (e.end < len(text) or snapshot.offset + len(text) == snapshot.total)
    ]


def _holds(field, snapshot, text):
    """The window that the snapshot covers contains exactly this text, wherever the caret is now."""
    return (
        field.allowed()
        and field.count() == snapshot.total + len(text) - len(snapshot.text)
        and field.read(snapshot.offset, snapshot.offset + len(text)) == text
    )


def _swap(field, snapshot, text, edit):
    """Replace one span and return the new text of the window. The caller has checked ``text``.

    Insert first. Never delete the original after a rejected or truncated insertion.
    """
    a, b = edit.start, edit.end
    start, end = a - snapshot.offset, b - snapshot.offset
    if not (0 <= start < end <= len(text)) or not edit.replacement:
        raise ValueError(STALE)
    before, after = text[:start], text[end:]
    inserted = text[:end] + edit.replacement + after

    def matches(expected):
        return _holds(field, snapshot, expected)

    def wait_for(expected, previous):
        # Firefox returns from EditableText before its AT-SPI text cache catches
        # up. Only wait while we still see the previous contents. A timeout or
        # unexpected value must never trigger a speculative second deletion.
        for delay in (0, 0.006, 0.015, 0.035, 0.075, 0.12):
            if delay:
                time.sleep(delay)
            if matches(expected):
                return
            if not matches(previous) and not matches(expected):
                break
        raise ValueError(PARTIAL)

    field.insert(b, edit.replacement)
    result = before + edit.replacement + after
    if not matches(result):
        wait_for(inserted, text)
        if not matches(inserted):
            raise ValueError(PARTIAL)
        field.delete(a, b)
        wait_for(result, inserted)
    if not matches(result):
        raise ValueError(PARTIAL)
    return result


def _delete(field, snapshot, text, edit):
    """Delete one verified span and accept only the exact expected result.

    There is no insertion step to prove that the host received a replaceable
    operation, so this path deletes once and never retries. An ambiguous host
    response leaves the field for the user to inspect.
    """
    a, b = edit.start, edit.end
    start, end = a - snapshot.offset, b - snapshot.offset
    if not (0 <= start < end <= len(text)):
        raise ValueError(STALE)
    if not _holds(field, snapshot, text):
        raise ValueError(STALE)
    expected = text[:start] + text[end:]
    field.delete(a, b)
    for delay in (0, 0.006, 0.015, 0.035, 0.075, 0.12):
        if delay:
            time.sleep(delay)
        if _holds(field, snapshot, expected):
            return expected
        if not _holds(field, snapshot, text):
            break
    raise ValueError(PARTIAL)


def apply(field, snapshot, edit):
    """Apply one edit to the field the snapshot was taken from."""
    apply_all(field, snapshot, [edit])


def apply_all(field, snapshot, edits):
    """Apply edits that do not overlap, each with the same checks as a single one.

    They go from the last to the first, so the offsets of the remaining ones stay valid. The caret
    moves once, at the end. Until then every step is checked against the range of the snapshot and
    not against a new one: that would follow the caret and cover other text in a long field.
    """
    if field.snapshot() != snapshot:
        raise ValueError(STALE)
    ordered = sorted(edits, key=lambda e: e.start)
    if any(later.start < earlier.end for earlier, later in zip(ordered, ordered[1:])):
        raise ValueError("The suggestions overlap. Apply them one by one.")
    limit = snapshot.offset + len(snapshot.text)
    if any(
        not snapshot.offset <= e.start < e.end <= limit or not isinstance(e.replacement, str)
        for e in ordered
    ):
        raise ValueError(STALE)
    if not ordered:
        return
    text = snapshot.text
    for done, edit in enumerate(reversed(ordered)):
        try:
            if done and not _holds(field, snapshot, text):
                raise ValueError(STALE)
            text = _swap(field, snapshot, text, edit) if edit.replacement else _delete(
                field, snapshot, text, edit
            )
        except ValueError as exc:
            if not done:
                raise
            raise ValueError(f"Changed {done} of {len(ordered)} places. {exc}") from None

    def moved(position):
        earlier = (e for e in ordered if e.end <= position)
        return position + sum(len(e.replacement) - (e.end - e.start) for e in earlier)

    caret = snapshot.caret
    around = [e for e in ordered if e.start < caret < e.end]
    if snapshot.selection:
        around = ordered[-1:]
    # Inside a replaced span the old position means nothing, so the caret goes to its end.
    field.move(moved(around[0].start) + len(around[0].replacement) if around else moved(caret))
