"""Verify the curated diagnostic tier independently of metadata-only quotas."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engine import TYPES, generate, normalize
from store import Store


class ChallengeTierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as directory:
            cls.material = Store(Path(directory) / "demo.sqlite3").material("demo-algorithms")
        cls.chapters = [chapter["id"] for chapter in cls.material["chapters"]]
        cls.points = [point["id"] for chapter in cls.material["chapters"] for point in chapter["points"]]

    def command(self, level, kind):
        count = len(self.points)
        return {"count": count, "types": {kind: count}, "difficulty": {level: count},
                "chapter_ids": self.chapters, "point_counts": dict.fromkeys(self.points, 1)}

    def test_challenge_single_choice_has_independent_context_for_each_point(self):
        easy = generate(self.material, self.command("easy", "single"))
        hard = generate(self.material, self.command("hard", "single"))
        self.assertEqual(len(hard), 15)
        for basic, advanced in zip(easy, hard):
            with self.subTest(point=advanced["knowledge"]):
                self.assertEqual(basic["point_id"], advanced["point_id"])
                self.assertEqual(basic["quote"], advanced["quote"])
                self.assertEqual(len(advanced["answer"]), 1)
                self.assertEqual(len(set(advanced["options"])), 4)
                self.assertNotEqual(set(basic["options"]), set(advanced["options"]))
                self.assertNotEqual(basic["options"][basic["answer"][0]], advanced["options"][advanced["answer"][0]])
                self.assertNotIn(normalize(advanced["quote"]), normalize(advanced["stem"]))

    def test_all_challenge_types_reference_evidence_and_use_explicit_checks(self):
        pages = {kind: generate(self.material, self.command("hard", kind)) for kind in TYPES}
        self.assertEqual(sum(len(items) for items in pages.values()), 60)
        for single, multiple, brief, judge in zip(*(pages[kind] for kind in TYPES)):
            with self.subTest(point=single["knowledge"]):
                point = single["point_id"]
                self.assertTrue(all(item["point_id"] == point for item in (multiple, brief, judge)))
                self.assertEqual(len(multiple["answer"]), 2)
                approved = {multiple["options"][index] for index in multiple["answer"]}
                self.assertIn(single["options"][single["answer"][0]], approved)
                self.assertIn("验证步骤", brief["answer"])
                self.assertTrue(all(option in brief["answer"] for option in approved))
                self.assertEqual(judge["options"], ["正确", "错误"])
                self.assertEqual(judge["answer"], [0] if single["options"][single["answer"][0]] in judge["stem"] else [1])
                self.assertTrue(all(item["quote"] in item["explanation"] for item in (single, multiple, brief, judge)))


if __name__ == "__main__":
    unittest.main()
