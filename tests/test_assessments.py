import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO

from assessments import Assessments, match_blueprint
from exports import paper_docx, paper_markdown
from store import Conflict, Store


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "bank.db"
        self.store = Store(self.db)
        self.service = Assessments(self.store)
        self.material_id = "demo-algorithms"
        self.plan = {"title": "核心测验", "material_id": self.material_id, "duration": 35,
                     "sections": [{"title": "应用题组", "count": 1, "points": 10}]}

    def create(self, blueprint=None, seed=23):
        bp = blueprint or self.service.save_blueprint(self.plan)
        preview = self.service.preview({**bp, "seed": seed})
        paper = self.service.create_paper({"blueprint_id": bp["id"], "blueprint_version": bp["version"],
                                          "seed": seed, "preview_token": preview["preview_token"]})
        return paper

    def test_global_assignment_and_duplicates(self):
        def item(key, kind, stem):
            return {"question_id":key, "type":kind, "difficulty":"easy", "chapter_id":"chapter", "stem":stem}
        items = [item("q1", "single", "专用题；不可重复"), item("q2", "brief", "通用题内容"),
                 item("q3", "single", "专用题不可重复")]
        blueprint = {"sections":[{"title":"宽条件", "type":"", "difficulty":"", "chapter_id":"", "count":1},
                                  {"title":"窄条件", "type":"single", "difficulty":"", "chapter_id":"chapter", "count":1}]}
        result = match_blueprint(blueprint, items, 3)
        self.assertTrue(result["ready"])
        self.assertEqual([s["items"][0]["question_id"] for s in result["sections"]], ["q2","q1"])
        blueprint["sections"][1]["count"] = 2
        not_ready = match_blueprint(blueprint, items, 3)
        self.assertFalse(not_ready["ready"])
        self.assertEqual(not_ready["sections"][1]["available"], 1)

    def test_migration_reopen_and_frozen_snapshot(self):
        self.assertEqual(len(self.store.questions()), 4)
        paper = self.create()
        q = paper["snapshot"]["sections"][0]["items"][0]
        blank = self.store.change(q["question_id"], {"version":1, "status":"draft"}, "transition")
        edited = self.store.change(q["question_id"], {"version":blank["version"], "question":{"stem":q["stem"] + " 请说明理由。"}}, "edit")
        review = self.store.change(q["question_id"], {"version":edited["version"], "status":"review"}, "transition")
        self.store.change(q["question_id"], {"version":review["version"], "status":"banked", "ack_duplicate":True}, "transition")
        v2 = self.service.revise_paper(paper["id"], {"version":1,"seed":28})
        self.assertEqual(v2["version"], 2)
        self.assertEqual(len(v2["versions"]), 2)
        self.assertNotEqual(v2["snapshot"]["sections"][0]["items"][0]["stem"], q["stem"])
        reopened = Assessments(Store(self.db))
        self.assertEqual(reopened.paper(paper["id"], 1)["snapshot"], paper["snapshot"])
        self.assertEqual(reopened.papers()[0]["latest_version"], 2)
        with self.assertRaises(Conflict):
            reopened.revise_paper(paper["id"], {"version":1,"seed":24})

    def test_shortages_stale_tokens_and_validation(self):
        inadequate = {**self.plan, "sections":[{**self.plan["sections"][0], "count":2}]}
        bp = self.service.save_blueprint(inadequate)
        preview = self.service.preview(bp)
        self.assertEqual(preview["assigned"], 1)
        self.assertEqual(preview["sections"][0]["shortage"], 1)
        with self.assertRaisesRegex(ValueError, "题库未满足"):
            self.service.create_paper({"blueprint_id":bp["id"], "blueprint_version":bp["version"],
                                       "preview_token":preview["preview_token"]})
        self.assertEqual(self.service.papers(), [])
        edited = self.service.save_blueprint({**self.plan,"version":bp["version"]},bp["id"])
        with self.assertRaisesRegex(Conflict, "重新预检"):
            self.service.create_paper({"blueprint_id":bp["id"], "blueprint_version":edited["version"],
                                       "preview_token":preview["preview_token"]})
        with self.assertRaises(Conflict):
            self.service.save_blueprint({**self.plan,"version":1},bp["id"])
        with self.assertRaisesRegex(ValueError, "章节"):
            self.service.save_blueprint({**self.plan,"sections":[{**self.plan["sections"][0], "chapter_id":"foreign"}]})

    def test_export_has_separate_editions(self):
        paper = self.create()
        student = paper_markdown(paper, False).decode()
        teacher = paper_markdown(paper, True).decode()
        for token in ("参考答案","教材出处","题库记录"):
            self.assertIn(token, teacher)
            self.assertNotIn(token, student)
        self.assertIn("姓名", student)
        self.assertIn("限时 35", teacher)
        for teacher_edition in (True, False):
            with ZipFile(BytesIO(paper_docx(paper, teacher_edition))) as file:
                content = file.read("word/document.xml").decode()
                self.assertEqual("参考答案" in content, teacher_edition)

    def test_filters_run_before_bank_window(self):
        old = self.store.questions(status="banked")[0]
        template = self.store.questions(status="draft")[0]
        with self.store.db() as con:
            body = con.execute("SELECT body FROM questions WHERE id=?", (template["id"],)).fetchone()[0]
            rows = [(f"bulk-{i}", self.material_id, body, "draft", 1, "2099", "2099") for i in range(3001)]
            con.executemany("INSERT INTO questions VALUES (?,?,?,?,?,?,?)", rows)
        self.assertEqual(self.store.questions(status="banked")[0]["id"], old["id"])
        self.assertEqual(self.store.export_questions([old["id"], old["id"]])[0]["id"], old["id"])


if __name__ == "__main__":
    unittest.main()
