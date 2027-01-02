"""Regression tests for the spelling-dictionary change: settings and engine."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from belleprose import config, engine
from belleprose.config import Settings


class FakeDictionary:
    """Stand-in for a Hunspell-style dictionary: check plus ranked suggestions."""

    def __init__(self, words=(), suggestions=None, tag="en_US"):
        self.tag = tag
        self.words = set(words)
        self.suggestions = dict(suggestions or {})

    def check(self, word):
        return word in self.words

    def suggest(self, word):
        return list(self.suggestions.get(word, ()))


def spelling(text, settings, dictionaries):
    snapshot = engine.Snapshot(text, 0, len(text), 0)
    return [e for e in engine.local(snapshot, settings, dictionaries) if e.kind == "spelling"]


class LanguagesConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, target in (("PATH", "belleprose/settings.json"), ("LEGACY_PATH", "old.json")):
            patcher = patch.object(config, name, Path(tmp.name) / target)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_default_and_roundtrip(self):
        self.assertEqual(Settings().languages, ("en_US",))
        for codes in (("en_US",), ("de_CH", "en_US"), ()):
            config.save(replace(Settings(), languages=codes))
            self.assertEqual(config.load().languages, codes)
            self.assertEqual(json.loads(config.PATH.read_text())["languages"], list(codes))

    def test_invalid_languages_rejected(self):
        for codes in (("xx_XX",), ("off",), ("en_US", "en_US"), "en_US", ("en_US", "off")):
            with self.assertRaises(ValueError, msg=codes):
                replace(Settings(), languages=codes).validate()

    def test_legacy_language_read_only_then_migrated_on_save(self):
        for legacy, codes in (("de_CH", ("de_CH",)), ("off", ())):
            config.PATH.parent.mkdir(parents=True, exist_ok=True)
            config.PATH.write_text(json.dumps({"language": legacy}))
            self.assertEqual(config.load().languages, codes)
            self.assertIn("language", json.loads(config.PATH.read_text()))
            config.save(config.load())
            data = json.loads(config.PATH.read_text())
            self.assertEqual(data["languages"], list(codes))
            self.assertNotIn("language", data)


class DictionaryEngineTests(unittest.TestCase):
    def test_corrections_use_the_apostrophe_of_the_text(self):
        dictionary = FakeDictionary({"We", "see"}, {"wuoldn’t": ["wouldn't"], "wuoldn't": ["wouldn't"]})
        for text, expected in (("We wuoldn’t see", "wouldn’t"), ("We wuoldn't see", "wouldn't")):
            edits = spelling(text, Settings(grammar=False), (dictionary,))
            self.assertEqual([e.replacement for e in edits], [expected])

    def test_any_dictionary_acceptance_suppresses_spelling(self):
        english = FakeDictionary({"the", "running", "blorp"}, {"Haus": ["Haas"], "das": ["days"]})
        german = FakeDictionary({"das", "Haus"}, {"the": ["Tee"]}, "de_DE")
        text = "das Haus the running blorp"
        self.assertEqual(spelling(text, Settings(grammar=False), (english, german)), [])

    def test_german_words_are_not_english_contractions_or_articles(self):
        german = FakeDictionary({"im", "an", "der"}, tag="de_DE")
        text = "Wir sind im Haus an der Ecke. I has a pen. An cat."
        snapshot = engine.Snapshot(text, 0, len(text), 0)
        edits = engine.local(
            snapshot, Settings(languages=("en_US", "de_DE")), (FakeDictionary(), german)
        )
        self.assertEqual([e.replacement for e in edits], ["I have", "A cat"])

    def test_closest_suggestion_wins_across_dictionaries(self):
        english = FakeDictionary(suggestions={"hous": ["kitchen"]})
        german = FakeDictionary(suggestions={"hous": ["Haus"]})
        edits = spelling("hous", Settings(grammar=False), (english, german))
        self.assertEqual([e.replacement for e in edits], ["Haus"])

    def test_empty_dictionary_tuple_disables_spelling(self):
        self.assertEqual(spelling("zzz qqq", Settings(grammar=False), ()), [])

    def test_suggestions_are_ranked_and_offered_as_alternatives(self):
        dictionary = FakeDictionary(
            {"in", "fact", "the"},
            {
                "repor": ["roper", "repo", "report", "repos", "rep or", "rep-or", "repo r"],
                "teh": ["eh", "tech", "the"],
                "infact": ["infarct", "in fact", "inf act", "in-fact"],
                "hous": ["house"],
            },
        )
        text = "repor teh infact hous"
        edits = spelling(text, Settings(grammar=False), (dictionary,))
        # "report" leads over Hunspell's first choice "roper"; a swapped typing slip leads too;
        # "in fact" survives while "inf act", hyphens and fragments are gone.
        self.assertEqual(
            [(e.replacement, e.options) for e in edits],
            [
                ("report", ("repo", "repos", "roper")),
                ("the", ("tech", "eh")),
                ("infarct", ("in fact",)),
                ("house", ()),
            ],
        )

    def test_accented_word_offers_the_plain_spelling_first(self):
        dictionary = FakeDictionary(suggestions={"naïve": ["nave", "naive"]})
        self.assertEqual(spelling("naïve", Settings(grammar=False), (dictionary,))[0].replacement, "naive")

    def test_other_capitals_and_sharp_s_are_corrections(self):
        dictionary = FakeDictionary(
            suggestions={
                "monday": ["Monday", "mondial"],
                "english": ["relish", "English"],
                "gross": ["Gros", "groß", "Groß"],
                "Strasse": ["Trasse", "Straße"],
                "repor": ["Report", "report"],
            }
        )
        edits = spelling("monday english gross Strasse repor", Settings(grammar=False), (dictionary,))
        self.assertEqual(
            [(e.replacement, e.options) for e in edits],
            [
                ("Monday", ("mondial",)),
                ("English", ("relish",)),
                ("groß", ("Groß", "Gros")),
                ("Straße", ("Trasse",)),
                ("Report", ()),
            ],
        )

    def test_far_fetched_suggestions_only_show_when_nothing_is_closer(self):
        dictionary = FakeDictionary(
            suggestions={
                "kubernetes": ["Copernicus", "Rubbernecks"],
                "langsung": ["Rubbernecks", "language"],
                "ichhabe": ["ich habe"],
                "zzzz": [],
            }
        )
        edits = spelling("kubernetes langsung ichhabe zzzz", Settings(grammar=False), (dictionary,))
        # The word stays marked with the closest suggestion there is.
        self.assertEqual(
            [(e.replacement, e.options) for e in edits],
            [("Rubbernecks", ()), ("language", ()), ("ich habe", ())],
        )
        self.assertEqual([e.sure for e in edits], [False, True, False])
        self.assertEqual([bool(e.reason) for e in edits], [True, False, True])

    def test_protected_spans_are_skipped(self):
        dictionary = FakeDictionary(suggestions={"teh": ["the"]})
        edits = spelling("teh `teh`", Settings(grammar=False), (dictionary,))
        self.assertEqual([(e.start, e.replacement) for e in edits], [(0, "the")])

    def test_grammar_is_independent_of_dictionaries(self):
        dictionary = FakeDictionary({"blorp"}, suggestions={"blorp": ["blurb"]})
        snapshot = engine.Snapshot("I has blorp.", 0, 12, 0)
        edits = engine.local(snapshot, Settings(grammar=True), (dictionary,))
        self.assertEqual([(e.replacement, e.kind) for e in edits], [("I have", "grammar")])
        self.assertEqual(engine.local(snapshot, Settings(grammar=False), ()), [])


if __name__ == "__main__":
    unittest.main()
