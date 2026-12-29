import unittest

from belleprose import engine
from belleprose.config import Settings


class FakeDictionary:
    def __init__(self, words=(), suggestions=None, tag="en_US"):
        self.tag = tag
        self.words = set(words)
        self.suggestions = dict(suggestions or {})

    def check(self, word):
        return word in self.words

    def suggest(self, word):
        return list(self.suggestions.get(word, ()))


def spelling(text, dictionaries):
    snap = engine.Snapshot(text, 0, len(text), 0)
    return [e for e in engine.local(snap, Settings(grammar=False), dictionaries)
            if e.kind == "spelling"]


class CombiningMarkBoundaryTests(unittest.TestCase):
    def test_no_edit_boundary_adjacent_to_a_combining_mark(self):
        text = "Zu\u0308rich"  # NFD "Zürich"
        dictionary = FakeDictionary(words={"rich"}, suggestions={"Zu": ["So"]})
        self.assertEqual(spelling(text, (dictionary,)), [])

    def test_precomposed_control_is_one_token(self):
        text = "Z\u00fcrich"  # NFC control
        dictionary = FakeDictionary(suggestions={text: ["Zurich"]})
        edits = spelling(text, (dictionary,))
        self.assertEqual([(e.start, e.end) for e in edits], [(0, len(text))])

    def test_right_fragment_and_unrelated_typo(self):
        text = "Zu\u0308rich helo"
        dictionary = FakeDictionary(suggestions={"rich": ["risk"], "helo": ["hello"]})
        edits = spelling(text, (dictionary,))
        self.assertEqual([(e.start, e.replacement) for e in edits], [(8, "hello")])

    def test_offsets_stay_relative_to_the_original_snapshot(self):
        text = " Zu\u0308rich helo "
        snap = engine.Snapshot(text, 20, 100, 25)
        dictionary = FakeDictionary(suggestions={"Zu": ["So"], "helo": ["hello"]})
        edits = engine.local(snap, Settings(grammar=False), (dictionary,))
        self.assertEqual([(e.start, e.end) for e in edits], [(29, 33)])

    def test_local_grammar_does_not_leave_a_mark_behind(self):
        text = "teh\u0308"
        snap = engine.Snapshot(text, 0, len(text), 0)
        self.assertEqual(engine.local(snap, Settings(), ()), [])
