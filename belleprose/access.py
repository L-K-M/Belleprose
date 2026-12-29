"""AT-SPI access, confined to the daemon's GLib main context."""

import re

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi as A, GLib

from .engine import Snapshot, STALE

SENSITIVE = re.compile(
    r"pass(word|code|phrase|key)|\bpin\b|\botp\b|one.time|credit.card|cc-(num|csc)"
    r"|\bcv[vc]\b|security.code|verification.code|auth(entication)?.code|\b2fa\b"
    r"|\bssn\b|social.security|secret|private.key",
    re.I,
)
ROLES = {A.Role.TEXT, A.Role.ENTRY, A.Role.PARAGRAPH, A.Role.EDITBAR, A.Role.DOCUMENT_TEXT}


class Field:
    def __init__(self, node, pid, app, settings):
        self.node, self.pid, self.app, self.settings = node, pid, app, settings

    def allowed(self):
        x = self.node
        if self.pid <= 0 or not self.settings.allows(self.app) or x.get_process_id() != self.pid:
            return False
        # Refresh the role and focus bit before reads and writes.
        x.clear_cache_single()
        if x.get_role() not in ROLES or not x.is_text() or not x.is_editable_text():
            return False
        states = x.get_state_set()
        if not all(states.contains(s) for s in (A.StateType.FOCUSED, A.StateType.EDITABLE)):
            return False
        if any(states.contains(s) for s in (A.StateType.DEFUNCT, A.StateType.READ_ONLY)):
            return False
        if not self.settings.allows(x.get_application().get_name() or ""):
            return False
        attrs = x.get_attributes()
        if any(SENSITIVE.search(str(v)) for v in attrs.values()):
            return False
        if attrs.get("hidden") == "true" or attrs.get("text-input-type") == "password":
            return False
        # GTK exposes the entry's label via accessible name. Text content is never used as a label here.
        if x.get_role() in (A.Role.ENTRY, A.Role.TEXT) and SENSITIVE.search(x.get_name() or ""):
            return False
        return True

    def count(self):
        return A.Text.get_character_count(self.node)

    def read(self, start, end):
        return A.Text.get_text(self.node, start, end)

    def snapshot(self):
        if not self.allowed():
            raise ValueError(STALE)
        n = self.count()
        caret = A.Text.get_caret_offset(self.node)
        if not 0 <= caret <= n:
            raise ValueError(STALE)
        selection = None
        count = A.Text.get_n_selections(self.node)
        if count < 0 or count > 1:
            raise ValueError("Select a single passage.")
        if count == 1:
            r = A.Text.get_selection(self.node, 0)
            if not r or not 0 <= min(r.start_offset, r.end_offset) <= max(r.start_offset, r.end_offset) <= n:
                raise ValueError(STALE)
            if r.start_offset != r.end_offset:
                selection = tuple(sorted((r.start_offset, r.end_offset)))
        start, end = max(0, caret - 1250), min(n, caret + 1250)
        text = self.read(start, end) if end > start else ""
        if text is None or len(text) != end - start or "\ufffc" in text:
            raise ValueError("This field doesn’t expose a plain text range.")
        return Snapshot(text, start, n, caret, selection)

    def insert(self, position, text):
        A.EditableText.insert_text(self.node, position, text, len(text.encode("utf-8")))

    def delete(self, start, end):
        A.EditableText.delete_text(self.node, start, end)

    def move(self, caret):
        A.Text.set_caret_offset(self.node, caret)

    def rect(self, edit):
        """Return a single visible line in window coordinates, or use a window badge."""
        try:
            coord = A.CoordType.WINDOW
            a = A.Text.get_character_extents(self.node, edit.start, coord)
            b = A.Text.get_character_extents(self.node, edit.end - 1, coord)
            bounds = A.Component.get_extents(self.node, coord)
            if not (a and b and bounds and 3 <= a.height <= 200 and 0 <= a.x and 0 <= a.y):
                return None
            if a.y < bounds.y or a.y + a.height > bounds.y + bounds.height:
                return None
            if abs(a.y - b.y) > a.height / 2:
                b = a
            x, right = (
                max(bounds.x, min(a.x, b.x)),
                min(bounds.x + bounds.width, max(a.x + a.width, b.x + b.width)),
            )
            if right <= x or right - x > 4000:
                return None
            return [x, a.y, right - x, a.height]
        except (GLib.Error, AttributeError):
            return None
