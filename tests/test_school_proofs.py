from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
import xml.etree.ElementTree as ET

from school_issues import SchoolIssues
from school_papers import SchoolPapers
from school_proofs import SchoolProofs
from store import Conflict, Store


def text_of(doc):
    with ZipFile(BytesIO(doc)) as archive:
        return "".join(ET.fromstring(archive.read("word/document.xml")).itertext())


class IssuedErrataTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name)/"class.sqlite3")
        self.papers = SchoolPapers(self.store)
        self.issues = SchoolIssues(self.store)
        self.proofs = SchoolProofs(self.store)
        initial,_ = self.papers.create({"stage":"middle","grade":8,"subject":"math","seed":12})
        self.root = initial["id"]
        self.head = self.root
        self.code = self.issue("八年级一班")
        item = self.papers.paper(self.root,"teacher")["sections"][0]["items"][0]
        self.initial = {key:item[key] for key in ("number","stem","answer","rubric","options")}
        self.revisions = 0

    def issue(self,name):
        receipt,_ = self.issues.register(self.head,{"class_label":name,"latest_id":self.head,"allow_historical":False})
        return receipt["code"]

    def revise(self, fields=None):
        self.revisions += 1
        paper,_ = self.papers.revise(self.head,{"request_id":f"proof-case-{self.revisions}","title":f"课堂模拟 {self.revisions}",
                         "note":"教师私有校订备注","edits":[{**self.initial,**fields}] if fields is not None else []})
        self.head = paper["id"]

    def publish(self):
        return self.proofs.publish(self.root,{"code":self.code,"target":self.head})

    def test_identifies_only_preexisting_issued_classes_and_isolates_teacher_fields(self):
        self.revise({"stem":"请从图中判断斜边。","rubric":"组内专用评分说明"})
        second = self.issue("八年级二班")
        desk = self.proofs.desk(self.head)
        self.assertEqual([(c["receipt"]["code"],c["pending"]) for c in desk["classes"]],[(self.code,True),(second,False)])
        old = self.issues.find(self.code,"student")[1]
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = list(pool.map(lambda _:self.publish(),range(2)))
        self.assertEqual({created for _,created in calls},{True,False})
        self.assertEqual(calls[0][0],calls[1][0])
        student = text_of(self.proofs.document(self.code,"1","student"))
        teacher = text_of(self.proofs.document(self.code,"1","teacher"))
        self.assertIn("请从图中判断斜边。",student)
        self.assertIn(self.code,student)
        self.assertNotIn("组内专用评分说明",student)
        self.assertNotIn("教师私有校订备注",student)
        self.assertIn("组内专用评分说明",teacher)
        self.assertEqual(self.issues.find(self.code,"student")[1],old)
        with self.assertRaises(ValueError):
            self.proofs.publish(self.root,{"code":second,"target":self.head})

    def test_private_only_then_cumulative_restoration_and_handover(self):
        self.revise({"rubric":"仅教师评分变更"})
        first,_ = self.publish()
        self.assertFalse(first["student"])
        with self.assertRaises(KeyError): self.proofs.document(self.code,"1","student")
        self.revise({"stem":"订正过的题干","rubric":"仅教师评分变更"})
        self.publish()
        student = self.proofs.document(self.code,"2","student")
        self.assertIn("订正过的题干",text_of(student))
        self.revise({})
        third,_ = self.publish()
        self.assertTrue(third["student"])
        text=text_of(self.proofs.document(self.code,"3","student"))
        self.assertIn("恢复原卷",text)
        self.assertIn(self.initial["stem"],text)
        with self.assertRaises(Conflict): self.proofs.hand_over(self.code,"2")
        self.assertEqual(self.proofs.hand_over(self.code,"3"),self.proofs.hand_over(self.code,"3"))
        reopened=SchoolProofs(self.store)
        self.assertEqual(reopened.document(self.code,"2","student"),student)
        found=reopened.desk(self.root,self.code)["classes"][0]
        self.assertFalse(found["pending"])
        self.assertIsNotNone(found["notices"][0]["handed_at"])

    def test_title_only_and_reverted_unsent_change_do_not_create_false_impact(self):
        self.revise({"stem":"中间试改，未对外签发"})
        self.revise({})
        self.revise()
        self.assertFalse(self.proofs.desk(self.root,self.code)["classes"][0]["pending"])
        with self.assertRaises(ValueError): self.publish()

    def test_stale_preview_cross_family_and_partial_generation(self):
        self.revise({"stem":"有变化"})
        old=self.head
        self.revise({"stem":"再次变化"})
        with self.assertRaises(Conflict):
            self.proofs.publish(self.root,{"code":self.code,"target":old})
        unrelated,_=self.papers.create({"stage":"high","grade":12,"subject":"english","seed":23})
        with self.assertRaises(KeyError): self.proofs.desk(unrelated["id"],self.code)
        with patch("school_proofs.notice_word",side_effect=[b"student",RuntimeError("模拟失败")]):
            with self.assertRaises(RuntimeError): self.publish()
        self.assertEqual(self.proofs.desk(self.root,self.code)["classes"][0]["notices"],[])


    def test_pending_student_correction_survives_teacher_only_supersession(self):
        self.revise({"stem":"题面有改动"})
        self.publish()
        self.revise({"stem":"题面有改动","rubric":"教师修订 I"})
        second,_=self.publish()
        self.assertTrue(second["student"])
        self.assertIn("题面有改动",text_of(self.proofs.document(self.code,"2","student")))
        self.proofs.hand_over(self.code,"2")
        self.revise({"stem":"题面有改动","rubric":"教师修订 II"})
        third,_=self.publish()
        self.assertFalse(third["student"])
