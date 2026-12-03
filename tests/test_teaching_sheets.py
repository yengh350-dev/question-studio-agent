import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from assessments import Assessments
from engine import generate
from school_word import word_paper
from store import Conflict, Store
from teaching_sheets import teaching_sheet


class TeachingSheetTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name)/"studio.db")
        self.assessments = Assessments(self.store)
        self.material = self.store.material("demo-algorithms")
        self.chapter = self.material["chapters"][0]["id"]
        plan = dict(chapter_ids=[self.chapter], count=8, types={"single":2,"multiple":2,"judge":2,"brief":2},
                    difficulty={"easy":4,"medium":4})
        self.questions = self.store.create_questions(self.material,generate(self.material,plan))
        self.ids = ",".join(q["id"] for q in self.questions)
        self.params = {"items":self.ids,"chapter_id":self.chapter,"material_id":self.material["id"]}

    def sheet(self, params=None, **updates):
        return teaching_sheet(self.store,self.assessments,{**(self.params if params is None else params),**updates})

    def test_actual_batch_and_student_export(self):
        student = self.sheet()
        expected = [q["stem"] for kind in ("single","multiple","judge","brief") for q in self.questions if q["type"]==kind]
        items = [q for section in student["sections"] for q in section["items"]]
        self.assertEqual([q["stem"] for q in items],expected)
        self.assertEqual([q["number"] for q in items],list(range(1,9)))
        self.assertTrue(all(not {"quote","source","answer","rubric"}.intersection(q) for q in items))
        teacher = self.sheet(edition="teacher")
        self.assertEqual(teacher["sections"][0]["items"][0]["quote"], next(q["quote"] for q in self.questions if q["type"]=="single"))
        for paper in (student,teacher):
            with ZipFile(BytesIO(word_paper(paper))) as doc:
                body = doc.read("word/document.xml").decode()
                for token in ("参考答案","教材出处"):
                    self.assertEqual(token in body,paper["edition"]=="teacher")
                self.assertNotIn("None",body)
                self.assertNotIn("满分",body)
                self.assertIn(expected[0],body)
        for updates in ({"items":self.ids.split(",")[0]},{"chapter_id":"other"},{"material_id":"other"}):
            with self.assertRaises(KeyError):
                self.sheet(**updates)

    def test_edited_and_discarded_drafts_and_stale_download(self):
        revision = self.sheet()["revision"]
        q = self.questions[0]
        self.store.change(q["id"],{"version":1,"question":{"stem":"更正后的题干"}},"edit")
        self.assertIn("更正后的题干",json.dumps(self.sheet(),ensure_ascii=False))
        with self.assertRaises(Conflict):
            self.sheet(revision=revision)
        self.store.change(q["id"],{"version":2,"status":"discarded"},"transition")
        self.assertEqual(self.sheet()["item_count"],7)
        for q in self.questions[1:]:
            self.store.change(q["id"],{"version":1,"status":"discarded"},"transition")
        with self.assertRaisesRegex(ValueError,"均已废弃"):
            self.sheet()

    def test_frozen_score_and_source_survive_later_question_edits(self):
        bp = self.assessments.save_blueprint(dict(title="现场测验",duration=35,material_id=self.material["id"],
                                             sections=[{"title":"题组甲","count":1,"points":17}]))
        trial = self.assessments.preview(bp)
        paper = self.assessments.create_paper(dict(blueprint_id=bp["id"],blueprint_version=bp["version"],preview_token=trial["preview_token"]))
        q = paper["snapshot"]["sections"][0]["items"][0]
        params = {"paper_id":paper["id"],"version":"1"}
        sheet = self.sheet(params,edition="teacher")
        self.assertEqual(sheet["sections"][0]["items"][0]["stem"],q["stem"])
        self.assertEqual(sheet["duration"],35)
        self.assertEqual(sheet["total_points"],17)
        self.assertEqual(sheet["sections"][0]["items"][0]["points"],17)
        row = self.store.change(q["question_id"],{"version":1,"status":"draft"},"transition")
        self.store.change(q["question_id"],{"version":row["version"],"question":{"stem":"不同题库版本"}},"edit")
        self.assertEqual(sheet,self.sheet(params,edition="teacher"))
        with self.assertRaises(ValueError):
            self.sheet(params,version="")
        with self.assertRaises(KeyError):
            self.sheet(params,version="2")
