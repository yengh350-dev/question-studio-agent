"""Immutable school paper snapshots and edition-specific views for the teacher workspace."""
from copy import deepcopy
import json
import re
import secrets
import uuid

import curriculum
from store import Conflict, now


_SCHEMA = """
CREATE TABLE IF NOT EXISTS school_papers (
  id TEXT PRIMARY KEY, request_id TEXT UNIQUE, request TEXT NOT NULL,
  stage TEXT NOT NULL, grade INTEGER NOT NULL, subject TEXT NOT NULL,
  created TEXT NOT NULL, summary TEXT NOT NULL, snapshot TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS school_papers_scope ON school_papers(stage, grade, subject);
CREATE TABLE IF NOT EXISTS school_paper_revisions (
  child TEXT PRIMARY KEY REFERENCES school_papers(id),
  parent TEXT NOT NULL UNIQUE REFERENCES school_papers(id),
  root TEXT NOT NULL REFERENCES school_papers(id),
  version INTEGER NOT NULL CHECK(version>=2), UNIQUE(root,version)
);
"""

SUMMARY = ("id", "stage", "stage_title", "grade", "grade_title", "subject", "subject_title",
           "mode", "title", "duration", "total_points", "item_count", "created", "assessment_type", "edition_number")
PUBLIC_ITEM = ("number", "kind", "type_label", "stem", "options", "points", "lines", "stimulus")
PUBLIC_SECTION = ("title", "instruction", "points", "stimulus")
STAGES = {"primary":range(1,7), "middle":range(7,10), "high":range(10,13)}


def pick(data, keys):
    return {key:deepcopy(data[key]) for key in keys if key in data}


def edition_view(paper, edition="student"):
    # Earlier archives stored the original without an explicit version number.
    if "seed" in paper and "id" in paper and "edition_number" not in paper:
        paper={**paper,"edition_number":1}
    if edition == "teacher":
        return {**deepcopy(paper), "edition":"teacher"}
    if edition != "student":
        raise ValueError("请选择学生卷或教师卷。")
    public = pick(paper, (*SUMMARY, "notes", "profile"))
    public["sections"] = [{**pick(section, PUBLIC_SECTION),
                           "items":[pick(item, PUBLIC_ITEM) for item in section["items"]]}
                          for section in paper["sections"]]
    public["edition"] = "student"
    return public


def validated_request(body):
    if not isinstance(body, dict) or set(body) - {"stage","grade","subject","mode","seed","request_id"}:
        raise ValueError("组卷选项无效。")
    stage, grade, subject = body.get("stage"), body.get("grade"), body.get("subject")
    mode, seed = body.get("mode","mock"), body.get("seed")
    if not isinstance(stage,str) or stage not in STAGES or type(grade) is not int or grade not in STAGES[stage]:
        raise ValueError("请选择当前学段内的年级。")
    if not isinstance(subject,str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,40}",subject):
        raise ValueError("请选择有效学科。")
    if mode not in ("mock","practice") or ("seed" in body and (type(seed) is not int or not 0<=seed<=2147483647)):
        raise ValueError("组卷用途或版本种子无效。")
    if "request_id" in body and (not isinstance(body["request_id"],str)
            or not re.fullmatch(r"[\w.-]{1,96}",body["request_id"],flags=re.ASCII)):
        raise ValueError("生成请求标识无效。")
    return {"stage":stage,"grade":grade,"subject":subject,"mode":mode,"seed":seed}


def generate_for(params):
    seed = params["seed"] if params["seed"] is not None else secrets.randbelow(2147483648)
    return curriculum.generate(**{**params, "seed":seed})


def preview_paper(body):
    return edition_view(generate_for(validated_request(body)))


