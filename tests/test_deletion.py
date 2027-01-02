import json
import unittest

from belleprose import engine, model
from belleprose.config import Settings
from belleprose.types import Edit


class Field:
    def __init__(self, text, caret=None):
        self.value = text
        self.caret = len(text) if caret is None else caret
        self.deletions = []
        self.insertions = []

    def snapshot(self):
        return engine.Snapshot(self.value, 0, len(self.value), self.caret)

    def allowed(self):
        return True

    def count(self):
        return len(self.value)

    def read(self, start, end):
        return self.value[start:end]

    def insert(self, position, text):
        self.insertions.append((position, text))
        self.value = self.value[:position] + text + self.value[position:]

    def delete(self, start, end):
        self.deletions.append((start, end))
        self.value = self.value[:start] + self.value[end:]

    def move(self, caret):
        self.caret = caret


class DeletionParseTests(unittest.TestCase):
    def test_empty_replacement_is_a_correction_deletion(self):
        content = json.dumps({
            "corrections": [{
                "original": " ,",
                "replacement": "",
                "explanation": "Remove the extra space and comma.",
            }]
        })
        self.assertEqual(
            model.parse("Hello , world", content, False),
            [Edit(5, 7, "", "Remove the extra space and comma.", "model")],
        )

    def test_whitespace_is_not_a_deletion_and_rewrite_still_requires_text(self):
        content = json.dumps({
            "corrections": [{"original": "old", "replacement": " ", "explanation": "Bad."}]
        })
        with self.assertRaises(ValueError):
            model.parse("old", content, False)
        with self.assertRaises(ValueError):
            model.parse("old", '{"rewrite":""}', True)

    def test_prompt_explicitly_allows_deletion(self):
        settings = Settings(
            provider="llama",
            url="http://127.0.0.1:8080/v1/chat/completions",
            model="example",
        )
        body, _ = model.request(settings, "Hello , world", False, "")
        self.assertIn("empty replacement", body["messages"][0]["content"])


class DeletionEngineTests(unittest.TestCase):
    def test_delete_verifies_the_result_and_moves_the_caret(self):
        field = Field("Hello , world")
        snapshot = field.snapshot()
        engine.apply(field, snapshot, Edit(5, 6, "", "Extra punctuation.", "model"))
        self.assertEqual(field.value, "Hello, world")
        self.assertEqual(field.deletions, [(5, 6)])
        self.assertEqual(field.insertions, [])
        self.assertEqual(field.caret, len(field.value))

    def test_caret_inside_a_deleted_span_moves_to_its_start(self):
        field = Field("Hello , world", caret=6)
        engine.apply(field, field.snapshot(), Edit(5, 7, "", "", "model"))
        self.assertEqual(field.caret, 5)

    def test_apply_all_handles_deletions_and_replacements_together(self):
        field = Field("I has ,")
        snapshot = field.snapshot()
        edits = [
            Edit(0, 5, "I have", "Agreement.", "grammar"),
            Edit(5, 6, "", "Extra punctuation.", "model"),
        ]
        engine.apply_all(field, snapshot, edits)
        self.assertEqual(field.value, "I have,")
        self.assertEqual(field.deletions, [(5, 6), (0, 5)])
        self.assertEqual(field.insertions, [(5, "I have")])

    def test_multiple_deletions_go_from_last_to_first(self):
        field = Field("A , B !")
        engine.apply_all(
            field,
            field.snapshot(),
            [Edit(1, 2, "", "", "model"), Edit(5, 6, "", "", "model")],
        )
        self.assertEqual(field.value, "A, B!")
        self.assertEqual(field.deletions, [(5, 6), (1, 2)])

    def test_refused_deletion_is_not_retried(self):
        field = Field("Hello , world")
        field.delete = lambda start, end: field.deletions.append((start, end))
        with self.assertRaisesRegex(ValueError, "verify"):
            engine.apply(field, field.snapshot(), Edit(5, 7, "", "", "model"))
        self.assertEqual(field.deletions, [(5, 7)])
        self.assertEqual(field.value, "Hello , world")

    def test_truncated_deletion_is_not_retried(self):
        field = Field("Hello , world")

        def truncate(start, end):
            field.deletions.append((start, end))
            field.value = field.value[:start] + field.value[start + 1 :]

        field.delete = truncate
        with self.assertRaises(ValueError):
            engine.apply(field, field.snapshot(), Edit(5, 7, "", "", "model"))
        self.assertEqual(field.deletions, [(5, 7)])
        self.assertEqual(field.value, "Hello, world")

    def test_delayed_accessibility_cache_is_verified(self):
        class DelayedField(Field):
            pending = None

            def count(self):
                if self.pending is not None:
                    self.lag -= 1
                    if not self.lag:
                        self.value, self.pending = self.pending, None
                return super().count()

            def delete(self, start, end):
                self.deletions.append((start, end))
                changed = self.value[:start] + self.value[end:]
                self.pending, self.lag = changed, 2

        field = DelayedField("Hello , world")
        engine.apply(field, field.snapshot(), Edit(5, 6, "", "", "model"))
        self.assertEqual(field.value, "Hello, world")
        self.assertEqual(field.deletions, [(5, 6)])

    def test_empty_replacement_does_not_relax_span_validation(self):
        field = Field("Hello")
        snapshot = field.snapshot()
        for edit in (Edit(-1, 2, "", "", "model"), Edit(0, 0, "", "", "model"), Edit(0, 9, "", "", "model")):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                engine.apply(field, snapshot, edit)
        self.assertEqual(field.deletions, [])
        self.assertEqual(field.value, "Hello")


if __name__ == "__main__":
    unittest.main()
