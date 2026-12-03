from collections import Counter
from pathlib import Path
import tempfile
import unittest

from assessments import Assessments, match_blueprint, validate_strategy
from optimizer import evidence_features, optimize
from practice import Practice
from store import Conflict, Store


def group(title, count, kind="", chapter=""):
    return {"title": title, "count": count, "points": 5, "type": kind, "difficulty": "", "chapter_id": chapter}


def item(key, point, kind="single", chapter="c1", stem=None):
    return {"question_id": key, "question_version": 2, "stem": stem or key, "point_id": point,
            "type": kind, "difficulty": "hard", "chapter_id": chapter}


class OptimizerTests(unittest.TestCase):
    def test_cover_diverse_topics_and_preserve_tight_group(self):
        policy = validate_strategy({"preset":"coverage"})
        design = {"sections":[group("unrestricted",2),group("required judge",1,"judge")]}
        pool = [item("onlyjudge","p1","judge"),item("seen","p1"),item("new2","p2"),item("new3","p3")]
        history = Counter({"seen":9}), {}
        for seed in range(8):
            baseline = match_blueprint(design,pool,seed)
            optimized = optimize(design,pool,seed,policy,history,baseline)
            selected = optimized["optimization"]["selected"]
            self.assertEqual(optimized["assigned"],3)
            self.assertEqual(optimized["sections"][1]["items"][0]["question_id"],"onlyjudge")
            self.assertEqual(selected["point_ids"],["p1","p2","p3"])
            self.assertEqual(selected["reused"],0)
            self.assertLessEqual(selected["objective"],optimized["optimization"]["baseline"]["objective"])
            repeated = optimize(design,list(reversed(pool)),seed,policy,history,baseline)
            self.assertEqual(optimized,repeated)

    def test_duplicate_variants_keep_group_eligibility_without_extra_cover_credit(self):
        pool = [item("q1","p1","single",stem="same-stem"),item("q2","p2","judge",stem="same-stem"),
                item("q3","p3","single")]
        design = {"sections":[group("first",1,"single"),group("required",1,"judge"),group("short",1,"brief")]}
        baseline = match_blueprint(design,pool,9)
        result = optimize(design,pool,9,validate_strategy({}),(Counter(),{}),baseline)
        self.assertEqual(result["assigned"],2)
        self.assertFalse(result["ready"])
        self.assertEqual([entry["shortage"] for entry in result["sections"]],[0,0,1])
        self.assertEqual(result["sections"][1]["items"][0]["question_id"],"q2")
        self.assertEqual(result["optimization"]["selected"]["knowledge"],1)
        self.assertEqual(result["optimization"]["reasons"]["q2"]["coverage"],"ambiguous")
        self.assertEqual(result["optimization"]["constraint_witnesses"],[
            {"groups":["short"],"demand":1,"candidates":0,"minimum_missing":1}])

    def test_shared_candidate_shortage_certifies_joint_demand(self):
        plan = {"sections":[group("first",1,"single"),group("second",1,"single")]}
        pool = [item("only","p")]
        base = match_blueprint(plan,pool,19)
        result = optimize(plan,pool,19,validate_strategy({}),(Counter(),{}),base)
        self.assertEqual(result["optimization"]["constraint_witnesses"],[
            {"groups":["first","second"],"demand":2,"candidates":1,"minimum_missing":1}])

    def test_teacher_prior_exact_version_threshold_and_blank_rule(self):
        q = item("q","p")
        few = evidence_features(q,1,{("q",2):(7,7)},600)
        other_version = evidence_features(q,1,{("q",1):(20,20)},600)
        enough = evidence_features(q,1,{("q",2):(8,8)},600)
        self.assertEqual((few["basis"],few["expected_ease_pct"]),("tag",40))
        self.assertEqual(other_version["samples"],0)
        self.assertEqual((enough["basis"],enough["expected_ease_pct"]),("smoothed",70))
        short = evidence_features({**q,"type":"brief"},0,{("q",2):(8,8)},600)
        self.assertEqual((short["basis"],short["samples"]),("tag",0))
        for value in ({"preset":[]},{"target_ease":True},{"excluded_question_ids":[None]},{"avoid":{"paper_id":"q","version":0}}):
            with self.assertRaises(ValueError):
                validate_strategy(value)


class PolicyIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = Store(Path(temp.name) / "workspace.db")
        self.service = Assessments(store)
        self.practice = Practice(store,self.service)
        self.plan = {"title":"研习与测验","material_id":"demo-algorithms","duration":25,
                     "sections":[group("客观先验",1,"single")]}
        self.blueprint = self.service.save_blueprint(self.plan)

    def freeze(self, preview, **extra):
        return self.service.create_paper({"blueprint_id": self.blueprint["id"],"blueprint_version":1,
                                          "preview_token":preview["preview_token"], **extra})

    def test_avoid_and_allocation_scope_and_stale_history(self):
        classic = self.service.preview(self.blueprint)
        chosen = classic["sections"][0]["items"][0]
        original = self.freeze(classic)
        strategy = {"preset":"fit","target_ease":70}
        before = self.service.preview({**self.blueprint,"strategy":strategy})
        self.assertEqual(before["optimization"]["reasons"][chosen["question_id"]]["exposure"],1)
        for serial in range(8):
            opening = self.practice.create({"paper_id":original["id"],"paper_version":1,"alias":str(serial)})
            credential = opening["credential"]
            update = self.practice.save(credential,{"revision":1,"item_id":"1","response":chosen["answer"]})
            self.practice.submit(credential,{"revision":update["revision"]})
        with self.assertRaises(Conflict):
            self.freeze(before,strategy=strategy)
        after = self.service.preview({**self.blueprint,"strategy":strategy})
        fitted = self.freeze(after,strategy=strategy)
        self.assertNotIn("optimization",original["snapshot"])
        self.assertEqual(fitted["snapshot"]["optimization"]["selected"]["history_supported"],1)
        self.assertEqual(fitted["snapshot"]["optimization"]["reasons"][chosen["question_id"]]["samples"],8)
        self.assertEqual(self.service.paper(fitted["id"],1)["snapshot"],fitted["snapshot"])
        avoided = self.service.preview({**self.blueprint,"strategy":{"avoid":{"paper_id":original["id"],"version":1}}})
        self.assertEqual((avoided["assigned"],avoided["optimization"]["excluded_hard"]),(0,1))
        manual = self.service.preview({**self.blueprint,"strategy":{"excluded_question_ids":[chosen["question_id"]]}})
        self.assertFalse(manual["ready"])
        self.assertEqual(manual["optimization"]["excluded_hard"],1)


if __name__ == "__main__":
    unittest.main()
