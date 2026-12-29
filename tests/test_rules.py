"""Tests for the offline grammar/typo rule engine."""

import unittest

from belleprose.rules import check
from belleprose.types import Edit


def corrected(text: str) -> str:
    """Apply the returned edits to *text* left to right."""
    out, pos = [], 0
    for edit in check(text):
        out.append(text[pos : edit.start])
        out.append(edit.replacement)
        pos = edit.end
    out.append(text[pos:])
    return "".join(out)


class RuleTests(unittest.TestCase):
    def test_subject_verb_agreement(self):
        self.assertEqual(corrected("I has finished"), "I have finished")
        self.assertEqual(corrected("you is right"), "you are right")
        self.assertEqual(corrected("she have a car"), "she has a car")
        self.assertEqual(corrected("he are late"), "he is late")
        self.assertEqual(corrected("we was early"), "we were early")

    def test_case_is_preserved(self):
        self.assertEqual(corrected("I HAS finished"), "I HAVE finished")
        self.assertEqual(corrected("You Is right"), "You Are right")
        self.assertEqual(corrected("She Have a car"), "She Has a car")

    def test_repeated_words(self):
        self.assertEqual(corrected("the the cat"), "the cat")
        self.assertEqual(corrected("We we went home"), "We went home")
        self.assertEqual(corrected("word  word"), "word")
        self.assertEqual(corrected("word\n\nword"), "word")
        self.assertEqual(corrected("I I am here"), "I am here")

    def test_valid_doubled_words_untouched(self):
        for text in ("that that idea", "he had had enough", "very very good", "no no"):
            self.assertEqual(check(text), [], text)

    def test_contractions(self):
        self.assertEqual(corrected("dont go"), "don't go")
        self.assertEqual(corrected("Dont go"), "Don't go")
        self.assertEqual(corrected("IM sure"), "I'M sure")
        self.assertEqual(corrected("youre welcome"), "you're welcome")
        self.assertEqual(corrected("thats fine"), "that's fine")

    def test_ambiguous_homographs_untouched(self):
        for text in ("the id is set", "she is ill", "he lets it go", "its color"):
            self.assertEqual(check(text), [], text)

    def test_spaces_before_punctuation(self):
        self.assertEqual(corrected("Hello , world"), "Hello, world")
        self.assertEqual(corrected("Wait !"), "Wait!")
        self.assertEqual(corrected("end ."), "end.")
        self.assertEqual(corrected("a  ; b"), "a; b")

    def test_numbers_around_period_untouched(self):
        self.assertEqual(check("the value is 3 . 14 today"), [])

    def test_a_an(self):
        self.assertEqual(corrected("a apple"), "an apple")
        self.assertEqual(corrected("A apple"), "An apple")
        self.assertEqual(corrected("an dog"), "a dog")
        self.assertEqual(corrected("a hour ago"), "an hour ago")
        self.assertEqual(corrected("an university"), "a university")

    def test_a_an_exceptions_untouched(self):
        for text in (
            "a university",
            "a unique idea",
            "a user",
            "an honest man",
            "an hour",
            "a European trip",
            "an MBA student",
            "an E type",
        ):
            self.assertEqual(check(text), [], text)

    def test_misused_phrases(self):
        self.assertEqual(corrected("could of gone"), "could have gone")
        self.assertEqual(corrected("alot of work"), "a lot of work")
        self.assertEqual(corrected("irregardless"), "regardless")
        self.assertEqual(corrected("I have went home"), "I have gone home")
        self.assertEqual(corrected("she has saw it"), "she has seen it")
        self.assertEqual(corrected("between you and I"), "between you and me")

    def test_common_typos(self):
        self.assertEqual(corrected("teh cat"), "the cat")
        self.assertEqual(corrected("Teh cat"), "The cat")
        self.assertEqual(corrected("TEH cat"), "THE cat")
        self.assertEqual(corrected("I recieve mail"), "I receive mail")
        self.assertEqual(corrected("seperate rooms"), "separate rooms")

    def test_more_common_typos(self):
        for wrong, right in (
            ("collegue", "colleague"),
            ("comming", "coming"),
            ("existance", "existence"),
            ("independant", "independent"),
            ("occassion", "occasion"),
            ("recieved", "received"),
            ("refering", "referring"),
            ("rythm", "rhythm"),
            ("tendancy", "tendency"),
            ("truely", "truly"),
            ("vaccuum", "vacuum"),
            ("wich", "which"),
            ("beleif", "belief"),
        ):
            self.assertEqual(corrected(f"the {wrong} here"), f"the {right} here", wrong)
        self.assertEqual(corrected("Wich one?"), "Which one?")
        # "wich" inside "sandwich" must not match.
        self.assertEqual(check("a sandwich please"), [])

    def test_valid_or_variant_words_are_not_typos(self):
        # "calender" (the roller machine), "publically" and "supercede" are
        # valid or dictionary-listed words; an unconditional replacement
        # would corrupt correct text.
        for text in (
            "the calender smooths the paper",
            "Calender rolls shape steel",
            "publically available records",
            "she will supercede him as chair",
        ):
            self.assertEqual(check(text), [], text)

    def test_edits_are_sorted_and_non_overlapping(self):
        text = "I has teh cat , and she have alot"
        edits = check(text)
        self.assertTrue(edits)
        for earlier, later in zip(edits, edits[1:]):
            self.assertLessEqual(earlier.end, later.start)
        self.assertEqual([e.start for e in edits], sorted(e.start for e in edits))

    def test_offsets_are_python_codepoints(self):
        text = "héllo 😀 teh cat"
        edits = check(text)
        self.assertEqual(len(edits), 1)
        self.assertEqual(text[edits[0].start : edits[0].end], "teh")
        self.assertEqual(edits[0].start, 8)

    def test_kind_and_reason(self):
        for edit in check("I has teh cat , you is here"):
            self.assertIsInstance(edit, Edit)
            self.assertEqual(edit.kind, "grammar")
            self.assertTrue(edit.reason.endswith("."), edit.reason)
            self.assertLess(edit.start, edit.end)

    def test_links_and_emails_untouched(self):
        for text in (
            "See https://example.com/teh now",
            "Mail teh@example.com today",
            "Go to www.teh.example now",
        ):
            self.assertEqual(check(text), [], text)

    def test_technical_identifiers_untouched(self):
        for text in (
            "call foo_bar and baz_teh",
            "the file main.teh changed",
            "use os.path here",
            "check the snake_case_name",
        ):
            self.assertEqual(check(text), [], text)

    def test_markdown_fenced_code_untouched(self):
        for text in (
            "```python\nI has teh code\n```",
            "~~~\nI has teh code\n~~~",
            "````\nI has teh code\n````",
            "~~~\nI has teh code",
        ):
            self.assertEqual(check(text), [], text)

        text = "pre\n~~~\nI has teh code\n~~~\nI has post"
        self.assertEqual([(e.start, e.replacement) for e in check(text)], [(27, "I have")])

    def test_quoted_text_untouched(self):
        for text in (
            'He said "I has finished."',
            'The word "teh" is wrong.',
            "She wrote “you is here” in the note.",
        ):
            self.assertEqual(check(text), [], text)

    def test_good_sentences_produce_no_edits(self):
        for text in (
            "I have finished.",
            "She has a unique idea.",
            "You are right.",
            "An honest man paid a university fee.",
            "The cat sat on the mat.",
            "We were early and they were late.",
        ):
            self.assertEqual(check(text), [], text)

    def test_empty_and_plain_text(self):
        self.assertEqual(check(""), [])
        self.assertEqual(check("hello world"), [])


if __name__ == "__main__":
    unittest.main()
