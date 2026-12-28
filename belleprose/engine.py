"""Pure snapshot, suggestion and edit logic. Offsets always count Unicode characters."""

import re
import time
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from . import rules
from .model import LIMIT
from .types import Edit

BOUNDARY = re.compile(r"(?<=[.!?。！？])[ \t]+|\n+")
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
                if boundary.end() <= cursor and self.text[boundary.end() : cursor].strip():
                    start = boundary.end()
                elif boundary.start() >= cursor or boundary.end() >= cursor:
                    end = boundary.start()
                    break
            if (start == 0 and self.offset) or (
                end == len(self.text) and self.offset + end < self.total
            ):
                raise ValueError("Select a shorter passage to check.")
        if start < 0 or end > len(self.text) or end - start > LIMIT:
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

    edits = rules.check(text, known_elsewhere if others else None) if settings.grammar else []
    spelling = []
    if dictionaries:
        protected = rules.protected_spans(text)
        for m in WORD.finditer(text):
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
        if (e.start > 0 or snapshot.offset == 0)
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


def apply_all(field, snapshot, edits):
    """Apply edits left to right, verifying the field before every step.

    Overlaps are rejected before anything changes. Before each edit the field's
    current window must equal the original text plus the already applied edits;
    any divergence — even a same-length external change between edits — stops
    the run with :data:`STALE` before that edit touches the field. Each applied
    edit still goes through the full insert-verify-delete-verify path of
    :func:`apply`.
    """
    if field.snapshot() != snapshot:
        raise ValueError(STALE)
    ordered = sorted(edits, key=lambda e: e.start)
    for earlier, later in zip(ordered, ordered[1:]):
        if later.start < earlier.end:
            raise ValueError("The suggestions overlap. Apply them one by one.")
    base = snapshot.offset
    expected = snapshot.text
    delta = 0
    applied = 0
    for edit in ordered:
        start, end = edit.start + delta - base, edit.end + delta - base
        if not (0 <= start < end <= len(expected)):
            raise ValueError(STALE)
        now = field.snapshot()
        if now.offset != base or now.text != expected:
            raise ValueError(STALE)
        apply(field, now, replace(edit, start=edit.start + delta, end=edit.end + delta))
        expected = expected[:start] + edit.replacement + expected[end:]
        delta += len(edit.replacement) - (edit.end - edit.start)
        applied += 1
    return applied
