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

    def test_third_person_after_auxiliaries_is_untouched(self):
        for text in (
            "Did he have it?",
            "Does she have a car?",
            "Did they have a car?",
            "She can have mine.",
            "He should have gone.",
            "They will have finished.",
            "It may have worked.",
            "We could have waited.",
            "You would have known.",
            "He must have left.",
            "Let her have it.",
            "Make him have it.",
        ):
            self.assertEqual(check(text), [], text)

    def test_third_person_compound_and_clause_agreement(self):
        for wrong, right in (
            ("You and he is friends.", "You and he are friends."),
            ("You and he was friends.", "You and he were friends."),
            ("You and he has a car.", "You and he have a car."),
            ("My sister and he is late.", "My sister and he are late."),
        ):
            self.assertEqual(corrected(wrong), right)
        for text in (
            "You and he are friends.",
            "My sister and he are late.",
            "He left and he is here.",
            "It rained and he was soaked.",
            "Neither he nor she are ready.",
            "Neither he nor she is ready.",
            "Did you and he have a car?",
            "Can you and he have a car?",
        ):
            self.assertEqual(check(text), [], text)
        self.assertEqual(corrected("He left and he are here."), "He left and he is here.")

    def test_case_is_preserved(self):
        self.assertEqual(corrected("I HAS finished"), "I HAVE finished")
        self.assertEqual(corrected("You Is right"), "You Are right")
        self.assertEqual(corrected("She Have a car"), "She Has a car")

    def test_repeated_words(self):
        self.assertEqual(corrected("the the cat"), "the cat")
        self.assertEqual(corrected("We we went home"), "We went home")
        self.assertEqual(corrected("word  word"), "word")
        self.assertEqual(corrected("word\n\nword"), "word")
        self.assertEqual(corrected("word\n\nword cat"), "word\n\ncat")
        self.assertEqual(corrected("word word\n\nnext"), "word\n\nnext")
        self.assertEqual(corrected("word\nword\n\nnext"), "word\n\nnext")
        self.assertEqual(corrected("word\n\nword\nnext"), "word\n\nnext")
        self.assertEqual(corrected("word\nword\n  next"), "word\n  next")
        self.assertEqual(corrected("word\r\n\r\nword cat"), "word\r\n\r\ncat")
        self.assertEqual(corrected("word word  next"), "word  next")
        self.assertEqual(corrected("I I am here"), "I am here")

    def test_repeated_word_edit_leaves_the_following_space_alone(self):
        text = "see the the cat"
        self.assertEqual([(text[e.start : e.end], e.replacement) for e in check(text)], [("the the", "the")])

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

    def test_dot_files_and_compound_names_untouched(self):
        for text in (
            "The architecture-specific .flatpak files are available.",
            "Edit your .bashrc and remove the .gitignore entry.",
            "Install python3-gobject gobject-introspection first.",
        ):
            self.assertEqual(check(text), [], text)
        self.assertEqual(corrected("Wait . See what happens."), "Wait. See what happens.")

    def test_a_an(self):
        self.assertEqual(corrected("a apple"), "an apple")
        self.assertEqual(corrected("A apple"), "An apple")
        self.assertEqual(corrected("an dog"), "a dog")
        self.assertEqual(corrected("a hour ago"), "an hour ago")
        self.assertEqual(corrected("an university"), "a university")

    def test_letter_a_is_not_an_article(self):
        for text in (
            "Plan A is good.",
            "Vitamin A is important.",
            "A is for apple.",
            "Choose A or B.",
            "A was the first option.",
        ):
            self.assertEqual(check(text), [], text)
        self.assertEqual(corrected("A apple is good."), "An apple is good.")
        self.assertEqual(corrected("A hour ago."), "An hour ago.")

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

    def test_labels_named_i_are_untouched(self):
        for text in (
            "Chapter I is long.",
            "Henry I has a castle.",
            "Elizabeth I was the queen.",
            "The pronoun I is capitalised.",
            "See section i for details.",
        ):
            self.assertEqual(check(text), [], text)

    def test_compound_subject_with_i(self):
        self.assertEqual(corrected("Tom and I is late"), "Tom and I are late")
        self.assertEqual(corrected("Yesterday my sister and I is late"), "Yesterday my sister and I are late")
        self.assertEqual(corrected("He left. She and I is here"), "He left. She and I are here")
        self.assertEqual(corrected("Tom and I has a car"), "Tom and I have a car")
        self.assertEqual(corrected("Yesterday I has a question"), "Yesterday I have a question")
        self.assertEqual(corrected("When I is late"), "When I am late")
        self.assertEqual(corrected("I are ready"), "I am ready")
        self.assertEqual(corrected("He met Tom\nI is late"), "He met Tom\nI am late")
        # A new clause keeps the singular pronoun.
        self.assertEqual(corrected("You are tall and I is short"), "You are tall and I am short")
        self.assertEqual(corrected("It rained and I is soaked"), "It rained and I am soaked")
        for text in ("Tom and I are late", "Tom and I were late", "If I were you", "I am ready"):
            self.assertEqual(check(text), [], text)

    def test_a_clause_after_and_is_untouched(self):
        for text in (
            "And I am happy.",
            "He called, and I was out.",
            "It works and I am happy.",
            "She left and I am sad.",
            "It rained and I was soaked.",
            "Tom slept and I was bored.",
            "Neither he nor I am ready.",
            "Either you go or I am leaving.",
            "My sister and I are late.",
        ):
            self.assertEqual(check(text), [], text)

    def test_reason_names_the_subject(self):
        self.assertEqual(check("Tom and I is late")[0].reason, "Use 'are' with a compound subject.")
        self.assertEqual(check("I is late")[0].reason, "Use 'am' with 'I'.")
        edit = check("héllo I has")[0]
        self.assertEqual(("héllo I has"[edit.start : edit.end], edit.replacement), ("I has", "I have"))

    def test_echo_words_and_names_are_not_repetitions(self):
        for text in (
            "Knock knock. Who's there?",
            "Ho ho ho, merry Christmas.",
            "There there, it will be all right.",
            "Now now, let's not argue.",
            "Well well, look who is back.",
            "Blah blah blah, nobody listens.",
            "The scanner goes beep beep.",
            "Right right, I get it. Look look!",
            "Night night, sleep tight.",
            "We flew to Bora Bora and Wagga Wagga.",
        ):
            self.assertEqual(check(text), [], text)
        self.assertEqual(corrected("Bora bora is a place"), "Bora is a place")

    def test_accidental_repetitions_are_still_found(self):
        for wrong, right in (
            ("he has has a car", "he has a car"),
            ("I like like it", "I like it"),
            ("we go go there", "we go there"),
            ("they come come home", "they come home"),
            ("a long long name", "a long name"),
            ("look it up up there", "look it up there"),
            ("we are now now ready", "we are now ready"),
            ("there there is one", "there is one"),
            ("The The cat", "The cat"),
            ("goes goes", "goes"),
        ):
            self.assertEqual(corrected(wrong), right)

    def test_a_an_follows_the_sound(self):
        for text in (
            "a U-turn",
            "a U-shaped valley",
            "a unilateral decision",
            "A Unicode character",
            "a euthanasia debate",
            "a UNICEF report",
            "a unisex style",
            "a utopia",
            "a ushanka",
            "A unicycle",
            "a ewe",
            "A USB-C port",
            "a R-shaped bar",
            "an uncle",
            "an update",
            "an unidentified object",
            "an usher",
            "an utter failure",
            "an unironic compliment",
            "an unissued stamp",
            "an unimportant detail",
            "an us-versus-them story",
            "an Euler path",
            "a unidirectional link",
            "a unimodal curve",
            "a uranium mine",
            "a unionized shop",
        ):
            self.assertEqual(check(text), [], text)
        for wrong, right in (
            ("an unilateral", "a unilateral"),
            ("a uncle", "an uncle"),
            ("an uterus", "a uterus"),
            ("a heirloom", "an heirloom"),
            ("a hourly rate", "an hourly rate"),
            ("an unicorn", "a unicorn"),
            ("an unicycle", "a unicycle"),
            ("a update", "an update"),
        ):
            self.assertEqual(corrected(wrong), right)

    def test_abbreviations_and_names(self):
        self.assertEqual(check("Ping me on IM."), [])
        self.assertEqual(corrected("IM sure"), "I'M sure")
        self.assertEqual(check("He arrived early, as is his wont."), [])
        self.assertEqual(corrected("He wont go."), "He won't go.")
        for text in ("Teh Tarik is a drink.", "Daniel Teh signed the report."):
            self.assertEqual(check(text), [], text)
        self.assertEqual(corrected("Teh cat sat there."), "The cat sat there.")

    def test_saw_as_a_noun(self):
        self.assertEqual(check("The board has saw marks."), [])
        self.assertEqual(corrected("I have saw it"), "I have seen it")

    def test_a_an_sound_based_exceptions(self):
        # /j/- and /w/-onset words take "a", whatever their first letter.
        for text in (
            "a eucalyptus tree",
            "a ewe",
            "a eulogize speech",
            "a euphony",
            "a unity of purpose",
            "a unicycle",
            "a unison",
            "a unitard",
        ):
            self.assertEqual(check(text), [], text)
        self.assertEqual(corrected("an eucalyptus tree"), "a eucalyptus tree")
        self.assertEqual(corrected("An unity of purpose"), "A unity of purpose")
        # Silent-h words take "an".
        for text in ("an honorary degree", "an hourly update"):
            self.assertEqual(check(text), [], text)
        self.assertEqual(corrected("a honorary degree"), "an honorary degree")
        self.assertEqual(corrected("A hourly update"), "An hourly update")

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
            self.assertEqual(edit.kind, "spelling" if "misspelling" in edit.reason else "grammar")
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
            "He said 'I has finished.'",
            "The word 'teh' is wrong.",
            "She wrote ‘you is here’ in the note.",
        ):
            self.assertEqual(check(text), [], text)

    def test_apostrophes_do_not_start_quoted_regions(self):
        for text in (
            "don't go and I'm here",
            "don’t go and I’m here",
            "The writer's draft isn't ready.",
        ):
            self.assertEqual(check(text), [], text)

    def test_inline_backticks_do_not_span_lines(self):
        self.assertEqual(corrected("`start\nI has prose"), "`start\nI have prose")
        self.assertEqual(
            corrected("`start\nI has prose`\nI has post"),
            "`start\nI have prose`\nI have post",
        )
        text = "I has `teh` prose"
        self.assertEqual(
            [(text[e.start : e.end], e.replacement) for e in check(text)],
            [("I has", "I have")],
        )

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
