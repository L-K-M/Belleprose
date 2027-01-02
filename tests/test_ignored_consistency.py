import unittest
from concurrent.futures import Future
from unittest.mock import Mock

from belleprose import engine
from belleprose.config import Settings
from belleprose.engine import Snapshot
from belleprose.types import Edit

try:
    from belleprose.service import Service
except (ImportError, ValueError):
    Service = None


class UnicodeIgnoredSpanTests(unittest.TestCase):
    def test_case_folding_expansions_keep_original_offsets(self):
        text = "🕊 StraSSe and straße!"
        self.assertEqual(
            engine.ignored_spans(text, ("straße",)),
            [(2, 9), (14, 20)],
        )
        self.assertEqual(engine.ignored_spans(text, ("strasse",)), [(2, 9), (14, 20)])

    def test_case_folding_phrases_can_change_length(self):
        text = "die STRASSE und die Straße"
        self.assertEqual(
            engine.ignored_spans(text, ("die straße",)),
            [(0, 11), (16, 26)],
        )

    def test_matching_still_respects_word_boundaries(self):
        self.assertEqual(engine.ignored_spans("Strassen Strasse", ("straße",)), [(9, 16)])
        self.assertEqual(engine.ignored_spans("", ("straße",)), [])
        self.assertEqual(engine.ignored_spans("Strasse", ()), [])

    def test_local_spelling_uses_the_same_case_folding(self):
        class Dictionary:
            tag = "en_US"

            def check(self, word):
                return False

            def suggest(self, word):
                return ["fixed"]

        text = "Strasse straße"
        snapshot = Snapshot(text, 0, len(text), 0)
        settings = Settings(grammar=False, custom_words=("straße",))
        self.assertEqual(engine.local(snapshot, settings, (Dictionary(),)), [])


@unittest.skipIf(Service is None, "requires AT-SPI introspection")
class ModelIgnoredWordTests(unittest.TestCase):
    def complete(self, text, words, edits, kind="model", offset=0):
        daemon = Service.__new__(Service)
        daemon.snapshot = Snapshot(text, offset, offset + len(text), offset + len(text))
        daemon.settings = Settings(enabled=True, custom_words=words)
        daemon.revision = 1
        daemon.field = Mock()
        daemon.field().snapshot.return_value = daemon.snapshot
        daemon.reset = Mock()
        daemon.publish = Mock()
        daemon.edits = []
        daemon.originals = {}
        daemon.ignored = []
        future = Future()
        future.set_result([Edit(edit.start, edit.end, edit.replacement, "", kind) for edit in edits])
        daemon.futures = {"model": future}
        Service.complete(daemon, 1, "model", future, True)
        return daemon

    def test_model_correction_overlapping_an_ignored_word_is_dropped(self):
        daemon = self.complete(
            "Strasse I has",
            ("straße",),
            [Edit(0, 7, "Strasse", "", "model"), Edit(8, 13, "I have", "", "model")],
        )
        self.assertEqual([(edit.start, edit.end) for edit in daemon.edits], [(8, 13)])
        daemon.publish.assert_called_once_with("", True)

    def test_correction_spanning_ignored_and_other_text_is_dropped(self):
        daemon = self.complete(
            "Strasse I has",
            ("straße",),
            [Edit(0, 13, "Strasse I have", "", "model")],
        )
        self.assertEqual(daemon.edits, [])
        daemon.publish.assert_called_once_with("No changes suggested.", True)

    def test_ignored_spans_move_with_the_snapshot_window(self):
        daemon = self.complete(
            "Strasse I has",
            ("straße",),
            [Edit(40, 47, "Strasse", "", "model"), Edit(48, 53, "I have", "", "model")],
            offset=40,
        )
        self.assertEqual([(edit.start, edit.end) for edit in daemon.edits], [(48, 53)])

    def test_deliberate_rewrite_is_not_suppressed(self):
        daemon = self.complete(
            "Strasse I has",
            ("straße",),
            [Edit(0, 13, "Strasse I have", "", "model")],
            kind="rewrite",
        )
        self.assertEqual([edit.kind for edit in daemon.edits], ["rewrite"])


if __name__ == "__main__":
    unittest.main()
