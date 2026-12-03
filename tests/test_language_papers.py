import random
import unittest

from data import k12_chinese, k12_english
from school_papers import preview_paper


class LanguagePaperTests(unittest.TestCase):
    def test_every_reading_key_cites_the_original_text(self):
        for corpus in (k12_english.TEXTS, k12_english.EXTRA_TEXTS):
            for title, text, *_ in corpus.values():
                with self.subTest(title=title):
                    self.assertIn(k12_english.CLUES[title], text)

    def test_oral_stations_and_teacher_only_story(self):
        for grade in (1, 2):
            for mode, count in (("practice", 2), ("mock", 3)):
                for subject, module in (("chinese", k12_chinese), ("english", k12_english)):
                    with self.subTest(grade=grade, subject=subject, mode=mode):
                        sheet = module.build(grade, random.Random(7), mode)
                        self.assertEqual(len(sheet), count)
                        self.assertTrue(all(q["kind"] == "oral" for sec in sheet for q in sec["items"]))
                plan = dict(stage="primary", grade=grade, subject="chinese", seed=7, mode=mode)
                self.assertIn("teacher_script", k12_chinese.build(grade, random.Random(7), mode)[0])
                student = preview_paper(plan)
                self.assertNotIn("teacher_script", student["sections"][0])
                self.assertNotIn("stimulus", student["sections"][0])
