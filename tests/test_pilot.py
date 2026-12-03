from unittest import TestCase
from unittest.mock import patch

import pilot


class ClassroomPilotTests(TestCase):
    def test_detects_missing_key_and_leaked_teacher_content(self):
        read = pilot.word_lines

        def altered(paper, edition):
            lines = read(paper, edition)
            if paper["subject"] == "math" and edition == "teacher":
                lines.remove(next(s for s in lines if s.startswith("评分参考　")))
            if paper["subject"] == "english" and edition == "student":
                lines.append(next(g["teacher_script"] for g in paper["sections"] if g.get("teacher_script")))
            return lines

        with patch.object(pilot, "word_lines", side_effect=altered):
            self.assertEqual([c["passed"] for c in pilot.report()["checks"]], [True, False, False])

    def test_student_and_teacher_must_match_the_expected_stems(self):
        read = pilot.word_lines

        def altered(paper, edition):
            lines = read(paper, edition)
            if paper["subject"] == "chinese":
                lines.remove(next(s for s in lines if s.startswith("1. （")))
            return lines

        with patch.object(pilot, "word_lines", side_effect=altered):
            self.assertEqual([c["passed"] for c in pilot.report()["checks"]], [False, True, True])
