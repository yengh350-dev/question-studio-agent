import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assessments import Assessments
from exam_sessions import ExamSessions
from practice import Practice
from quality import ExamQuality
from rescoring import ExamRescoring, agent_summary, checked_policy, compare, export_csv
from store import Conflict, Store
from tools.demo_exam_quality import START
from tools.demo_exam_rescoring import example


def case(response, score, *, state="submitted", complete=True):
    return {"answers":{"1":response},"scores":{"1":{"points":score},"2":{"points":5}},
            "state":state,"complete":complete}


class RescoreTests(unittest.TestCase):
    def test_exact_set_and_blank_policy(self):
        item = {"slot":1,"points":3,"answer":[0,1],"type":"multiple","options":["甲","乙","丙","丁"]}
        policy, answer = checked_policy({"policy":"accept_alternate","answer":[2,0]},item)
        cases = [case([1,0],3,state="released"),case([2,0],0),case([0,1,2],0),
                 case([],0,complete=False),case([0],0)]
        alternate = compare(item,policy,answer,cases)
        self.assertEqual((alternate["all"]["raises"],alternate["all"]["lowers"],alternate["all"]["unchanged"]),(1,0,4))
        self.assertEqual(alternate["pending"]["n"],1)
        self.assertEqual(alternate["complete"]["mean_before"],5.75)
        self.assertEqual(alternate["complete"]["mean_after"],6.5)
        self.assertEqual(compare(item,"replace",answer,cases)["released"]["lowers"],1)
        self.assertEqual(compare(item,"full_credit",[],cases)["pending"]["raises"],1)
        for invalid in ([0,0],[0,1],[5],[True],[]):
            with self.assertRaises(ValueError):
                checked_policy({"policy":"replace","answer":invalid},item)

    def test_idempotent_record_and_atomic_supersession(self):
        with TemporaryDirectory() as temp:
            database = Path(temp)/"cohort.db"
            initial = example(database)
            store = Store(database)
            assessment = Assessments(store)
            practice = Practice(store,assessment)
            exams = ExamSessions(store,assessment,practice,clock=lambda:START+2050)
            quality = ExamQuality(exams)
            service = ExamRescoring(quality)
            session, item = initial["report"]["session"]["id"], initial["report"]["item"]
            true_seats = exams.report(session)["seats"]
            rule = {"slot":item["slot"],"policy":"replace","answer":initial["report"]["rule"]["answer"]}
            preview = service.preview(session,rule)
            self.assertEqual(preview["impact"]["all"]["n"],34)
            self.assertEqual(preview["impact"]["released"]["n"],8)
            original_sample = {"request_id":"objective-test-request-1","reason":"核对初始分水位"}
            with self.assertRaises(Conflict):
                service.create(session,{**rule,**original_sample,"seal":initial["report"]["seal"]})
            first = service.create(session,{**rule,**original_sample,"seal":preview["seal"]})
            self.assertEqual(service.create(session,{**rule,**original_sample,"seal":preview["seal"]})["id"],first["id"])
            with self.assertRaises(Conflict):
                service.decide(session,first["id"],{"decision":"adopt","revision":1,"replaces":None,"note":"遗漏前任"})
            with self.assertRaises(Conflict):
                service.seat_ledger(session,first["id"])
            prior = service.detail(session,initial["id"])
            self.assertEqual(prior["status"],"adopted")
            accepted = service.decide(session,first["id"],{"decision":"adopt","revision":1,"replaces":prior["id"],"note":"采用校正口径"})
            self.assertEqual((accepted["edition"],accepted["revision"],accepted["status"]),(2,2,"adopted"))
            replaced = service.detail(session,prior["id"])
            self.assertEqual(replaced["status"],"superseded")
            self.assertEqual(replaced["report"],prior["report"])
            self.assertEqual(replaced["events"][0]["related_proposal"],first["id"])
            with self.assertRaises(Conflict):
                service.seat_ledger(session,prior["id"])
            self.assertEqual(exams.report(session)["seats"],true_seats)
            self.assertNotIn("合成席",export_csv(accepted).decode("utf-8-sig"))
            self.assertNotIn("合成席",json.dumps(agent_summary(accepted),ensure_ascii=False))
            flagged = next(row for row in true_seats if row["state"]=="released")
            with store.db() as con:
                con.execute("UPDATE practice_attempts SET alias=? WHERE id=?",("＝2+2",flagged["id"]))
            sheet = service.seat_ledger(session,first["id"]).decode("utf-8-sig").splitlines()
            self.assertIn("原发布成绩以场次记录为准",sheet[0])
            table = list(csv.DictReader(io.StringIO("\n".join(sheet[1:]))))
            self.assertEqual(len(table),34)
            self.assertEqual(sum(row["原成绩已发布"]=="是" for row in table),8)
            self.assertEqual(sum(not row["原卷面总分"] for row in table),4)
            sanitized = next(row for row in table if row["考生代号"]=="'＝2+2")
            self.assertEqual(sanitized["原成绩已发布"],"是")
            for row in table:
                self.assertEqual(int(row["备选题分"])-int(row["原题分"]),int(row["分差"]))
                if row["原卷面总分"]:
                    self.assertEqual(int(row["备选卷面总分"])-int(row["原卷面总分"]),int(row["分差"]))
            self.assertNotIn("答案",sheet[1])

            fresh = service.create(session,{**rule,"request_id":"objective-test-request-2","reason":"留存待复核", "seal":preview["seal"]})
            waiting = next(row for row in true_seats if row["result"] and row["result"]["pending"]>0)
            packet = practice.teacher_attempt(waiting["id"])
            slot = next(entry["id"] for entry in packet["items"] if entry["id"] not in packet["marks"])
            practice.teacher_action(waiting["id"],"mark",{"revision":packet["revision"],"item_id":slot,"points":6})
            with self.assertRaises(Conflict):
                service.seat_ledger(session,first["id"])
            with self.assertRaises(Conflict):
                service.decide(session,fresh["id"],{"decision":"adopt","revision":1,"replaces":accepted["id"],"note":"来源已变化"})
            declined = service.decide(session,fresh["id"],{"decision":"decline","revision":1,"replaces":None,"note":"待当前数据重新试算"})
            self.assertFalse(declined["current_seal"])
            self.assertEqual(declined["status"],"declined")
            self.assertEqual(service.detail(session,accepted["id"])["report"],accepted["report"])
