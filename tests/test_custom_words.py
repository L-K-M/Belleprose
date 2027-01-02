"""Always-ignored words: settings roundtrip, validation and engine filtering."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from belleprose import config, engine
from belleprose.config import Settings


def local_edits(text, settings, dictionaries=()):
    snapshot = engine.Snapshot(text, 0, len(text), 0)
    return engine.local(snapshot, settings, dictionaries)


class FakeDictionary:
    def __init__(self, words=(), suggestions=None, tag="en_US"):
        self.tag = tag
        self.words = set(words)
        self.suggestions = dict(suggestions or {})

    def check(self, word):
        return word in self.words

    def suggest(self, word):
        return list(self.suggestions.get(word, ()))


class CustomWordsConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = patch.object(config, "PATH", Path(tmp.name) / "settings.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_ignore_word_keeps_the_other_settings(self):
        config.save(Settings(enabled=True, languages=("de_DE",), custom_words=("Zebra",)))
        self.assertEqual(config.ignore_word("apfel").custom_words, ("apfel", "Zebra"))
        config.ignore_word("ZEBRA")  # already there in other capitals
        self.assertEqual(
            config.load(), Settings(enabled=True, languages=("de_DE",), custom_words=("apfel", "Zebra"))
        )

    def test_roundtrip(self):
        prefs = replace(Settings(), custom_words=("Teh", "lkmc"))
        config.save(prefs)
        self.assertEqual(config.load(), prefs)
        self.assertEqual(config.load().custom_words, ("Teh", "lkmc"))
        self.assertEqual(json.loads(config.PATH.read_text())["custom_words"], ["Teh", "lkmc"])

    def test_load_converts_list_and_rejects_wrong_shapes(self):
        config.PATH.parent.mkdir(parents=True, exist_ok=True)
        config.PATH.write_text(json.dumps({"custom_words": ["teh"]}))
        self.assertEqual(config.load().custom_words, ("teh",))
        for malformed in ({"custom_words": "teh"}, {"custom_words": [42]}, {"custom_words": [None]}):
            config.PATH.write_text(json.dumps(malformed))
            with self.assertRaises(ValueError, msg=repr(malformed)):
                config.load()

    def test_validation(self):
        for words in (
            ("teh", "TEH"),  # case-folded duplicate
            ("",),
            (" padded",),
            ("padded ",),
            ("x" * 65,),
            ("a\nb",),
            "teh",  # not a tuple
            ("teh", 42),
        ):
            with self.assertRaises(ValueError, msg=repr(words)):
                replace(Settings(), custom_words=words).validate()
        replace(Settings(), custom_words=("teh", "TeX", "x" * 64)).validate()

    def test_default_is_empty(self):
        self.assertEqual(Settings().custom_words, ())
        self.assertEqual(config.load().custom_words, ())


class CustomWordsEngineTests(unittest.TestCase):
    def test_typo_rule_respects_ignored_words(self):
        self.assertEqual([e.replacement for e in local_edits("teh cat", Settings())], ["the"])
        ignored = replace(Settings(), custom_words=("teh",))
        self.assertEqual(local_edits("teh cat", ignored), [])
        self.assertEqual(local_edits("Teh cat", ignored), [])  # case-insensitive
        self.assertEqual(local_edits("TEH cat", ignored), [])
        other = replace(Settings(), custom_words=("cat",))
        self.assertEqual([e.replacement for e in local_edits("teh cat", other)], ["the"])

    def test_ignored_phrase_suppresses_multiword_edit(self):
        self.assertEqual(
            [e.replacement for e in local_edits("I has finished", Settings())], ["I have"]
        )
        ignored = replace(Settings(), custom_words=("I has",))
        self.assertEqual(local_edits("I has finished", ignored), [])

    def test_spelling_suggestion_respects_ignored_words(self):
        dictionary = FakeDictionary(suggestions={"blorp": ["blurb"]})
        snapshot = engine.Snapshot("blorp", 0, 5, 0)
        plain = replace(Settings(grammar=False))
        self.assertEqual(
            [e.replacement for e in engine.local(snapshot, plain, (dictionary,))], ["blurb"]
        )
        ignored = replace(Settings(grammar=False), custom_words=("blorp",))
        self.assertEqual(engine.local(snapshot, ignored, (dictionary,)), [])
        other = replace(Settings(grammar=False), custom_words=("other",))
        self.assertEqual(
            [e.replacement for e in engine.local(snapshot, other, (dictionary,))], ["blurb"]
        )

    def test_ignored_words_do_not_use_up_the_suggestion_limit(self):
        dictionary = FakeDictionary(suggestions={"zorblax": ["zebra"], "helo": ["hello"]})
        ignored = replace(Settings(grammar=False), custom_words=("Zorblax",))
        edits = local_edits("zorblax " * 12 + "helo", ignored, (dictionary,))
        self.assertEqual([e.replacement for e in edits], ["hello"])

    def test_ignored_phrase_covers_the_words_in_it(self):
        self.assertEqual([e.replacement for e in local_edits("could of been", Settings())], ["have"])
        ignored = replace(Settings(), custom_words=("could of", "C++"))
        self.assertEqual(local_edits("It Could of been", ignored), [])
        self.assertEqual([e.replacement for e in local_edits("would of been", ignored)], ["have"])
        # A phrase is no licence for longer words or for the rest of the sentence.
        self.assertEqual([e.replacement for e in local_edits("teh could of", ignored)], ["the"])

    def test_ignored_words_do_not_hide_neighbouring_edits(self):
        ignored = replace(Settings(), custom_words=("teh",))
        edits = local_edits("teh cat and dog dog", ignored)
        self.assertEqual([(e.replacement, e.kind) for e in edits], [("dog", "grammar")])


if __name__ == "__main__":
    unittest.main()
