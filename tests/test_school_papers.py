"""Frozen school papers, edition isolation, and native Word exports."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from school_papers import SchoolPapers, edition_view, preview_paper
from school_word import word_paper
from store import Conflict, Store
from exports import W


class SchoolPaperTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name) / "school.sqlite3")
        self.service = SchoolPapers(self.store)
        self.plan = {"stage":"middle","grade":8,"subject":"math","mode":"mock","seed":831}

    def test_frozen_original_and_edition_separation(self):
        paper, saved = self.service.create(self.plan)
        self.assertTrue(saved)
        self.assertNotIn("seed",paper)
        teacher = self.service.paper(paper["id"],"teacher")
        self.assertEqual(teacher["seed"],831)
        for sec in teacher["sections"]:
            self.assertEqual(sum(q["points"] for q in sec["items"]),sec["points"])
            for q in sec["items"]:
                self.assertTrue(q["answer"])
                self.assertTrue(q["rubric"])
        self.assertEqual(edition_view(teacher,"student"),paper)
        self.assertNotRegex(json.dumps(paper),r'"(answer|rubric|seed)"\s*:')
        with patch("curriculum.generate",side_effect=AssertionError("archive should not generate again")):
            self.assertEqual(SchoolPapers(self.store).paper(paper["id"]),paper)
        with self.assertRaises(KeyError):
            self.service.paper("absent")
        with self.assertRaises(ValueError):
            self.service.paper(paper["id"],"both")

    def test_preview_is_read_only_and_matches_seeded_generation(self):
        preview = preview_paper(self.plan)
        self.assertNotIn("id",preview)
        self.assertNotIn("seed",preview)
        self.assertEqual(self.service.listing({})["total"],0)
        actual,_ = self.service.create(self.plan)
        self.assertEqual(actual["sections"],preview["sections"])

    def test_concurrent_retries_without_seed(self):
        plan = {**self.plan,"request_id":"my-school-print-001"}
        del plan["seed"]
        with ThreadPoolExecutor(max_workers=6) as pool:
            copies = list(pool.map(lambda _:self.service.create(plan),range(6)))
        self.assertEqual(len({x["id"] for x,_ in copies}),1)
        self.assertEqual(sum(new for _,new in copies),1)
        with self.assertRaises(Conflict):
            self.service.create({**plan,"grade":9})
        self.assertEqual(self.service.listing({})["total"],1)

    def test_invalid_input_and_filters(self):
        for changes in [{"grade":True},{"grade":5},{"stage":[]},{"seed":False},{"seed":-1},
                        {"mode":{}},{"subject":"missing"},{"request_id":"!bad"},{"bogus":123}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.service.create({**self.plan,**changes})
        self.assertEqual(self.service.listing({})["items"],[])
        paper,_ = self.service.create(self.plan)
        self.assertEqual(self.service.listing({"stage":"middle","grade":"8","subject":"math"})["items"][0]["id"],paper["id"])
        self.assertEqual(self.service.listing({"grade":"9"})["total"],0)
        self.assertNotIn("sections",self.service.listing({})["items"][0])
        for q in [{"limit":"-1"},{"offset":"-1"},{"grade":"x"},{"stage":"all"}]:
            with self.assertRaises(ValueError):
                self.service.listing(q)

    def test_diagram_and_writing_response_are_editable_print_forms(self):
        math,_ = self.service.create(self.plan)
        fig = {"type":"diagram","shape":"right_triangle","title":"直角三角形示意图",
               "width_label":"12 cm","height_label":"5 cm"}
        math["sections"][0]["items"][0]["stimulus"] = fig
        with ZipFile(io.BytesIO(word_paper(math))) as doc:
            self.assertTrue(doc.read("word/media/geometry1.png").startswith(b"\x89PNG"))
            self.assertIn("image/png",doc.read("[Content_Types].xml").decode())
            self.assertIn("几何题图",doc.read("word/document.xml").decode())
            self.assertIn("水平边　12 cm",doc.read("word/document.xml").decode())
        chinese,_ = self.service.create({"stage":"primary","grade":5,"subject":"chinese"})
        with ZipFile(io.BytesIO(word_paper(chinese))) as doc:
            root = ET.fromstring(doc.read("word/document.xml"))
            self.assertIn("作文稿纸","".join(root.itertext()))
            self.assertTrue(any(len(table.findall("w:tr/w:tc",{"w":W}))>=240
                                for table in root.findall(".//w:tbl",{"w":W})))

    def test_word_printed_student_and_teacher(self):
        paper,_ = self.service.create(self.plan)
        teacher = self.service.paper(paper["id"],"teacher")
        item = teacher["sections"][0]["items"][0]
        teacher["sections"][0]["teacher_script"] = "READING-PASSAGE-001"
        item["answer"] = "REVIEW-ANSWER-123"
        item["rubric"] = "REVIEW-NOTE-001"
        item["stimulus"] = {"type":"table","title":"统计材料","headers":["甲","乙"],"rows":[["5","4"]]}
        for view in (teacher,edition_view(teacher,"student")):
            with ZipFile(io.BytesIO(word_paper(view))) as archive:
                doc = ET.fromstring(archive.read("word/document.xml"))
                text = "".join(doc.itertext())
                self.assertIn("统计材料",text)
                self.assertIn(view["title"],text)
                self.assertIn(view["sections"][0]["title"],text)
                self.assertIsNotNone(doc.find(".//w:tbl",{"w":W}))
                self.assertIn("PAGE",archive.read("word/footer1.xml").decode())
                if view["edition"] == "student":
                    self.assertNotIn("READING-PASSAGE-001",text)
                    self.assertNotIn("REVIEW-",text)
                    self.assertIn("姓名",text)
                    self.assertNotIn("参考答案",text)
                else:
                    self.assertIn("READING-PASSAGE-001",text)
                    self.assertIn("REVIEW-ANSWER-123",text)
                    self.assertIn("REVIEW-NOTE-001",text)
        activity,_ = self.service.create({"stage":"primary","subject":"math","grade":1})
        with ZipFile(io.BytesIO(word_paper(activity))) as archive:
            text = "".join(ET.fromstring(archive.read("word/document.xml")).itertext())
            self.assertIn("学生活动页",text)
            self.assertNotIn("满分",text)
