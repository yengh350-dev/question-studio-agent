import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assessments import Assessments
from exam_sessions import ExamSessions
from practice import Practice
from quality import ExamQuality, agent_summary, analyze, export_csv, wilson
from store import Conflict, Store
from tools.demo_exam_quality import create_demo


def case(marks, answers=None):
    return {"scores":{str(i):{"points":points} for i,points in enumerate(marks,1) if points is not None},
            "answers":answers or {}}


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.items = [
            {"id":"1","type":"single","points":1,"answer":[0],"options":["a","b"]},
            {"id":"2","type":"multiple","points":2,"answer":[0,1],"options":["a","b","c"]},
            {"id":"3","type":"brief","points":5,"answer":"原文","options":[]},
        ]

    def test_weighted_complete_rows_and_wilson_limit(self):
        cases = [case([1,2,3],{"1":[0],"2":[0,1],"3":"答"}) for _ in range(10)]
        cases += [case([0,0,0]) for _ in range(10)]
        cases.append(case([1,0,None],{"1":[0],"3":"待批答"}))
        data = analyze(self.items,cases)
        self.assertEqual((data["finished_n"],data["complete_n"]),(21,20))
        self.assertEqual(data["alpha"],{"n":20,"reason":None,"value":0.916667})
        self.assertEqual(data["items"][0]["item_rest"],{"n":20,"reason":None,"value":1.0})
        second = data["items"][1]
        self.assertEqual(second["n_blank"],11)
        self.assertEqual(second["full_credit"],{"successes":10,"n":21,"rate":round(10/21,6),
                                                "interval":wilson(10,21),"reason":None})
        self.assertEqual(second["options"][1]["n"],10)
        self.assertEqual(second["options"][1]["rate"],1.0)
        brief = data["items"][2]
        self.assertEqual((brief["n_blank"],brief["n_pending"],brief["n_graded"]),(10,1,20))
        self.assertEqual(brief["full_credit"]["reason"],"partial_credit")
        self.assertEqual(wilson(10,20),{"lower":0.299298,"upper":0.700702})

    def test_distinct_suppressions_and_inverse_signal(self):
        few = analyze(self.items,[case([1,0,0])]*4)
        self.assertIsNone(few["items"][0]["score_rate"])
        self.assertEqual(few["alpha"]["reason"],"small_n")
        constant = analyze(self.items,[case([1,2,3])]*20)
        self.assertEqual(constant["alpha"]["reason"],"no_total_variance")
        self.assertEqual(constant["items"][0]["item_rest"]["reason"],"no_item_variance")
        inverted = analyze(self.items,[case([1,0,0])]*10+[case([0,2,3])]*10)
        self.assertEqual(inverted["items"][0]["flags"][0]["code"],"inverse")
        self.assertLess(inverted["alpha"]["value"],1.0)

    def test_snapshot_aggregate_and_demo_never_overwrites(self):
        with TemporaryDirectory() as directory:
            target = Path(directory)/"cohort.sqlite3"
            created = create_demo(target)
            with self.assertRaises(FileExistsError):
                create_demo(target)
            store = Store(target)
            assessments = Assessments(store)
            practice = Practice(store,assessments)
            quality = ExamQuality(ExamSessions(store,assessments,practice))
            session = created["session"]["id"]
            report = quality.report(session)
            self.assertEqual((report["finished_n"],report["complete_n"],report["cohort"]["absent"]),(34,30,2))
            previous = quality.report(session,report["snapshots"][0]["id"])
            self.assertEqual((previous["complete_n"],previous["alpha"]["reason"]),(3,"small_n"))
            with self.assertRaises(Conflict):
                quality.freeze(session,previous["digest"])
            saved = quality.freeze(session,report["digest"])
            key = saved["snapshot"]["id"]
            self.assertEqual(quality.freeze(session,report["digest"])["snapshot"]["id"],key)
            packet = agent_summary(saved)
            self.assertEqual(set(packet),{"items","reliability","schema","submitted"})
            self.assertEqual(set(packet["items"][0]),{"slot","scored_n","mean_fraction","full_n","rest_n","rest_r"})
            self.assertNotIn("合成席-",json.dumps(packet,ensure_ascii=False))
            self.assertNotIn("合成席-",export_csv(saved).decode("utf-8-sig"))
            with store.db() as con:
                body = json.loads(con.execute("SELECT body FROM quality_snapshots WHERE id=?",(key,)).fetchone()[0])
                body["complete_n"] = 31
                con.execute("UPDATE quality_snapshots SET body=? WHERE id=?",(json.dumps(body),key))
            with self.assertRaises(Conflict):
                quality.report(session,key)
