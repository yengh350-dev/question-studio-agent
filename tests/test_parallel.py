from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from assessments import Assessments, match_blueprint
from exports import paper_markdown
from optimizer import fingerprint
from parallel import solve_pair
from practice import Practice
from store import Conflict, Store


def group(name, count, kind="", points=5):
    return {"title":name,"count":count,"points":points,"type":kind,"difficulty":"","chapter_id":""}


def item(key, kind, ease, stem=None):
    return {"question_id":key,"question_version":1,"type":kind,"difficulty":ease,"chapter_id":"chapter",
            "stem":stem or key,"point_id":key}


class JointSolveTests(unittest.TestCase):
    def solve(self, sections, questions, budget=0, seed=17):
        bp = {"sections":sections,"question_count":sum(g["count"] for g in sections),
              "total_points":sum(g["count"]*g["points"] for g in sections)}
        first = match_blueprint(bp,questions,seed)
        return solve_pair(bp,questions,seed,budget,{"preset":"balanced","target_ease":60},(Counter(),{}),first)

    def test_joint_fill_resolves_sequential_trap(self):
        plan = [group("通用",1),group("判断",1,"judge")]
        bank = [item("s1","single","easy"),item("s2","single","hard"),item("j1","judge","easy"),item("j2","judge","hard")]
        case = next(reply for seed in range(40) if (reply := self.solve(plan,bank,seed=seed))["baseline"]["second"] == 1)
        self.assertEqual(case["filled"],4)
        self.assertEqual(case["overlap"],0)
        self.assertEqual(case["balance"]["after_gap"],0)
        self.assertLessEqual(case["balance"]["after_gap"],case["balance"]["before_gap"])
        self.assertEqual([[entry["assigned"] for entry in form] for form in case["forms"]],[[1,1],[1,1]])
        self.assertTrue(all(v["coverage"]==2 for v in case["stats"]))

    def test_overlap_is_hard_and_fewest_shared_stems_selected(self):
        groups = [group("选择",2,"single")]
        bank = [item("one","single","easy"),item("two","single","medium"),item("three","single","hard"),
                item("alternate","single","hard",stem="one")]
        none = self.solve(groups,bank)
        allowed = self.solve(groups,bank,budget=2)
        self.assertEqual((none["filled"],none["overlap"]),(3,0))
        self.assertIsNone(none["balance"])
        self.assertEqual((allowed["filled"],allowed["overlap"]),(4,1))
        self.assertTrue(all(len({fingerprint(q) for q in form[0]["items"]})==2 for form in allowed["forms"]))
        self.assertEqual(allowed,self.solve(groups,list(reversed(bank)),budget=2))

    def test_single_stem_cannot_fill_two_groups_in_same_form(self):
        bank = [item("primary","single","medium",stem="重复题"),
                item("alternate","judge","hard",stem="重复题。")]
        result = self.solve([group("单选",1,"single"),group("判断",1,"judge")],bank,budget=2)
        self.assertEqual((result["filled"],result["overlap"]),(2,1))
        self.assertEqual(sorted(sum(x["assigned"] for x in form) for form in result["forms"]),[1,1])


class ParallelStorageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/"parallel.db"
        self.store = Store(self.db)
        self.service = Assessments(self.store)
        self.plan = self.service.save_blueprint({"title":"基础平行卷","duration":20,"material_id":"demo-algorithms",
                                                  "sections":[group("环节",1,"single")]})
        self.request = {"blueprint_id":self.plan["id"],"blueprint_version":1,"max_overlap":1}

    def test_freeze_is_atomic_reopenable_and_idempotent(self):
        preview = self.service.pair_preview(self.request)
        self.assertTrue(preview["ready"])
        self.assertEqual(preview["overlap"],1)
        self.assertNotIn("answer",preview["forms"][0][0]["items"][0])
        request = {**self.request,"preview_token":preview["preview_token"]}
        real = self.service._insert_paper

        def fail_b(con,key,title,snapshot,stamp):
            if title.endswith("B卷"):
                raise RuntimeError("forced failure")
            return real(con,key,title,snapshot,stamp)

        with patch.object(self.service,"_insert_paper",side_effect=fail_b), self.assertRaisesRegex(RuntimeError,"forced"):
            self.service.freeze_pair(request)
        self.assertEqual(self.service.papers(),[])
        self.assertEqual(self.service.pairs(),[])
        pair = self.service.freeze_pair(request)
        self.assertEqual(len(self.service.papers()),2)
        self.assertEqual(self.service.freeze_pair(request)["id"],pair["id"])
        self.service.save_blueprint({**self.plan,"title":"新版蓝图","version":1},self.plan["id"])
        reopened = Assessments(Store(self.db))
        self.assertEqual(reopened.freeze_pair(request),pair)
        self.assertEqual(reopened.pair(pair["id"]),pair)
        for member in pair["papers"]:
            actual = reopened.paper(member["id"],1)
            self.assertEqual(actual["snapshot"]["parallel"]["id"],pair["id"])
            self.assertNotIn("参考答案",paper_markdown(actual,False).decode())
        practice = Practice(self.store,reopened)
        first = pair["papers"][0]
        attempt = practice.create({"paper_id":first["id"],"paper_version":1,"alias":"考生 A"})
        self.assertNotIn("answer",practice.student_attempt(attempt["credential"])["items"][0])

    def test_stale_and_insufficient_pair_cannot_leave_one_form(self):
        incomplete = {**self.request,"max_overlap":0}
        attempted = self.service.pair_preview(incomplete)
        self.assertFalse(attempted["ready"])
        with self.assertRaisesRegex(ValueError,"合计缺"):
            self.service.freeze_pair({**incomplete,"preview_token":attempted["preview_token"]})
        preview = self.service.pair_preview(self.request)
        q = self.store.questions(status="banked")[0]
        self.store.change(q["id"],{"version":q["version"],"status":"draft"},"transition")
        with self.assertRaises(Conflict):
            self.service.freeze_pair({**self.request,"preview_token":preview["preview_token"]})
        self.assertEqual(self.service.papers(),[])


if __name__ == "__main__":
    unittest.main()
