import unittest

from belleprose.rules import check


def corrected(text):
    out, position = [], 0
    for edit in check(text):
        out.append(text[position : edit.start])
        out.append(edit.replacement)
        position = edit.end
    out.append(text[position:])
    return "".join(out)


class ThirdPersonContextTests(unittest.TestCase):
    def test_base_verbs_after_auxiliaries_are_untouched(self):
        for text in (
            "Did he have it?",
            "Does she have a car?",
            "Can it have finished?",
            "Could he have known?",
            "Must she have left?",
            "Need he have permission?",
            "Didn't he have it?",
            "Won't she have time?",
            "Did\nhe have it?",
        ):
            with self.subTest(text=text):
                self.assertEqual(check(text), [])

    def test_compound_subjects_are_untouched(self):
        for text in (
            "You and he are friends",
            "My sister and she are friends",
            "He and it are ready",
            "You and\nhe are friends",
        ):
            with self.subTest(text=text):
                self.assertEqual(check(text), [])

    def test_genuine_third_person_errors_are_still_corrected(self):
        for wrong, right in (
            ("I think he have it", "I think he has it"),
            ("Yesterday she have time", "Yesterday she has time"),
            ("You are tall and he are short", "You are tall and he is short"),
            ("It rained and she are soaked", "It rained and she is soaked"),
        ):
            with self.subTest(wrong=wrong):
                self.assertEqual(corrected(wrong), right)


class ArticleLabelTests(unittest.TestCase):
    def test_capital_a_used_as_a_label_is_untouched(self):
        for text in (
            "Plan A is good",
            "Vitamin A is important",
            "Appendix A was added",
            "A is good",
            "A was added",
        ):
            with self.subTest(text=text):
                self.assertEqual(check(text), [])

    def test_real_article_errors_are_still_corrected(self):
        for wrong, right in (
            ("A apple", "An apple"),
            ("A hour", "An hour"),
            ("He ate a apple", "He ate an apple"),
            ("One. A apple", "One. An apple"),
        ):
            with self.subTest(wrong=wrong):
                self.assertEqual(corrected(wrong), right)


if __name__ == "__main__":
    unittest.main()
