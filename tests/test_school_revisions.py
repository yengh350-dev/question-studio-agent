from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from school_papers import SchoolPapers
from school_word import word_paper
from store import Conflict,Store


class SchoolRevisions(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service=SchoolPapers(Store(Path(tmp.name)/"classroom.db"))
        public,_=self.service.create(dict(stage="middle",grade=8,subject="math",mode="mock",seed=123))
        self.key=public["id"]
        self.original=self.service.paper(self.key,"teacher")

    def patch(self,q):
        return {k:q[k] for k in ("number","stem","answer","rubric","options") if k in q}

    def revision(self):
        first=self.patch(self.original["sections"][0]["items"][0])
        second=self.patch(self.original["sections"][-1]["items"][0])
        first.update(answer="C",stem="请根据图中数据选择正确式子。",options=["选项甲","选项乙","选项丙","选项丁"],rubric="教师评阅提示 X001")
        second.update(stem="写出一条正确的等式。",answer="教师参考 X002",rubric="教师评阅 X003")
        return dict(title="八年级第一课 · 随堂检测",note="教师备课说明 X004",edits=[first,second],request_id="revised-print-001")

    def test_multi_item_revision_preserves_sources_and_separates_editions(self):
        plan=self.revision()
        teacher,created=self.service.revise(self.key,plan)
        self.assertTrue(created)
        self.assertEqual(teacher["correction"]["numbers"],[q["number"] for q in plan["edits"]])
        for old,updated in zip(self.original["sections"],teacher["sections"]):
            self.assertEqual(old["points"],updated["points"])
            self.assertEqual(old.get("stimulus"),updated.get("stimulus"))
            for src,q in zip(old["items"],updated["items"]):
                if q["number"] not in teacher["correction"]["numbers"]:
                    self.assertEqual(q,src)
                self.assertEqual(q.get("stimulus"),src.get("stimulus"))
        self.assertEqual(self.original,self.service.paper(self.key,"teacher"))
        self.assertEqual(self.service.revise(self.key,plan),(teacher,False))
        student=self.service.paper(teacher["id"])
        public=json.dumps(student,ensure_ascii=False)
        self.assertNotIn("correction",student)
        self.assertNotIn("X00",public)
        self.assertNotIn("rubric",public)
        self.assertEqual(student["edition_number"],2)
        for view in (student,teacher):
            with ZipFile(BytesIO(word_paper(view))) as doc:
                xml=doc.read("word/document.xml").decode()
                self.assertIn("第一课",xml)
                self.assertIn("卷本 V2",xml)
                self.assertIn("请根据图中数据",xml)
                self.assertEqual("教师评阅提示 X001" in xml,view is teacher)
                self.assertNotIn("X004",xml)
        v3,_=self.service.revise(teacher["id"],dict(plan,edits=[],request_id="third-edition",title="第三版"))
        reopened=SchoolPapers(self.service.store)
        versions=[x["id"] for x in reopened.history(v3["id"])]
        self.assertEqual(versions,[v3["id"],teacher["id"],self.key])
        self.assertEqual(reopened.history(self.key),reopened.history(teacher["id"]))
        self.assertEqual(reopened.listing({"latest":"1"})["total"],1)
        self.assertEqual(reopened.listing({"latest":"1","grade":"8"})["items"][0]["id"],v3["id"])
        self.assertEqual(reopened.listing({})["total"],3)

    def test_atomic_save_and_validation(self):
        plan=self.revision()
        bad=plan["edits"][0]
        for edit in (dict(bad,options=["A"]*4),dict(bad,answer="Z"),dict(bad,number=False),
                     dict(bad,answer=""),dict(bad,seed=1),dict(bad,stem="bad\x00xml")):
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                self.service.revise(self.key,dict(plan,edits=[plan["edits"][1],edit]))
        with self.assertRaises(ValueError):
            self.service.revise(self.key,dict(plan,edits=[],title=self.original["title"]))
        self.assertEqual(len(self.service.history(self.key)),1)

    def test_concurrent_writers_and_retry(self):
        def submit(index):
            try:
                return self.service.revise(self.key,dict(self.revision(),request_id=f"save-request-{index}"))[1]
            except Conflict:
                return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(submit,range(4))),1)
        self.assertEqual(len(self.service.history(self.key)),2)
        self.assertEqual(self.service.listing({})["total"],2)
