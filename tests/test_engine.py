import unittest
from dataclasses import replace

from belleprose import engine
from belleprose.config import Settings
from belleprose.types import Edit

TEXT = "🕊 café. I has finished. All done!"
SNAP = engine.Snapshot(TEXT, 42, 42 + len(TEXT), 62)
CHANGE = Edit(50, 55, "I have", "Agreement.", "grammar")


class FakeField:
    def __init__(self):
        self.value = "." * 42 + TEXT
        self.caret = 62
        self.focus = True
        self.deletions = []

    def allowed(self):
        return self.focus

    def snapshot(self):
        return replace(SNAP, text=self.value[42:], caret=self.caret)

    def count(self):
        return len(self.value)

    def read(self, a, b):
        return self.value[a:b]

    def insert(self, pos, text):
        self.value = self.value[:pos] + text + self.value[pos:]

    def delete(self, a, b):
        self.deletions.append((a, b))
        self.value = self.value[:a] + self.value[b:]

    def move(self, pos):
        self.caret = pos


class EngineTests(unittest.TestCase):
    def test_sentence_unicode_and_offsets(self):
        self.assertEqual(SNAP.scope(), (50, "I has finished."))
        self.assertEqual(replace(SNAP, selection=(52, 55)).scope(), (52, "has"))
        self.assertEqual(engine.local(SNAP, Settings(), ())[0].start, 50)

    def test_caret_at_sentence_start_uses_following_sentence(self):
        text = "One. Two."
        self.assertEqual(engine.Snapshot(text, 0, len(text), 5).scope(), (5, "Two."))
        self.assertEqual(engine.Snapshot(text, 0, len(text), 4).scope(), (0, "One."))
        trailing = "One. "
        self.assertEqual(
            engine.Snapshot(trailing, 0, len(trailing), len(trailing)).scope(), (0, "One.")
        )

    def test_scope_after_indented_line_break(self):
        for separator in ("\n  ", "\r\n\t", "\n \n    ", "  \n  ", "\n\u00a0"):
            with self.subTest(separator=separator):
                first, second = "Café 🕊.", "Check this line."
                text = first + separator + second
                start = len(first + separator)
                snap = engine.Snapshot(text, 0, len(text), start)
                self.assertEqual(snap.scope(), (start, second))
                self.assertEqual(replace(snap, caret=start - 1).scope(), (0, first))
                self.assertEqual(replace(snap, caret=len(text)).scope(), (start, second))

    def test_scope_keeps_absolute_offset_after_a_partial_first_line(self):
        text = "partial line\n   Next line. Last."
        start = 300 + text.index("Next")
        snap = engine.Snapshot(text, 300, 300 + len(text), start)
        self.assertEqual(snap.scope(), (start, "Next line."))

    def test_reject_partial_and_long_selections(self):
        for snap in [
            replace(SNAP, caret=43),
            replace(SNAP, selection=(0, 55)),
            replace(SNAP, selection=(50, 2857)),
            replace(SNAP, selection=(48, 48)),
        ]:
            with self.assertRaises(ValueError):
                snap.scope()

    def test_selection_past_the_window_is_not_a_length_error(self):
        # A selection that merely sticks out of the ±1250-char read window is
        # short enough; it must not claim the 1,200-character limit was exceeded.
        text = "x" * 3000
        past = engine.Snapshot(text, 1000, 4000, 2500, selection=(500, 3500))
        with self.assertRaisesRegex(ValueError, "shorter passage"):
            past.scope()
        long = engine.Snapshot(text, 0, 3000, 1500, selection=(0, 1500))
        with self.assertRaisesRegex(ValueError, "1,200 characters"):
            long.scope()

    def test_text_replaced_without_touching_context(self):
        field = FakeField()
        original = field.value
        engine.apply(field, SNAP, CHANGE)
        self.assertEqual(field.value, original.replace("I has", "I have"))
        self.assertEqual(field.deletions, [(50, 55)])
        self.assertEqual(field.caret, 63)

    def test_stale_or_changed_caret(self):
        field = FakeField()
        for snap in [
            replace(SNAP, caret=60),
            replace(SNAP, text="stale"),
            replace(SNAP, selection=(50, 55)),
            replace(SNAP, total=999),
        ]:
            with self.assertRaisesRegex(ValueError, "changed"):
                engine.apply(field, snap, CHANGE)
        self.assertEqual(field.deletions, [])
        self.assertEqual(field.snapshot(), SNAP)

    def test_failed_insert_never_deletes(self):
        for failure in ("refused", "truncated", "blur"):
            field = FakeField()

            def insert(pos, value):
                if failure == "blur":
                    field.focus = False
                elif failure == "truncated":
                    FakeField.insert(field, pos, value[:2])

            field.insert = insert
            with self.assertRaises(ValueError):
                engine.apply(field, SNAP, CHANGE)
            self.assertEqual(field.deletions, [])
            self.assertIn("I has", field.value)

    def test_rejected_deletion_never_retries_a_destructive_edit(self):
        field = FakeField()
        field.delete = lambda a, b: field.deletions.append((a, b))
        with self.assertRaisesRegex(ValueError, "verify"):
            engine.apply(field, SNAP, CHANGE)
        self.assertEqual(field.deletions, [(50, 55)])
        self.assertIn("I hasI have finished", field.value)

    def test_firefox_delayed_cache_never_deletes_suffix(self):
        class DelayedField(FakeField):
            pending = None

            def count(self):
                if self.pending:
                    self.lag -= 1
                    if not self.lag:
                        self.value, self.pending = self.pending, None
                return super().count()

            def insert(self, *args):
                old = self.value
                super().insert(*args)
                self.value, self.pending, self.lag = old, self.value, 4

            def delete(self, *args):
                old = self.value
                super().delete(*args)
                self.value, self.pending, self.lag = old, self.value, 5

        field = DelayedField()
        engine.apply(field, SNAP, CHANGE)
        self.assertEqual(field.value, "." * 42 + TEXT.replace("I has", "I have"))
        self.assertEqual(field.deletions, [(50, 55)])

    def test_typing_slips_and_accents_are_recognised(self):
        self.assertTrue(engine.swapped("teh", "the"))
        self.assertTrue(engine.swapped("recieve", "receive"))
        self.assertFalse(engine.swapped("helo", "hole"))  # not neighbouring letters
        self.assertFalse(engine.swapped("teh", "tech"))
        self.assertEqual([engine.distance("teh", "the"), engine.distance("repor", "roper")], [1, 2])
        self.assertEqual(engine.plain("naïve"), "naive")
        self.assertEqual(engine.plain("nai\u0308ve"), "naive")

    def test_remaining_edits_move_past_the_applied_one(self):
        text = "I has teh pen."
        edits = [
            Edit(0, 5, "I have", "Agreement.", "model"),
            Edit(6, 9, "the", "Spelling.", "grammar"),
            Edit(10, 13, "pin", "Wrong word.", "model"),
            Edit(4, 12, "has teh pe", "Overlap.", "model"),
        ]
        def original(edit):
            return text[edit.start : edit.end]

        # Applying "I has" adds one character, so the later edits move one to the right. The overlap is gone.
        kept = engine.remaining(edits, 0, original)
        moved = [(e.start, e.end, e.replacement) for e, _ in kept]
        self.assertEqual(moved, [(7, 10, "the"), (11, 14, "pin")])
        self.assertEqual([word for _, word in kept], ["teh", "pen"])
        # Applying the last edit leaves the earlier ones where they are.
        self.assertEqual([e.start for e, _ in engine.remaining(edits, 2, original)], [0, 6])
        self.assertEqual(engine.remaining(edits, 3, original), [])
        # Another spelling than the one on screen moves the later edits by its own length.
        shorter = replace(edits[0], replacement="I've")
        self.assertEqual([e.start for e, _ in engine.remaining(edits, 0, original, shorter)], [5, 9])

    def test_ignored_positions_move_past_the_applied_edit(self):
        applied = Edit(0, 5, "I have", "Agreement.", "model")
        ignored = [(0, "I"), (5, "teh"), (10, "pen")]
        self.assertEqual(engine.shifted(ignored, applied), [(6, "teh"), (11, "pen")])
        shorter = Edit(10, 14, "pin", "Wrong word.", "model")
        self.assertEqual(engine.shifted([(0, "I"), (16, "x")], shorter), [(0, "I"), (15, "x")])

    def test_merge_dictionary(self):
        class Lexicon:
            def check(self, word):
                return word not in ["teh", "helo"]

            def suggest(self, _):
                return ["hello"]

        s = "🦉 teh helo helo@example.org helo1"
        edits = engine.local(engine.Snapshot(s, 0, len(s), 6), Settings(), (Lexicon(),))
        self.assertEqual([(e.start, e.replacement) for e in edits], [(2, "the"), (6, "hello")])


if __name__ == "__main__":
    unittest.main()
