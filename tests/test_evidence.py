from collections import Counter
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assessments import Assessments
from engine import generate
from evidence import COMPARE, claims_for, material_index
from materials import parse
from store import Store

TEXT = """# 教材：档案复核
## 第一章
### 采样时间
⏱链路等待不得超过 4.5 秒。
### 概念
回收率是指有效样品占发放样品的比例。
### 冲突条件
若发现索引冲突，则暂停导出。
### 顺序
复核时依次执行：打开原件 → 核对编号 → 写入记录。
## 第二章
### 时间重申
⏱链路等待不得超过 4.5 秒。
### 课堂讨论
课堂应围绕不同档案类型深入讨论判断与复核难点。
"""


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "studio.db")
        self.doc = self.store.import_material("独立测试教材.md",TEXT.encode())
        self.first = self.doc["chapters"][0]["points"][0]["id"]
        self.second = self.doc["chapters"][1]["points"][0]["id"]

    def make(self, kind="single", level="hard", point=None, policy="strict", **extra):
        clause = {"point_counts": {point:1}} if point else {}
        return {"count":1,"chapter_ids":["c1","c2"],"types":{kind:1},"difficulty":{level:1},
                "evidence_policy":policy,**clause,**extra}

    def test_exact_unicode_spans_chapter_scope_and_duplicate_evidence(self):
        evidence = material_index(self.doc,point_id=self.first)
        proof = evidence["point"]["claims"][0]
        source = evidence["point"]["quote"]
        self.assertEqual(evidence["claim_count"],5)
        self.assertEqual(evidence["unique_claims"],4)
        self.assertEqual(proof["occurrences"],2)
        self.assertNotEqual(proof["id"],material_index(self.doc,point_id=self.second)["point"]["claims"][0]["id"])
        for part in proof["parts"]:
            self.assertEqual(source[part["start"]:part["end"]],part["text"])
        self.assertEqual(next(part for part in proof["parts"] if part["role"]=="boundary")["text"],"4.5")
        self.assertEqual(material_index(self.doc,state="passage")["total"],1)
        self.assertEqual(material_index(self.doc,offset=1,limit=1)["items"][0]["id"],"c1-p2")
        with self.assertRaises(KeyError):
            material_index(self.doc,chapter_id="c2",point_id=self.first)

    def test_threshold_certifies_choices_and_at_boundary(self):
        for kind in ("single","multiple","judge","brief"):
            with self.subTest(kind=kind):
                item = generate(self.doc,self.make(kind,point=self.first))[0]
                self.assertEqual(item["evidence"]["rule"],"threshold")
                values = {entry["case"]:entry["matches"] for entry in item["evidence"]["checks"]}
                self.assertTrue(values["4.5秒"])
                self.assertTrue(all(ok == COMPARE["<="](Decimal(case[:-1]),Decimal("4.5")) for case,ok in values.items()))
                if kind in ("single","multiple"):
                    self.assertEqual(len(item["options"]),4)
                    for i,option in enumerate(item["options"]):
                        value, verdict = option.split()
                        self.assertEqual(i in item["answer"],values[value] == (verdict=="满足阈值条件"))

    def test_negated_tentative_conditional_wrong_polarity_stays_conservative(self):
        examples = [
            "客户端不得任意超过 120 毫秒。", "链路延迟超过 120 毫秒的说法已作废。",
            "链路延迟不超过 120 毫秒的假设不成立。", "通常至少需要 3 份。",
            "至少需要 3 次且最多 5 次。", "不要依次执行：先登记、再核验、最后归档。",
            "错误的顺序为：先登记、再核验、最后归档。", "本次测试延迟大于 120 毫秒。",
            "链路延迟不超过 120 毫秒吗？",
        ]
        for phrase in examples:
            with self.subTest(phrase=phrase):
                self.assertEqual(claims_for({"id":"t","locator":"第 8 行","quote":phrase}),[])
        scoped = claims_for({"id":"t","locator":"第 8 行","quote":"若压力达到验证值，链路延迟不超过 120 毫秒。"})
        self.assertEqual([item["kind"] for item in scoped],["condition"])

    def test_strict_quotas_duplicate_and_explicit_fallback(self):
        document = self.doc
        plan = {"count":4,"chapter_ids":["c1","c2"],"types":{kind:1 for kind in ("single","multiple","judge","brief")},
                "difficulty":{"easy":1,"medium":1,"hard":2},"evidence_policy":"strict"}
        output = generate(document,plan)
        self.assertEqual(Counter(q["type"] for q in output),plan["types"])
        self.assertEqual(Counter(q["difficulty"] for q in output),plan["difficulty"])
        self.assertTrue(all(q["evidence"]["basis"]=="derived" for q in output))
        unsupported = document["chapters"][1]["points"][1]["id"]
        before = len(self.store.questions())
        with self.assertRaisesRegex(ValueError,"可推导证据"):
            generate(document,self.make(point=unsupported))
        self.assertEqual(len(self.store.questions()),before)
        fallback = generate(document,self.make(point=unsupported,policy="balanced"))[0]
        self.assertEqual(fallback["evidence"]["basis"],"passage")
        duplicate = {**self.make(), "count":2, "types":{"single":2}, "difficulty":{"hard":2},
                     "point_counts":{self.first:1,self.second:1}}
        with self.assertRaisesRegex(ValueError,"独立"):
            generate(document,duplicate)

    def test_pin_validates_scope_and_edit_preserves_only_literal_proof(self):
        proof = material_index(self.doc,point_id=self.first)["point"]["claims"][0]
        with self.assertRaisesRegex(ValueError,"指定证据"):
            generate(self.doc,self.make(point=self.second,evidence_claims={self.second:proof["id"]}))
        generated = generate(self.doc,self.make(point=self.first,evidence_claims={self.first:proof["id"]}))
        row = self.store.create_questions(self.doc,generated)[0]
        self.assertEqual(row["evidence"]["span_id"],proof["id"])
        edited = self.store.change(row["id"],{"version":1,"question":{"stem":row["stem"]+" 请复核。","evidence":{"basis":"derived"}}},"edit")
        self.assertEqual(edited["evidence"]["basis"],"edited")
        self.assertEqual(edited["evidence"]["checks"],[])
        self.assertEqual(edited["evidence"]["spans"][0]["text"],row["quote"])
        pending = self.store.change(row["id"],{"version":2,"status":"review"},"transition")
        self.store.change(row["id"],{"version":pending["version"],"status":"banked"},"transition")
        svc = Assessments(self.store)
        blueprint = svc.save_blueprint({"title":"留痕","duration":15,"material_id":self.doc["id"],
                                         "sections":[{"title":"校验","count":1,"points":10}]})
        preview = svc.preview(blueprint)
        paper = svc.create_paper({"blueprint_id":blueprint["id"],"blueprint_version":1,"preview_token":preview["preview_token"]})
        self.assertEqual(paper["snapshot"]["sections"][0]["items"][0]["evidence"]["basis"],"edited")


if __name__ == "__main__":
    unittest.main()
