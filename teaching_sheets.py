"""Present actual textbook batches and immutable blueprint versions as classroom papers."""
from hashlib import sha256
import json
import re

from school_papers import edition_view
from store import Conflict

TYPES = {"single": ("单选题", "每题选择一个答案。"), "multiple": ("多选题", "选出所有符合要求的选项。"),
         "judge": ("判断题", "选择正确或错误。"), "brief": ("简答题", "写出判断与理由。")}


def paper_item(question, number, points):
    key = question["answer"]
    if isinstance(key, list):
        key = "；".join(f"{chr(65+i)}. {question['options'][i]}" for i in key)
    version = question.get("question_version", question.get("version"))
    source = " · ".join(str(s) for s in (question.get("chapter_title"), question.get("locator"),
                                       f"题库 V{version}" if version is not None else None) if s)
    proof = question.get("evidence") or {}
    if proof.get("span_id"):
        source += f" · 证据 {proof['span_id']}"
    return {"number":number, "kind":"short" if question["type"] == "brief" else "choice",
            "type_label":TYPES[question["type"]][0], "stem":question["stem"], "options":question.get("options", []),
            "points":points, "lines":4 if question["type"] == "brief" else 1,
            "answer":key, "rubric":question.get("explanation",""), "source":source, "quote":question.get("quote","")}


def batch_sheet(store, material_id, item_ids, chapter_id=None):
    ids = item_ids.split(",")
    if not 1 <= len(ids) <= 50 or any(not re.fullmatch(r"[a-f0-9]{32}", qid) for qid in ids):
        raise ValueError("本批题目标识无效。")
    with store.db() as con:
        con.execute("BEGIN")
        # generation_batches saves the generated IDs in order using json.dumps.
        batch = con.execute("""SELECT chapter_id FROM generation_batches
                               WHERE material_id=? AND question_ids=? LIMIT 1""",
                            (material_id, json.dumps(ids))).fetchone()
        if batch is None or (chapter_id and chapter_id != batch["chapter_id"]):
            raise KeyError("未找到这份教材的出题批次。请从最近出题记录打开。")
        material = json.loads(con.execute("SELECT body FROM materials WHERE id=?", (material_id,)).fetchone()[0])
        questions = [store._question(con.execute("SELECT * FROM questions WHERE id=? AND material_id=?",
                                                 (qid,material_id)).fetchone()) for qid in ids]
    active = [q for q in questions if q["status"] != "discarded"]
    if not active:
        raise ValueError("本批题目均已废弃。可返回教材重新出题。")
    grouped = []
    count = 0
    for kind, (title, instruction) in TYPES.items():
        items = [q for q in active if q["type"] == kind]
        if items:
            group = [paper_item(q, count+i, None) for i,q in enumerate(items,1)]
            grouped.append({"title":title,"instruction":instruction,"points":None,"items":group})
            count += len(items)
    chapter = next((c["title"] for c in material["chapters"] if c["id"] == batch["chapter_id"]), "")
    title = f"{chapter or material['title']} · 课堂练习"
    ready = all(q["status"] == "banked" for q in active)
    return {"title":title,"stage_title":"教材出题","grade_title":"已审校" if ready else "审校样卷",
            "subject_title":material["title"],"item_count":count,"sections":grouped,"total_points":None,
            "duration":None, "assessment_type":"unscored",
            "notes":["本卷为无分值练习。"+("" if ready else "供教师审校，确认后用于课堂。")]}


def frozen_sheet(paper):
    snapshot = paper["snapshot"]
    blueprint = snapshot["blueprint"]
    sections = []
    count = 0
    for part in snapshot["sections"]:
        items = [paper_item(q, count+i, part["points"]) for i,q in enumerate(part["items"],1)]
        count += len(items)
        sections.append({"title":part["title"],"instruction":f"共 {len(items)} 题，每题 {part['points']} 分。",
                         "points":len(items)*part["points"],"items":items})
    return {"title":paper["title"],"stage_title":"冻结试卷","grade_title":f"V{paper['version']}",
            "subject_title":blueprint["material_title"],"duration":blueprint["duration"],"sections":sections,
            "item_count":count,"total_points":blueprint["total_points"],"assessment_type":"paper","notes":[]}


def teaching_sheet(store, assessments, params):
    if params.get("paper_id"):
        if params.get("items") or params.get("material_id") or params.get("chapter_id"):
            raise ValueError("请选择一份教材批次或冻结卷。")
        version = params.get("version", "")
        if not re.fullmatch(r"[1-9][0-9]{0,9}", version):
            raise ValueError("请选择具体的冻结版本。")
        original = frozen_sheet(assessments.paper(params["paper_id"], int(version)))
    else:
        original = batch_sheet(store, params.get("material_id",""), params.get("items",""), params.get("chapter_id"))
    visible = edition_view(original, params.get("edition","student"))
    digest = sha256(json.dumps(visible, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if params.get("revision") and params["revision"] != digest:
        raise Conflict("题目已更新，请刷新卷面后再下载。")
    return {**visible, "revision":digest}
