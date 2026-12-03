"""Read-only tools backed by the classroom project's material and draft APIs."""
from urllib.parse import quote
from item_quality_summary import PACKET, explain
import rescore_impact

SERVER_NAME = "question-studio"
DEFAULT_APP = "http://127.0.0.1:8177"
DEFAULT_PORT = 8117


def tool(name, description, fields, required):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object", "properties": fields, "required": required,
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


IDENTIFIER = {"type": "string", "minLength": 1, "maxLength": 128, "pattern": r"[A-Za-z0-9_.:-]+"}
QUANTITY = {"type": "integer", "minimum": 0, "maximum": 50}


def distribution(keys):
    return {
        "type": "object",
        "properties": {key: QUANTITY for key in keys},
        "additionalProperties": False,
    }


PREVIEW_FIELDS = {
    "material_id": IDENTIFIER,
    "chapter_ids": {"type": "array", "items": IDENTIFIER, "minItems": 1, "maxItems": 50},
    "count": {"type": "integer", "minimum": 1, "maximum": 50},
    "types": distribution(("single", "multiple", "brief", "judge")),
    "difficulty": distribution(("easy", "medium", "hard")),
    "point_counts": {"type": "object", "maxProperties": 50, "additionalProperties": QUANTITY},
    "mode": {"type": "string", "enum": ["local", "model"]},
}
ASSEMBLY_STRATEGY = {
    "type": "object",
    "properties": {
        "preset": {"type": "string", "enum": ["balanced", "coverage", "fresh", "fit"]},
        "target_ease": {"type": "integer", "minimum": 30, "maximum": 90},
        "avoid": {
            "type": "object",
            "properties": {"paper_id": IDENTIFIER, "version": {"type": "integer", "minimum": 1}},
            "required": ["paper_id", "version"],
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}
SCHOOL_STAGE = {"type":"string", "enum":["primary","middle","high"]}
SCHOOL_GRADE = {"type":"integer", "minimum":1, "maximum":12}
SCHOOL_SCOPE = {"stage":SCHOOL_STAGE, "grade":SCHOOL_GRADE}
SCHOOL_PLAN = {**SCHOOL_SCOPE, "subject":IDENTIFIER,
               "mode":{"type":"string","enum":["practice","mock"]},
               "seed":{"type":"integer","minimum":0,"maximum":2147483647}}
TOOLS = {
    name: tool(name, description, fields, required)
    for name, description, fields, required in (
        ("browse_school_curriculum","按小学、初中、高中、年级查看可命题的学科与学习主题。", SCHOOL_SCOPE, []),
        ("preview_school_paper","预览指定年级、学科的原创学生卷或活动单，返回题组、材料与作答项目。", SCHOOL_PLAN,
         ["stage","grade","subject"]),
        ("list_teaching_materials", "列出本工作台已有的教材及其编号。", {}, []),
        ("get_teaching_material", "读取教材的章节、知识点和原文位置。", {"material_id": IDENTIFIER}, ["material_id"]),
        ("preview_question_set", "按章节、题型和难度配额预览带来源的教师审校题目。不会向题库入库。",
         PREVIEW_FIELDS, ["material_id", "chapter_ids", "count", "types", "difficulty"]),
        ("list_assessment_blueprints", "列出已保存的命题蓝图、版本、总题数和分值。",
         {}, []),
        ("check_assembly_readiness", "按已保存蓝图计算题库供给与缺口。可选策略参数用于比较覆盖、历史复用和目标偏差，仅返回汇总。",
         {"blueprint_id": IDENTIFIER, "strategy": ASSEMBLY_STRATEGY}, ["blueprint_id"]),
        ("list_paper_revisions", "列出已保存试卷的标题、最新版本与题数。仅返回概要。",
         {}, []),
        ("explain_exam_quality", "从教师提交的匿名诊断摘要复核已计分分母、满分率区间、题余相关和待复核项。",
         {"packet": PACKET}, ["packet"]),
        ("explain_rescore_impact", "从教师导出的冻结方案人数，计算拟变分比例和需要优先复核的已发布答卷量。",
         {"packet": rescore_impact.PACKET}, ["packet"]),
    )
}


def dispatch(name, args, request):
    if name == "preview_school_paper":
        return request("/api/school-papers/preview", payload=args)
    if name == "browse_school_curriculum":
        stages = []
        for stage in request("/api/school-catalog")["stages"]:
            if args.get("stage",stage["id"]) != stage["id"]:
                continue
            grades = []
            for grade in stage["grades"]:
                if args.get("grade",grade["grade"]) != grade["grade"]:
                    continue
                row = {"grade":grade["grade"],"title":grade["title"],"subjects":[
                    {key:subject[key] for key in ("id","title","topics") if key in subject}
                    if "grade" in args else {"id":subject["id"],"title":subject["title"]}
                    for subject in grade["subjects"]]}
                grades.append(row)
            if grades:
                stages.append({"id":stage["id"],"title":stage["title"],"grades":grades})
        if not stages:
            raise ValueError("所选年级与学段不匹配。")
        return {"stages":stages}
    if name == "explain_rescore_impact":
        return rescore_impact.explain(args["packet"])
    if name == "explain_exam_quality":
        return explain(args["packet"])
    if name == "list_teaching_materials":
        return request("/api/materials")
    if name == "get_teaching_material":
        return request("/api/materials/" + quote(args["material_id"], safe=""))
    if name == "list_assessment_blueprints":
        rows = request("/api/blueprints")["items"]
        allowed = ("id", "version", "title", "material_id", "material_title", "duration", "question_count", "total_points")
        return {"items": [{key: row.get(key) for key in allowed} for row in rows[:30]],
                "total": len(rows)}
    if name == "check_assembly_readiness":
        blueprint = request("/api/blueprints/" + quote(args["blueprint_id"], safe=""))
        fields = ("title", "material_id", "duration", "sections")
        payload = {key: blueprint[key] for key in fields}
        if "strategy" in args:
            payload["strategy"] = args["strategy"]
        preview = request("/api/assembly/preview", payload=payload)
        allowed = ("title", "count", "points", "type", "difficulty", "chapter_id",
                   "chapter_title", "available", "assigned", "shortage")
        report = {"blueprint_id": args["blueprint_id"], "version": blueprint["version"],
                **{key: preview[key] for key in ("ready", "assigned", "banked", "excluded")},
                "sections": [{key: section.get(key) for key in allowed} for section in preview["sections"]]}
        if "optimization" in preview:
            source = preview["optimization"]
            metrics = ("knowledge", "reused", "mean_exposure", "mean_fit_gap", "item_count", "objective")
            witness = ("groups", "demand", "candidates", "minimum_missing")
            report["comparison"] = {
                "algorithm": source["algorithm"], "available_bank": source["available_bank"],
                "excluded_hard": source["excluded_hard"],
                "constraint_witnesses": [{key: entry[key] for key in witness} for entry in source["constraint_witnesses"]],
                **{view: {key: source[view][key] for key in metrics} for view in ("baseline", "selected")},
            }
        return report
    if name == "list_paper_revisions":
        rows = request("/api/papers")["items"]
        allowed = ("id", "title", "latest_version", "updated", "question_count", "total_points")
        return {"items": [{key: row.get(key) for key in allowed} for row in rows[:30]],
                "total": len(rows)}

    count = args["count"]
    for field in ("types", "difficulty", "point_counts"):
        if args.get(field) and sum(args[field].values()) != count:
            raise ValueError(f"{field} 配额总和必须等于 count")
    return request("/api/generate", payload={"mode": "local", **args, "preview_only": True})
