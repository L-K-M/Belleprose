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
        return replace(SNAP, text=self.value[42:], caret=self.caret, total=len(self.value))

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

    def test_reject_partial_and_long_selections(self):
        for snap in [
            replace(SNAP, caret=43),
            replace(SNAP, selection=(0, 55)),
            replace(SNAP, selection=(50, 2857)),
            replace(SNAP, selection=(48, 48)),
        ]:
            with self.assertRaises(ValueError):
                snap.scope()

    def test_text_replaced_without_touching_context(self):
        field = FakeField()
        original = field.value
        engine.apply(field, SNAP, CHANGE)
        self.assertEqual(field.value, original.replace("I has", "I have"))
        self.assertEqual(field.deletions, [(50, 55)])
        self.assertEqual(field.caret, 63)

    def test_apply_all_rewrites_every_edit(self):
        field = FakeField()
        original = field.value
        edits = [
            Edit(66, 69, "Everything", "Wordier.", "spelling"),
            Edit(50, 55, "I have", "Agreement.", "grammar"),
        ]
        self.assertEqual(engine.apply_all(field, SNAP, edits), 2)
        expected = original.replace("I has", "I have").replace("All done", "Everything done")
        self.assertEqual(field.value, expected)
        self.assertEqual(field.deletions, [(50, 55), (67, 70)])

    def test_apply_all_stale_touches_nothing(self):
        field = FakeField()
        for snap in [replace(SNAP, caret=60), replace(SNAP, text="stale")]:
            with self.assertRaisesRegex(ValueError, "changed"):
                engine.apply_all(field, snap, [CHANGE])
        self.assertEqual(field.deletions, [])
        self.assertEqual(field.snapshot(), SNAP)
        self.assertEqual(engine.apply_all(FakeField(), SNAP, []), 0)

    def test_apply_all_rejects_overlaps_before_changing_anything(self):
        field = FakeField()
        edits = [
            CHANGE,
            Edit(53, 60, "x", "Overlap.", "grammar"),
        ]
        with self.assertRaisesRegex(ValueError, "overlap"):
            engine.apply_all(field, SNAP, edits)
        self.assertEqual(field.deletions, [])
        self.assertEqual(field.snapshot(), SNAP)

    def test_apply_all_stops_on_external_change_between_edits(self):
        class TamperingField(FakeField):
            tampered = False

            def move(self, pos):
                super().move(pos)
                if not self.tampered:
                    # An external, same-length edit lands after the first apply
                    # already verified the field, before the second one starts.
                    self.tampered = True
                    i = self.value.rindex("!")
                    self.value = self.value[:i] + "?" + self.value[i + 1 :]

        field = TamperingField()
        edits = [
            CHANGE,
            Edit(66, 69, "Everything", "Wordier.", "spelling"),
        ]
        with self.assertRaisesRegex(ValueError, "changed"):
            engine.apply_all(field, SNAP, edits)
        # Only the first, fully verified edit landed; the second was rejected.
        self.assertEqual(field.deletions, [(50, 55)])
        self.assertNotIn("Everything", field.value)
        self.assertTrue(field.value.endswith("?"))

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
