import tempfile
import unittest
from pathlib import Path

from assessments import Assessments
from practice import Practice
from store import Conflict, Store


class PracticeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite3"
        self.store = Store(self.path)
        self.assessments = Assessments(self.store)
        for q in self.store.questions():
            if q["status"] == "draft":
                q = self.store.change(q["id"], {"version":q["version"], "status":"review"}, "transition")
            if q["status"] == "review":
                self.store.change(q["id"], {"version":q["version"], "status":"banked", "ack_duplicate":True}, "transition")
        self.blueprint = self.assessments.save_blueprint({
            "title":"练习与计分", "material_id":"demo-algorithms", "duration":25,
            "sections":[{"title":kind,"count":1,"points":10,"type":kind}
                        for kind in ("single","multiple","judge","brief")],
        })
        preview = self.assessments.preview(self.blueprint)
        self.paper = self.assessments.create_paper({"blueprint_id":self.blueprint["id"],"blueprint_version":1,
                                                    "preview_token":preview["preview_token"]})
        self.practice = Practice(self.store, self.assessments)

    def attempt(self, alias="A-1", version=1):
        entry = self.practice.create({"paper_id":self.paper["id"],"paper_version":version,"alias":alias})
        return entry["id"], entry["credential"]

    def fill(self, key, token, include_brief=True, incomplete_multiple=False):
        teacher = self.practice.teacher_attempt(key)
        revision = teacher["revision"]
        for item in teacher["items"]:
            value = item["answer"]
            if item["type"] == "brief":
                if not include_brief:
                    continue
                value = "一份由教师批阅的中文作答。"
            if item["type"] == "multiple":
                value = value[:1] if incomplete_multiple else list(reversed(value))
            preview = self.practice.save(token, {"item_id":item["id"],"response":value,"revision":revision})
            revision = preview["revision"]
        return revision

    def test_scoring_lifecycle_and_student_allow_list(self):
        key, token = self.attempt()
        snapshot = self.practice.student_attempt(token)
        self.assertEqual(set(snapshot["items"][0]), {"id","stem","type","options","section","points"})
        self.assertNotIn("marks",snapshot)
        with self.store.db() as con:
            self.assertNotEqual(con.execute("SELECT token_hash FROM practice_attempts").fetchone()[0],token)
        rev = self.fill(key,token, incomplete_multiple=True)
        submitted = self.practice.submit(token,{"revision":rev})
        self.assertIsNone(submitted["result"])
        self.assertNotIn("marks",submitted)
        self.assertEqual(self.practice.submit(token,{"revision":rev}),submitted)
        teacher = self.practice.teacher_attempt(key)
        self.assertEqual(teacher["result"],{"graded":3,"pending":1,"points":20})
        self.assertEqual([e["action"] for e in teacher["history"]].count("submitted"),1)
        with self.assertRaises(Conflict):
            self.practice.teacher_action(key,"release",{"revision":teacher["revision"]})
        marked = self.practice.teacher_action(key,"mark",{"revision":teacher["revision"],"item_id":"4","points":7,"feedback":"请补充一个反例。"})
        with self.assertRaises(Conflict):
            self.practice.teacher_action(key,"mark",{"revision":teacher["revision"],"item_id":"4","points":8})
        self.assertNotIn("marks",self.practice.student_attempt(token))
        released = self.practice.teacher_action(key,"release",{"revision":marked["revision"]})
        result = self.practice.student_attempt(token)
        self.assertEqual(result["result"]["points"],27)
        self.assertEqual(result["marks"]["4"]["feedback"],"请补充一个反例。")
        self.assertNotIn("answer",result["items"][0])
        self.assertNotIn("quote",result["items"][0])
        with self.assertRaises(Conflict):
            self.practice.teacher_action(key,"mark",{"revision":released["revision"],"item_id":"4","points":0})
        opened = self.practice.teacher_action(key,"reopen",{"revision":released["revision"],"reason":"对照同一评分口径"})
        self.assertNotIn("marks",self.practice.student_attempt(token))
        updated = self.practice.teacher_action(key,"mark",{"revision":opened["revision"],"item_id":"4","points":0})
        self.assertEqual(updated["history"][0]["body"]["previous_points"],7)

    def test_validation_conflicts_blank_and_alias_uniqueness(self):
        key, token = self.attempt()
        with self.assertRaises(Conflict):
            self.attempt("a-1")
        with self.assertRaises(KeyError):
            self.practice.student_attempt("A"*43)
        for invalid in ([True], [1,1], [-1], [12], "1"):
            with self.assertRaises(ValueError):
                self.practice.save(token,{"revision":1,"item_id":"2","response":invalid})
        stored = self.practice.save(token,{"revision":1,"item_id":"2","response":[2,0]})
        self.assertEqual(stored["answers"]["2"],[0,2])
        with self.assertRaises(Conflict):
            self.practice.save(token,{"revision":1,"item_id":"2","response":[]})
        with self.assertRaisesRegex(ValueError,"未作答"):
            self.practice.submit(token,{"revision":stored["revision"],"confirm_blanks":"true"})
        self.practice.submit(token,{"revision":stored["revision"],"confirm_blanks":True})
        marked = self.practice.teacher_attempt(key)
        self.assertEqual(marked["marks"]["4"],{"points":0,"method":"blank"})
        with self.assertRaises(ValueError):
            self.practice.teacher_action(key,"mark",{"revision":marked["revision"],"item_id":"4","points":4})

    def test_report_denominators_and_frozen_version_isolation(self):
        draft, _ = self.attempt("草稿")
        pending, token = self.attempt("待批")
        self.practice.submit(token,{"revision":self.fill(pending,token)})
        blank, token2 = self.attempt("部分空白")
        self.practice.submit(token2,{"revision":self.fill(blank,token2,False),"confirm_blanks":True})
        revised = self.assessments.revise_paper(self.paper["id"],{"version":1,"seed":41})
        self.attempt("待批",version=revised["version"])
        v1 = self.practice.report(self.paper["id"],1)
        v2 = self.practice.report(self.paper["id"],2)
        self.assertEqual(v1["counts"],{"draft":1,"submitted":2,"released":0,"waiting":1})
        self.assertEqual(v2["counts"]["draft"],1)
        self.assertEqual(v2["metrics"][0]["score_mean"],None)
        self.assertEqual(v1["metrics"][3]["submitted"],2)
        self.assertEqual(v1["metrics"][3]["graded"],1)
        self.assertEqual(v1["metrics"][3]["score_mean"],0)
        self.assertEqual(v1["metrics"][1]["full_marks"],2)
        self.assertEqual(self.practice.teacher_attempt(draft)["paper"]["version"],1)

    def test_rotated_link_persists_and_expires_old_link(self):
        key, token = self.attempt()
        rotated = self.practice.teacher_action(key,"rotate",{"revision":1})
        reopened_store = Store(self.path)
        service = Practice(reopened_store,Assessments(reopened_store))
        with self.assertRaises(KeyError):
            service.student_attempt(token)
        self.assertEqual(service.student_attempt(rotated["credential"])["id"],key)
        self.assertNotIn("credential",service.teacher_attempt(key))


if __name__ == "__main__":
    unittest.main()
