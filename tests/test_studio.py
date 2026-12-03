import io
import json
import os
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

import exports
from engine import generate, similarity, validate
from materials import parse, source_points
from store import Conflict, Store


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(Path(self.folder.name) / "studio.db")
        self.material = self.store.material("demo-algorithms")
        self.chapters = [c["id"] for c in self.material["chapters"]]
        self.plan = {"chapter_ids": self.chapters, "count": 8,
                     "types": {"single": 3, "multiple": 2, "brief": 2, "judge": 1},
                     "difficulty": {"easy": 3, "medium": 3, "hard": 2}}

    def test_exact_quota_coverage_and_reproducibility(self):
        items = generate(self.material, self.plan)
        self.assertEqual(items, generate(self.material, self.plan))
        self.assertEqual(items, generate(self.material, self.plan))
        self.assertEqual(Counter(q["type"] for q in items), self.plan["types"])
        self.assertEqual(Counter(q["difficulty"] for q in items), self.plan["difficulty"])
        points = source_points(self.material, self.chapters)
        for q in items:
            self.assertIn(q["quote"], points[q["point_id"]]["quote"])
            if q["type"] == "single":
                self.assertEqual(len(q["options"]), 4)
                self.assertEqual(len(q["answer"]), 1)

    def test_explicit_point_plan_and_maximum(self):
        maximum = {"count": 50, "chapter_ids": self.chapters, "types":{"single": 20,"multiple": 10,"brief": 10,"judge": 10},
                   "difficulty":{"easy":10,"medium":20,"hard":20}}
        self.assertEqual(len(generate(self.material, maximum)), 50)
        points = [p["id"] for p in self.material["chapters"][0]["points"]]
        explicit = {**self.plan, "chapter_ids":[self.chapters[0]], "point_counts":{points[0]: 4, points[1]: 4}}
        self.assertEqual(Counter(q["point_id"] for q in generate(self.material, explicit)), explicit["point_counts"])
        with self.assertRaisesRegex(ValueError, "知识点配额"):
            generate(self.material, {**explicit, "point_counts":{points[0]: 2}})

    def test_bad_numbers_shortage_and_evidence_rejected(self):
        four_bad = [
            {**self.plan, "count": True},
            {**self.plan, "count": -1},
            {**self.plan, "chapter_ids": ["unknown"]},
            {**self.plan, "types":{"single": -1}},
        ]
        for plan in four_bad:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                generate(self.material, plan)
        first = self.material["chapters"][0]["points"][0]["id"]
        with self.assertRaisesRegex(ValueError, "组合过多"):
            generate(self.material, {"count":4, "chapter_ids":self.chapters, "types":{"single":4}, "difficulty":{"easy":4}, "point_counts":{first:4}})
        item = generate(self.material, self.plan)[0]
        anchor = source_points(self.material, self.chapters)[item["point_id"]]
        with self.assertRaisesRegex(ValueError, "原文引用"):
            validate({**item, "quote":"不可定位的虚构语句"}, anchor)
        with self.assertRaisesRegex(ValueError, "索引"):
            validate({**item, "answer":[True]}, anchor)

    def test_preview_no_db_and_full_review_chain(self):
        items = generate(self.material, self.plan)
        before = len(self.store.questions())
        preview = self.store.create_questions(self.material, items, preview=True)
        self.assertNotIn("id", preview[0])
        self.assertEqual(len(self.store.questions()), before)
        saved = self.store.create_questions(self.material, items)
        first = saved[0]
        self.assertEqual(first["status"], "draft")
        change = self.store.change(first["id"], {"version":1,"question":{"stem":first["stem"]+" 请说明理由。"}}, "edit")
        self.assertEqual(change["version"], 2)
        with self.assertRaises(Conflict):
            self.store.change(first["id"], {"version":1,"status":"review"}, "transition")
        pending = self.store.change(first["id"], {"version":2,"status":"review","note":"试审"}, "transition")
        self.assertEqual(pending["status"], "review")
        banked = self.store.change(first["id"], {"version":3,"status":"banked","ack_duplicate": True}, "transition")
        self.assertEqual(banked["status"], "banked")
        self.assertEqual(len(banked["history"]), 4)
        restored = Store(self.store.path)
        self.assertEqual(restored.question(first["id"])["stem"], change["stem"])

    def test_near_duplicates_and_teacher_acknowledgement(self):
        pairs = [
            ("请解释什么情况下适合使用二分查找？", "请解释什么情况下适合使用二分查找。"),
            ("哈希表发生碰撞后查找成本如何变化", "哈希表发生碰撞以后查找成本如何变化"),
            ("为什么游标分页排序键需要唯一", "为什么游标分页的排序键需要唯一"),
            ("重试预算包括总时限和总次数吗", "重试预算是否包括总时限和总次数吗"),
            ("请求编号如何把多服务日志串联起来", "请求编号怎么把多服务的日志串联起来"),
            ("并发保存遇到版本冲突应如何处理", "并发保存时遇到版本冲突该如何处理"),
            ("库存调拨为什么要在一个事务中执行", "库存调拨为什么要在同一个事务内执行"),
            ("判断故障原因前为什么要整理时间线", "判断故障原因之前为什么要整理时间线"),
            ("缓存失效为什么要和数据库更新协调", "缓存失效为什么需要和数据库更新协调"),
            ("为什么固定随机种子能帮助复现实验", "为什么固定随机种子有助于复现实验"),
        ]
        hits = sum(similarity(left,right) >= .79 for left,right in pairs)
        self.assertEqual(hits, 10)
        self.assertLess(similarity(pairs[0][0], pairs[5][1]), .79)
        generated = generate(self.material, self.plan)
        self.store.create_questions(self.material, generated)
        duplicated = self.store.create_questions(self.material, generated)[0]
        self.assertEqual(duplicated["duplicate"]["score"], 1)
        pending = self.store.change(duplicated["id"], {"version":1,"status":"review"}, "transition")
        with self.assertRaisesRegex(ValueError, "近似题"):
            self.store.change(duplicated["id"], {"version":pending["version"],"status":"banked"}, "transition")

    def test_uploads_and_export_structure(self):
        specimen = [
            ("教师讲义.md", "# 手册\n## 基础概念\n### 条件分析\n判断适用条件时，需比较条件成立前后发生的变化。".encode(), "基础概念"),
            ("教师讲义.txt", "第一章 课程导学\n练习应包含明确的作答条件以及能复核的参考答案。".encode(), "第一章 课程导学"),
            ("第二份教材.txt", "Chapter 1 Data models\nA relational model uses primary keys to preserve row identity.".encode(), "Chapter 1 Data models"),
        ]
        try:
            from reportlab.pdfgen import canvas
            from docx import Document
            import openpyxl
        except ImportError:
            self.skipTest("完整测试需安装 reportlab、python-docx 和 openpyxl。")
        word = Document()
        word.add_heading("录入规则", level=1)
        word.add_paragraph("每份记录需要一个稳定的唯一标识以便后续复核。")
        output = io.BytesIO()
        word.save(output)
        specimen.append(("word.docx",output.getvalue(),"录入规则"))
        pdf = io.BytesIO()
        writer = canvas.Canvas(pdf)
        writer.drawString(80, 760, "Chapter 1 Evidence")
        writer.drawString(80, 732, "Every review result should point to a stable source anchor.")
        writer.save()
        specimen.append(("pdf.pdf",pdf.getvalue(),"Chapter 1 Evidence"))
        for filename, body, expected in specimen:
            with self.subTest(filename=filename):
                item = self.store.import_material(filename, body)
                self.assertEqual(item["chapters"][0]["title"], expected)
                self.assertTrue(item["chapters"][0]["points"][0]["locator"])
                self.assertTrue(self.store.import_material(filename, body)["already_imported"])
        items = generate(self.material,self.plan)
        for writer, path in [(exports.docx,"word/document.xml"),(exports.xlsx,"xl/worksheets/sheet1.xml")]:
            content = writer(items)
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIsNotNone(ElementTree.fromstring(archive.read(path)))
        self.assertGreater(len(Document(io.BytesIO(exports.docx(items))).paragraphs),len(items))
        workbook = openpyxl.load_workbook(io.BytesIO(exports.xlsx(items)))
        self.assertEqual(workbook.active.max_row,len(items)+1)
        self.assertEqual(workbook.active["A1"].value, "序号")
        self.assertIn("原文", [cell.value for cell in workbook.active[1]])
        self.assertIn("**出处**", exports.markdown(items).decode())
        self.assertNotIn("**答案**", exports.markdown(items,False).decode())

    def test_model_protocol_with_mocked_provider(self):
        expected = generate(self.material, self.plan)
        content = {"choices": [{"message": {"content": json.dumps({"questions": expected})}}]}
        configuration = {"QUESTION_MODEL_URL": "https://provider.invalid/v1", "QUESTION_MODEL_NAME": "local-model"}
        with patch.dict(os.environ, configuration), patch("engine.urlopen", return_value=io.BytesIO(json.dumps(content).encode())) as mock:
            result = generate(self.material, {**self.plan, "mode": "model"})
        self.assertEqual(len(result), 8)
        self.assertTrue(all(q["mode"] == "model" for q in result))
        sent = json.loads(mock.call_args.args[0].data)
        self.assertEqual(sent["response_format"], {"type": "json_object"})
        self.assertIn("evidence", json.loads(sent["messages"][1]["content"]))
        expected[0]["quote"] = "此句不在原文"
        content["choices"][0]["message"]["content"] = json.dumps({"questions": expected})
        with patch.dict(os.environ, configuration), patch("engine.urlopen", return_value=io.BytesIO(json.dumps(content).encode())):
            with self.assertRaisesRegex(ValueError, "原文引用"):
                generate(self.material, {**self.plan, "mode": "model"})

    def test_generation_batches_follow_chapter_and_exact_questions(self):
        chapter = self.chapters[0]
        plan = {**self.plan, "chapter_ids":[chapter]}
        questions = generate(self.material, plan)
        self.store.create_questions(self.material, questions, preview=True, chapter_ids=[chapter])
        self.assertEqual(self.store.batches(self.material["id"]), [])
        first = self.store.create_questions(self.material, questions, chapter_ids=[chapter])
        second = self.store.create_questions(self.material, questions, chapter_ids=self.chapters)
        ids = [q["id"] for q in first]
        chapter_batches = self.store.batches(self.material["id"], chapter)
        self.assertEqual([batch["ids"] for batch in chapter_batches], [ids])
        self.assertEqual(self.store.batches(self.material["id"])[0]["ids"], [q["id"] for q in second])
        self.assertEqual({q["id"] for q in self.store.questions(ids=ids)}, set(ids))
        self.store.change(ids[0], {"status":"review", "version":1}, "transition")
        self.assertEqual([q["id"] for q in self.store.questions(status="review", ids=ids)], ids[:1])
        with self.assertRaises(ValueError):
            self.store.questions(ids=["invalid"])

    def test_sixty_structural_checks(self):
        rows=[]
        for kind in ("single","multiple","brief","judge"):
            data = {**self.plan, "count":15, "types":{kind:15}, "difficulty":{"easy":5,"medium":5,"hard":5}}
            rows.extend(generate(self.material,data))
        self.assertEqual(len(rows),60)
        self.assertEqual(len({(q["type"],q["stem"]) for q in rows}),60)
        for q in rows:
            self.assertGreater(len(q["explanation"]),10)
            target=source_points(self.material,self.chapters)[q["point_id"]]
            self.assertEqual(q["quote"],target["quote"])


if __name__ == "__main__":
    unittest.main()
