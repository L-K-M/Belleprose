"""Pure snapshot, suggestion and edit logic. Offsets always count Unicode characters."""

import re
import time
import unicodedata
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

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


def remaining(edits, index, original):
    """The edits left after edits[index] is applied, each with the text it marks.

    Edits before the applied one keep their offsets. Edits after it move by the length change.
    Anything that overlapped the applied span is gone: its text no longer exists.
    """
    applied = edits[index]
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


def suggestion(word, dictionaries):
    if any(dictionary.check(word) for dictionary in dictionaries):
        return None
    # Preserve each dictionary's ranking, comparing only its first choice.
    choices = [items[0] for dictionary in dictionaries if (items := dictionary.suggest(word))]
    if len(choices) < 2:
        return choices[0] if choices else None

    def similarity(choice):
        return SequenceMatcher(None, word.casefold(), choice.casefold()).ratio()

    return max(choices, key=similarity)


def local(snapshot, settings, dictionaries):
    text = snapshot.text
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

    edits = rules.check(text, known_elsewhere if others else None) if settings.grammar else []
    spelling = []
    if dictionaries:
        protected = rules.protected_spans(text)
        for m in WORD.finditer(text):
            if touches_mark(*m.span()):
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
            choice = suggestion(word, dictionaries)
            if choice:
                spelling.append(Edit(*m.span(), choice, "Check the spelling.", "spelling"))
            if len(spelling) == 12:
                break
    return [
        shift(e, snapshot.offset)
        for e in merge(edits, spelling)
        if not touches_mark(e.start, e.end)
        and (e.start > 0 or snapshot.offset == 0)
        and (e.end < len(text) or snapshot.offset + len(text) == snapshot.total)
    ]


def apply(field, snapshot, edit):
    """Insert first. Never delete the original after a rejected or truncated insertion."""
    if field.snapshot() != snapshot:
        raise ValueError(STALE)
    a, b = edit.start, edit.end
    start, end = a - snapshot.offset, b - snapshot.offset
    if not (0 <= start < end <= len(snapshot.text)) or not edit.replacement:
        raise ValueError(STALE)
    before, after = snapshot.text[:start], snapshot.text[end:]
    inserted = snapshot.text[:end] + edit.replacement + after
    n = len(edit.replacement)

    def matches(text):
        return (
            field.allowed()
            and field.count() == snapshot.total + len(text) - len(snapshot.text)
            and field.read(snapshot.offset, snapshot.offset + len(text)) == text
        )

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
        wait_for(inserted, snapshot.text)
        if not matches(inserted):
            raise ValueError(PARTIAL)
        field.delete(a, b)
        wait_for(result, inserted)
    if not matches(result):
        raise ValueError(PARTIAL)
    caret = snapshot.caret
    if snapshot.selection or a < caret < b:
        caret = a + n
    elif caret >= b:
        caret += n - (b - a)
    field.move(caret)
