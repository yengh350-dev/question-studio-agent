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
from store import Conflict, Store


def part(binary, name):
    with ZipFile(BytesIO(binary)) as doc:
        return "".join(ET.fromstring(doc.read("word/"+name+".xml")).itertext())


class ClassIssueTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"school.sqlite3"
        store=Store(self.path)
        self.papers=SchoolPapers(store)
        self.issues=SchoolIssues(store)
        self.paper,_=self.papers.create({"stage":"high","grade":12,"subject":"english","seed":23})
        self.key=self.paper["id"]

    def request(self, label="高三（１）班", latest=None, historical=False):
        return {"class_label":label,"latest_id":latest or self.key,"allow_historical":historical}

    def revise(self):
        updated,_=self.papers.revise(self.key,{"request_id":"revise-before-issue","title":"修订卷",
                                               "edits":[],"note":"仅备课组可见"})
        return updated["id"]

    def test_printed_number_recovers_both_original_files_after_revision_and_restart(self):
        item,_=self.issues.register(self.key,self.request())
        code=item["code"]
        student=self.issues.find(code,"student")[1]
        teacher=self.issues.find(code,"teacher")[1]
        for doc in (student,teacher):
            self.assertIn(code,part(doc,"footer1"))
            self.assertIn("V1",part(doc,"footer1"))
            self.assertIn(item["class_label"],part(doc,"document"))
        self.assertIn("教师朗读稿",part(teacher,"document"))
        self.assertNotIn("教师朗读稿",part(student,"document"))
        self.assertNotIn("参考答案",part(student,"document"))
        teacher_view=self.papers.paper(self.key,"teacher")
        script=next(s["teacher_script"] for s in teacher_view["sections"] if s.get("teacher_script"))
        self.assertNotIn(script,part(student,"document"))
        new_key=self.revise()
        newer,_=self.issues.register(new_key,self.request(latest=new_key))
        self.assertNotEqual(newer["code"],code)
        self.assertIn("V2",part(self.issues.find(newer["code"],"student")[1],"footer1"))
        restored=SchoolIssues(Store(self.path))
        self.assertEqual(restored.find(code.lower()),item)
        self.assertEqual(restored.find(code,"teacher")[1],teacher)
        self.assertEqual(restored.find(code,"student")[1],student)

    def test_two_windows_register_once_and_retry_reuses_receipt(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda l:self.issues.register(self.key,self.request(l)),["高三（１）班","高三(1)班"]))
        self.assertEqual({created for _,created in results},{False,True})
        self.assertEqual(results[0][0],results[1][0])
        self.revise()
        found,created=self.issues.register(self.key,self.request())
        self.assertFalse(created)
        self.assertEqual(found,results[0][0])

    def test_old_revision_requires_informed_choice_and_stale_consent_fails(self):
        latest=self.revise()
        for head,allow in [(self.key,True),(latest,False)]:
            with self.assertRaises(Conflict):
                self.issues.register(self.key,self.request(latest=head,historical=allow))
        self.assertEqual(self.issues.desk(self.key)["items"],[])
        item,created=self.issues.register(self.key,self.request(latest=latest,historical=True))
        self.assertTrue(created)
        self.assertEqual((item["paper_id"],item["version"]),(self.key,1))

    def test_invalid_requests_and_partial_render_produce_no_receipt(self):
        for label in ["   ","b\n2","a"*51,"A\u202eBC"]:
            with self.assertRaises(ValueError): self.issues.register(self.key,self.request(label))
        with patch("school_issues.word_paper",side_effect=[b"student",ValueError("模拟生成失败")]):
            with self.assertRaises(ValueError): self.issues.register(self.key,self.request())
        self.assertEqual(self.issues.desk(self.key)["items"],[])
        with self.assertRaises(KeyError): self.issues.find("JF-FFFFFFFFFFFF")
        with self.assertRaises(ValueError): self.issues.find("invalid")
        with self.assertRaises(ValueError): self.issues.find("JF-FFFFFFFFFFFF","all")
