import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from assessments import Assessments
from exam_sessions import ExamSessions, iso
from practice import Practice
from store import Conflict, Store


class ExamSessionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "sessions.sqlite3")
        self.assessments = Assessments(self.store)
        for question in self.store.questions():
            if question["status"] == "draft":
                question = self.store.change(question["id"], {"version":question["version"],"status":"review"},"transition")
            if question["status"] == "review":
                self.store.change(question["id"],{"version":question["version"],"status":"banked","ack_duplicate":True},"transition")
        blueprint = self.assessments.save_blueprint({
            "title":"阶段测验","material_id":"demo-algorithms","duration":30,
            "sections":[{"title":"单选","count":1,"points":8,"type":"single"},
                        {"title":"简答","count":1,"points":12,"type":"brief"}],
        })
        preview = self.assessments.preview(blueprint)
        self.paper = self.assessments.create_paper({"blueprint_id":blueprint["id"],"blueprint_version":1,
                                                  "preview_token":preview["preview_token"]})
        self.practice = Practice(self.store,self.assessments)
        self.clock = int(datetime(2028,3,1,tzinfo=timezone.utc).timestamp())
        self.initial = self.clock
        self.exams = ExamSessions(self.store,self.assessments,self.practice,clock=lambda:self.clock)
        self.payload = {"request_id":"exam-session-001","paper_id":self.paper["id"],"paper_version":1,"title":"第一场",
                        "opens_at":iso(self.initial+20),"closes_at":iso(self.initial+130),
                        "duration_minutes":1,"aliases":["甲-01","＠甲-02","甲-03"]}

    def test_window_receipt_and_cutoff_commits_before_conflict(self):
        session = self.exams.create(self.payload)
        first, second, absent = session["invitations"]
        waiting = self.practice.student_attempt(first["credential"])
        self.assertEqual(waiting["exam"]["phase"],"waiting")
        self.assertEqual(waiting["items"],[])
        self.assertIsNone(waiting["result"])
        with self.assertRaises(Conflict):
            self.exams.start(first["credential"],{"revision":1})
        self.clock += 20
        self.assertEqual(self.practice.student_attempt(first["credential"])["items"],[])
        started = self.exams.start(first["credential"],{"revision":1})
        self.assertEqual(started["exam"]["phase"],"running")
        self.assertEqual(started["exam"]["deadline"],iso(self.initial+80))
        self.assertEqual(set(started["items"][0]),{"id","stem","type","options","section","points"})
        self.clock = self.initial+79
        saved = self.practice.save(first["credential"],{"revision":started["revision"],"item_id":"1","response":[0]})
        self.assertEqual(self.exams.start(first["credential"],{"revision":1})["exam"],saved["exam"])
        self.clock = self.initial+80
        capped = self.exams.start(second["credential"],{"revision":1})
        self.assertEqual(capped["exam"]["deadline"],self.payload["closes_at"])
        with self.assertRaises(Conflict):
            self.practice.save(first["credential"],{"revision":saved["revision"],"item_id":"1","response":[1]})
        with self.store.db() as con:
            persisted = self.practice._row(con,first["id"])
            events = [tuple(row) for row in con.execute(
                "SELECT action,created FROM practice_events WHERE attempt_id=? ORDER BY id",(first["id"],))]
        self.assertEqual(persisted["state"],"submitted")
        self.assertEqual(persisted["answers"],'{"1":[0]}')
        self.assertEqual(persisted["submitted"],iso(self.initial+80))
        self.assertEqual(events[-2:],[("started",iso(self.initial+20)),("deadline",iso(self.initial+80))])
        self.clock = self.initial+130
        result = self.exams.report(session["id"])
        self.assertEqual(result["counts"]["submitted"],2)
        self.assertEqual(result["counts"]["absent"],1)
        self.assertEqual(self.practice.student_attempt(absent["credential"])["items"],[])
        with self.assertRaises(Conflict):
            self.exams.start(absent["credential"],{"revision":1})

    def test_replay_scoped_reports_and_selected_release(self):
        session = self.exams.create(self.payload)
        repeat = self.exams.create(self.payload)
        self.assertEqual(repeat["id"],session["id"])
        self.assertFalse(repeat["created"])
        self.assertEqual(repeat["invitations"],[])
        with self.assertRaises(Conflict):
            self.exams.create({**self.payload,"title":"冲突创建"})
        legacy = self.practice.create({"paper_id":self.paper["id"],"paper_version":1,"alias":"甲-01"})
        other = self.exams.create({**self.payload,"request_id":"exam-session-002","title":"第二场"})
        self.clock += 20
        first = session["invitations"][0]
        began = self.exams.start(first["credential"],{"revision":1})
        saved = self.practice.save(first["credential"],{"revision":began["revision"],"item_id":"2","response":"需要人工复核。"})
        self.practice.submit(first["credential"],{"revision":saved["revision"],"confirm_blanks":True})
        self.assertIsNone(self.practice.student_attempt(first["credential"])["result"])
        current = self.practice.teacher_attempt(first["id"])
        marked = self.practice.teacher_action(first["id"],"mark",{"revision":current["revision"],"item_id":"2","points":8,"feedback":"补充证据。"})
        target = {"id":first["id"],"revision":marked["revision"]}
        with self.assertRaises(Conflict):
            self.exams.publish(session["id"],{"seats":[target]})
        self.clock = self.initial+130
        with self.assertRaises(ValueError):
            self.exams.publish(session["id"],{"seats":[target,{"id":other["seats"][0]["id"],"revision":1}]})
        self.assertIsNone(self.practice.student_attempt(first["credential"])["result"])
        self.exams.publish(session["id"],{"seats":[target]})
        scored = self.practice.student_attempt(first["credential"])
        self.assertEqual(scored["marks"]["2"]["feedback"],"补充证据。")
        self.assertEqual(scored["result"]["points"],8)
        self.assertNotIn("answer",scored["items"][0])
        self.assertEqual([row["id"] for row in self.practice.report(self.paper["id"],1)["attempts"]],[legacy["id"]])
        scoped = self.practice.report(self.paper["id"],1,session["id"])
        self.assertEqual([row["id"] for row in scoped["attempts"]],[first["id"]])
        self.assertEqual(scoped["metrics"][0]["submitted"],1)
        roster = self.exams.csv(session["id"]).decode("utf-8-sig")
        self.assertIn("'＠甲-02,缺考",roster)
        self.assertNotIn(first["credential"],roster)
        self.assertNotIn("补充证据",roster)

    def test_invalid_timezone_and_equivalent_aliases(self):
        with self.assertRaises(ValueError):
            self.exams.create({**self.payload,"opens_at":"2028-03-01T00:00:20+00:60"})
        with self.assertRaises(ValueError):
            self.exams.create({**self.payload,"aliases":["Ａ-01","a-01"]})
        self.assertEqual(self.exams.sessions()["items"],[])
