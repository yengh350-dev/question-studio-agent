"""Repeatable purchasing checks using only bundled classroom materials."""
import re
from datetime import datetime, timezone
from io import BytesIO
from zipfile import ZipFile
import xml.etree.ElementTree as ET

import curriculum
from school_papers import edition_view
from school_word import word_paper

SAMPLES = {"chinese": ("primary", 5, 18), "math": ("middle", 8, 32), "english": ("high", 12, 23)}
SECTIONS = {"chinese": (5, 8, 100), "math": (4, 11, 50), "english": (5, 8, 100)}
PRIVATE = {"answer","rubric","teacher_script","quote"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def sample(subject):
    if subject not in SAMPLES:
        raise ValueError("请选择五年级语文、八年级数学或高三英语。")
    stage, grade, seed = SAMPLES[subject]
    return curriculum.generate(stage, grade, subject, "mock", seed)


def field_names(data):
    if isinstance(data, dict):
        for key, value in data.items():
            yield key
            yield from field_names(value)
    elif isinstance(data, list):
        for item in data:
            yield from field_names(item)


def word_lines(paper, edition):
    payload = word_paper(edition_view(paper, edition))
    with ZipFile(BytesIO(payload)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    return ["\n".join(n.text or "" for n in paragraph.iter(W+"t")) for paragraph in root.iter(W+"p")]


def report():
    checks = []
    for subject, (_, _, seed) in SAMPLES.items():
        paper = sample(subject)
        groups = paper["sections"]
        items = [q for group in groups for q in group["items"]]
        actual = (len(groups), len(items), sum(q["points"] for q in items))
        student = edition_view(paper, "student")
        sw, tw = word_lines(paper, "student"), word_lines(paper, "teacher")
        student_questions = [s for s in sw if re.match(r"^[0-9]+\. （[0-9]+ 分）", s)]
        teacher_questions = [s for s in tw if re.match(r"^[0-9]+\. （[0-9]+ 分）", s)]
        expected = [f"{q['number']}. （{q['points']} 分）{q['stem']}" for q in items]
        aligned = student_questions == teacher_questions == expected
        prefixes = ("参考答案　", "评分参考　", "参考解析　")
        expected_key = []
        for question in items:
            rubric_label = "参考解析　" if question.get("source") else "评分参考　"
            expected_key.extend(["参考答案　"+question["answer"], rubric_label+question["rubric"]])
        keys_ok = (not PRIVATE.intersection(field_names(student))
                   and not any(line.startswith(prefixes) for line in sw)
                   and [line for line in tw if line.startswith(prefixes)] == expected_key)
        if subject == "english":
            scripts = [g["teacher_script"] for g in groups if g.get("teacher_script")]
            keys_ok = keys_ok and bool(scripts) and all(x not in sw and x in tw for x in scripts)
        checks.append(dict(title=paper["grade_title"]+paper["subject_title"],passed=actual==SECTIONS[subject] and aligned and keys_ok,
            detail=f"{actual[0]} 个题组，{actual[1]} 题，题目合计 {actual[2]} 分。预期为 %s 组、%s 题、%s 分。" % SECTIONS[subject],
            evidence=f"逐题对照两份 Word 的题干：{'一致' if aligned else '有差异'}。参考答案及教师专属字段隔离：{'通过' if keys_ok else '需检查'}。固定种子 {seed}。",
            links=[{"text":v,"href":f"/api/trial-word?subject={subject}&edition={k}"} for k,v in [("student","学生卷 Word"),("teacher","教师卷 Word")]]))
    return {"product":"题研工坊","revision":"classroom-pilot-1","ran_at":datetime.now(timezone.utc).isoformat(),"checks":checks}
