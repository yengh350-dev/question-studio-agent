from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assessments import Assessments
from engine import generate
from practice import Practice
from revisions import CandidateIndex, Editions, align, quote_spans
from store import Conflict, Store

PLAN = {"count":1,"chapter_ids":["c1"],"types":{"single":1},"difficulty":{"hard":1},"point_counts":{"c1-p1":1}}
ANCHOR = "扫描缓存不得超过 8 GB。"


class RevisionAlignmentTests(unittest.TestCase):
    @staticmethod
    def material(key,text,chapter="正式处理流程",title="数据与工程"):
        return {"id":key,"title":title,"chapters":[{"id":"c1","title":chapter,
                 "points":[{"id":"c1-p1","label":"缓存大小","locator":"第 8 行","quote":text}]}]}

    def match(self,old,new,question=None):
        q = question or generate(old,PLAN)[0]
        return align({**q,"id":"specimen","version":1,"status":"banked"},CandidateIndex(old),CandidateIndex(new))

    def test_whitespace_recovery_and_protected_numbers_units(self):
        old = self.material("source",ANCHOR)
        new = self.material("whitespace","扫描缓存不得超过   8 \tGB。")
        match = self.match(old,new)
        self.assertTrue(match["can_clone"])
        self.assertEqual(match["state"],"exact")
        fragment = match["candidates"][0]["spans"][0]
        self.assertEqual(fragment["text"],"扫描缓存不得超过   8 \tGB")
        changed = self.match(old,self.material("changed","扫描缓存不得超过 12 MB。"))
        self.assertFalse(changed["can_clone"])
        self.assertEqual(changed["state"],"edited")
        self.assertTrue({"number","unit"} <= set(changed["candidates"][0]["flags"]))
        self.assertEqual(quote_spans("⏱ 8 GB","上一项。⏱   8 GB。")[0],{"start":4,"end":12,"text":"⏱   8 GB"})

    def test_ambiguous_literal_and_revoked_heading_require_review(self):
        old = self.material("source",ANCHOR)
        duplicate = self.material("copy",ANCHOR+" "+ANCHOR)
        result = self.match(old,duplicate)
        self.assertEqual((result["state"],result["can_clone"]),("ambiguous",False))
        for heading,title in [("旧规存档（已经废止）","数据与工程"),("过时规范·禁止继续采纳","数据与工程"),
                              ("正式处理流程","数据与工程（废止版）")]:
            revised = self.material("changed",ANCHOR,chapter=heading,title=title)
            changed = self.match(old,revised)
            self.assertEqual((changed["state"],changed["can_clone"]),("edited",False))
            self.assertIn("scope",changed["candidates"][0]["flags"])

    def test_chapter_scope_and_hand_written_location_are_guarded(self):
        old = self.material("original",ANCHOR)
        moved = self.material("changed",ANCHOR,chapter="后续更新流程")
        question = generate(old,PLAN)[0]
        question["stem"] += " 在正式处理流程中答题。"
        guarded = self.match(old,moved,question)
        self.assertEqual(guarded["reason"],"manual_location")
        self.assertFalse(guarded["can_clone"])
        moved["chapters"][0]["points"][:0] = [
            {"id":"pre","label":"先读","locator":"第 4 行","quote":"以下各条仅适用于已经停用的测试环境。"},
            {"id":"neutral","label":"前言","locator":"第 6 行","quote":"本段介绍关于数字档案的基本背景知识。"},
        ]
        changed = self.match(old,moved)
        self.assertEqual((changed["state"],changed["can_clone"]),("edited",False))
        self.assertIn("scope",changed["candidates"][0]["flags"])


class RevisionWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name)/"edition.db"
        self.store = Store(self.db)
        self.assessments = Assessments(self.store)
        self.editions = Editions(self.store,self.assessments)
        self.report = self.editions.example()
        self.moved = next(row for row in self.report["items"] if row["state"]=="relocated")
        self.operation = {"question_id":self.moved["question_id"],"action":"clone",
                          "target_point":self.moved["candidates"][0]["id"],"expected_decision":0}

    def test_example_is_idempotent_and_frozen_learner_source_is_stable(self):
        self.assertEqual(self.report["counts"],{"exact":1,"relocated":1,"edited":2,"ambiguous":1,"missing":1})
        self.assertEqual(self.editions.example(),self.report)
        ref = self.report["paper_examples"][0]
        prior = self.assessments.paper(ref["id"],ref["version"])
        practice = Practice(self.store,self.assessments)
        access = practice.create({"paper_id":ref["id"],"paper_version":ref["version"],"alias":"维护演练"})
        student = practice.student_attempt(access["credential"])
        old = self.store.question(self.moved["question_id"])
        move = self.editions.decide(self.report["id"],self.operation)
        self.assertEqual(move,self.editions.decide(self.report["id"],self.operation))
        draft = self.store.question(move["new_question_id"])
        self.assertEqual((draft["status"],draft["material_id"]),("draft",self.report["new"]["id"]))
        self.assertEqual((draft["evidence"]["basis"],draft["evidence"]["checks"]),("rebound",[]))
        self.assertNotEqual(old["locator"],draft["locator"])
        self.assertIn(draft["locator"],draft["stem"])
        self.assertEqual(self.assessments.paper(ref["id"],ref["version"]),prior)
        self.assertEqual(practice.student_attempt(access["credential"]),student)
        self.assertEqual(self.store.question(old["id"]),old)
        self.assertEqual(self.editions.report(self.report["id"],state="relocated")["scope_digest"],self.report["scope_digest"])
        reopened = Editions(Store(self.db))
        self.assertEqual(reopened.decisions(self.report["id"],old["id"])["items"],[move])
        self.assertEqual(reopened.report(self.report["id"],state="missing")["matched"],1)

    def test_stale_world_and_manual_candidate_rules(self):
        changed = next(row for row in self.report["items"] if row["state"]=="edited")
        bad = {**self.operation,"question_id":changed["question_id"],"target_point":changed["candidates"][0]["id"]}
        with self.assertRaisesRegex(ValueError,"人工"):
            self.editions.decide(self.report["id"],bad)
        defer = {**bad,"action":"defer","note":"核对新版数量"}
        self.editions.decide(self.report["id"],defer)
        with self.assertRaises(Conflict):
            self.editions.decide(self.report["id"],defer)
        q = self.store.question(self.moved["question_id"])
        self.store.change(q["id"],{"version":q["version"],"status":"draft"},"transition")
        with self.assertRaises(Conflict):
            self.editions.decide(self.report["id"],self.operation)
        self.assertEqual(self.store.questions(material_id=self.report["new"]["id"]),[])


if __name__=="__main__":
    unittest.main()