def encoded(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"))


class SchoolPapers:
    def __init__(self, store):
        self.store = store
        with store.db() as con:
            con.executescript(_SCHEMA)

    def create(self, body):
        params = validated_request(body)
        token = body.get("request_id")
        signature = encoded(params)
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            if token:
                previous = con.execute("SELECT request,snapshot FROM school_papers WHERE request_id=?",
                                       (token,)).fetchone()
                if previous:
                    if previous["request"] != signature:
                        raise Conflict("这次生成请求已用于另一组条件。请重新生成。")
                    return edition_view(json.loads(previous["snapshot"])), False
            full = {**generate_for(params), "id":uuid.uuid4().hex, "created":now()}
            summary = pick(full, SUMMARY)
            con.execute("""INSERT INTO school_papers
                (id,request_id,request,stage,grade,subject,created,summary,snapshot)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (full["id"],token,signature,params["stage"],params["grade"],params["subject"],
                 full["created"],encoded(summary),encoded(full)))
        return edition_view(full), True

    def history(self, key):
        with self.store.db() as con:
            con.execute("BEGIN")
            origin = con.execute("""SELECT COALESCE(r.root,p.id) FROM school_papers p
                LEFT JOIN school_paper_revisions r ON r.child=p.id WHERE p.id=?""",(key,)).fetchone()
            if not origin:
                raise KeyError("找不到这份模拟试卷。")
            rows=con.execute("""SELECT p.summary,1 AS version FROM school_papers p WHERE p.id=?
                UNION ALL SELECT p.summary,r.version FROM school_paper_revisions r
                JOIN school_papers p ON p.id=r.child WHERE r.root=? ORDER BY version DESC""",
                (origin[0],origin[0])).fetchall()
        history=[]
        for raw,version in rows:
            summary=json.loads(raw)
            history.append({**pick(summary,("id","title","created")), "version":version})
        return history

    def revise(self, key, body):
        if not isinstance(body,dict) or set(body)!={"request_id","title","note","edits"}:
            raise ValueError("请提供卷名、校订内容及保存标识。")
        token=body["request_id"]
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,96}",token):
            raise ValueError("保存标识无效。")
        title=edit_text(body["title"],"卷名",100)
        note=edit_text(body["note"],"校订备注",300,optional=True)
        edits=body["edits"]
        if not isinstance(edits,list) or len(edits)>100:
            raise ValueError("请按题号提交校订内容。")
        signature=json.dumps([key,title,note,edits],sort_keys=True,ensure_ascii=False)
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            repeated=con.execute("SELECT request,snapshot FROM school_papers WHERE request_id=?",(token,)).fetchone()
            if repeated:
                if repeated["request"]!=signature:
                    raise Conflict("这次保存标识已用于另一组修改。")
                return edition_view(json.loads(repeated["snapshot"]),"teacher"),False
            old=con.execute("SELECT snapshot FROM school_papers WHERE id=?",(key,)).fetchone()
            if not old:
                raise KeyError("找不到要校订的原卷。")
            if con.execute("SELECT 1 FROM school_paper_revisions WHERE parent=?",(key,)).fetchone():
                raise Conflict("这份卷已有更新版本。请从版本记录打开最新卷再校订。")
            snapshot=json.loads(old["snapshot"])
            changed=apply_item_edits(snapshot,edits)
            if not changed and title==snapshot["title"]:
                raise ValueError("请先修改卷名或至少一道题。")
            parent=con.execute("SELECT root,version FROM school_paper_revisions WHERE child=?",(key,)).fetchone()
            root,base_version=(parent[0],parent[1]) if parent else (key,1)
            version=base_version+1
            snapshot.update(id=uuid.uuid4().hex,title=title,created=now(),edition_number=version,
                            correction={"note":note,"numbers":changed,"from":key})
            summary=pick(snapshot,SUMMARY)
            con.execute("""INSERT INTO school_papers
                (id,request_id,request,stage,grade,subject,created,summary,snapshot)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (snapshot["id"],token,signature,snapshot["stage"],snapshot["grade"],snapshot["subject"],
                 snapshot["created"],encoded(summary),encoded(snapshot)))
            con.execute("INSERT INTO school_paper_revisions(child,parent,root,version) VALUES(?,?,?,?)",
                        (snapshot["id"],key,root,version))
        return edition_view(snapshot,"teacher"),True

    def paper(self, key, edition="student"):
        with self.store.db() as con:
            row = con.execute("SELECT snapshot FROM school_papers WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError("找不到这份模拟试卷。")
        return edition_view(json.loads(row["snapshot"]),edition)

    def listing(self, filters):
        where, values = [], []
        for field in ("stage","grade","subject"):
            if filters.get(field):
                value = filters[field]
                if (field == "stage" and value not in STAGES
                        or field == "grade" and not re.fullmatch(r"[1-9]|1[0-2]",value)
                        or field == "subject" and not re.fullmatch(r"[a-z][a-z0-9_-]{0,40}",value)):
                    raise ValueError("试卷目录筛选条件无效。")
                where.append(field + "=?")
                values.append(value)
        if filters.get("latest","0") not in ("0","1"):
            raise ValueError("请使用有效的卷本筛选条件。")
        if filters.get("latest")=="1":
            where.append("NOT EXISTS (SELECT 1 FROM school_paper_revisions r WHERE r.parent=school_papers.id)")
        try:
            offset, limit = int(filters.get("offset",0)), int(filters.get("limit",30))
        except (ValueError,TypeError) as exc:
            raise ValueError("请使用有效的页码与每页数量。") from exc
        if not 1 <= limit <= 100 or not 0 <= offset <= 2147483647:
            raise ValueError("试卷目录每页可查看 1 至 100 份。")
        clause = " WHERE "+" AND ".join(where) if where else ""
        with self.store.db() as con:
            con.execute("BEGIN")
            total = con.execute("SELECT COUNT(*) FROM school_papers"+clause,values).fetchone()[0]
            rows = con.execute("SELECT summary FROM school_papers"+clause+" ORDER BY rowid DESC LIMIT ? OFFSET ?",
                               [*values,limit,offset]).fetchall()
        return {"items":[json.loads(row[0]) for row in rows], "total":total,"offset":offset,"limit":limit}

def edit_text(value, label, limit, optional=False):
    if (not isinstance(value,str) or len(value)>limit or not optional and not value.strip()
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",value)):
        raise ValueError(f"{label}需为{limit}字以内的有效文字。")
    return value.strip()


def apply_item_edits(snapshot, edits):
    items={q["number"]:q for section in snapshot["sections"] for q in section["items"]}
    seen=set()
    changed=[]
    for patch in edits:
        n=patch.get("number") if isinstance(patch,dict) else None
        if type(n) is not int or n not in items or n in seen:
            raise ValueError("校订的题号无效或重复。")
        seen.add(n)
        q=items[n]
        fields={"number","stem","answer","rubric"}
        fields.update(["options"] if q["kind"]=="choice" else [])
        if set(patch)!=fields:
            raise ValueError(f"第{n}题的校订字段不完整或不适用。")
        values={k:edit_text(patch[k],f"第{n}题"+label,limit) for k,label,limit in
                (("stem","题干",3000),("answer","答案",3000),("rubric","评分要点",3000))}
        if q["kind"]=="choice":
            options=patch["options"]
            if not isinstance(options,list) or len(options)!=len(q["options"]):
                raise ValueError(f"第{n}题应有{len(q['options'])}个选项。")
            options=[edit_text(o,f"第{n}题选项",1000) for o in options]
            if len(set(options))!=len(options) or values["answer"] not in list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"[:len(options)]):
                raise ValueError(f"第{n}题选项须各不相同且答案须为其中一个选项。")
            values["options"]=options
        if any(q[k]!=v for k,v in values.items()):
            changed.append(n)
            q.update(values)
    return sorted(changed)
