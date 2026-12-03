"""Aggregate classical item analysis for one closed, frozen exam cohort."""
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from math import fsum, sqrt
from unicodedata import normalize
import uuid

from exam_sessions import iso
from practice import paper_summary
from store import Conflict

METHOD = "ctt-closed-1"
MIN_DESCRIPTIVE = 5
MIN_WILSON = 10
MIN_ITEM_REST = 15
MIN_ALPHA = 20
MIN_DISTRACTOR = 20
SCHEMA = """
CREATE TABLE IF NOT EXISTS quality_snapshots (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES exam_sessions(id),
    digest TEXT NOT NULL, created INTEGER NOT NULL, body TEXT NOT NULL,
    UNIQUE (session_id,digest));
"""
FLAG_RULES = {
    "inverse": (1, "逆向区分", "核对答案键、负向措辞与评分口径，对照冻结原文。"),
    "flat": (2, "题分无变异", "核对选项和作答覆盖，确认是否原本就用于基础达标。"),
    "low": (3, "满分比例偏低", "检查预备知识、题干难度、错误选项与教材范围。"),
    "high": (4, "满分比例偏高", "确认该题是否用于基础达标，检查题干是否给出答案线索。"),
    "low_rest": (5, "区分偏弱", "结合题目内容和教学目标检查该题是否测到同一能力。"),
    "distractor": (6, "未吸引选择的干扰项", "核查候选干扰项是否明显不合理，考虑替换后再测。"),
}
REASONS = {
    "small_n": "样本尚少", "too_few_items": "题量不足",
    "no_item_variance": "题分无变异", "no_rest_variance": "其余题总分无变异",
    "no_total_variance": "总分无变异", "partial_credit": "简答允许部分得分",
}


def wilson(successes, n):
    """Two-sided 95% Wilson score interval for a binary count."""
    z = 1.959963984540054
    proportion = successes / n
    denominator = 1 + z*z/n
    middle = (proportion + z*z/(2*n)) / denominator
    radius = z * sqrt(proportion*(1-proportion)/n + z*z/(4*n*n)) / denominator
    return {"lower":round(max(0.0,middle-radius),6), "upper":round(min(1.0,middle+radius),6)}


def centered(values):
    mean = fsum(values) / len(values)
    deviations = [value-mean for value in values]
    return deviations,fsum(value*value for value in deviations)


def measure(n, reason=None, value=None):
    return {"n":n, "reason":reason, "value":round(value,6) if value is not None else None}


def item_rest(columns, totals, i):
    n = len(totals)
    if len(columns)<2:
        return measure(n,"too_few_items")
    if n<MIN_ITEM_REST:
        return measure(n,"small_n")
    values = columns[i]
    x, x2 = centered(values)
    if x2==0:
        return measure(n,"no_item_variance")
    y, y2 = centered([total-value for total,value in zip(totals,values)])
    if y2==0:
        return measure(n,"no_rest_variance")
    return measure(n,value=fsum(a*b for a,b in zip(x,y))/sqrt(x2*y2))


def alpha(columns, totals):
    n, k = len(totals), len(columns)
    if k<3:
        return measure(n,"too_few_items")
    if n<MIN_ALPHA:
        return measure(n,"small_n")
    _, total_ss = centered(totals)
    if total_ss==0:
        return measure(n,"no_total_variance")
    return measure(n,value=k/(k-1)*(1-fsum(centered(values)[1] for values in columns)/total_ss))


def option_rates(item, cases, answered):
    if item["type"]=="brief":
        return []
    selected = Counter(index for case in cases for index in case["answers"].get(item["id"],[]))
    return [{"index": index, "label": chr(65+index), "text": option, "key": index in item["answer"],
             "selected": selected[index] if answered>=MIN_DESCRIPTIVE else None,
             "n": answered, "rate": round(selected[index]/answered,6) if answered>=MIN_DESCRIPTIVE else None}
            for index,option in enumerate(item["options"])]


def full_credit(item, scores):
    n = len(scores)
    if item["type"]=="brief":
        return {"successes":None,"n":n,"rate":None,"interval":None,"reason":"partial_credit"}
    successes = scores.count(item["points"])
    return {"successes":successes if n>=MIN_DESCRIPTIVE else None, "n":n,
            "rate":round(successes/n,6) if n>=MIN_DESCRIPTIVE else None,
            "interval":wilson(successes,n) if n>=MIN_WILSON else None,
            "reason":None if n>=MIN_WILSON else "small_n"}


def flags_for(item):
    code_detail = []
    statistic = item["item_rest"]
    interval = item["full_credit"]["interval"]
    if statistic["value"] is not None:
        if statistic["value"]<=-0.2:
            code_detail.append(("inverse",{"r":statistic["value"],"n":statistic["n"]}))
        elif statistic["value"]<0.15:
            code_detail.append(("low_rest",{"r":statistic["value"],"n":statistic["n"]}))
    if statistic["reason"]=="no_item_variance":
        code_detail.append(("flat",{"n":statistic["n"]}))
    if interval is not None:
        if interval["upper"]<0.40:
            code_detail.append(("low",interval))
        elif interval["lower"]>0.80:
            code_detail.append(("high",interval))
    weak = [option["label"] for option in item["options"] if not option["key"] and
            option["n"]>=MIN_DISTRACTOR and option["rate"]<=0.05]
    if weak:
        code_detail.append(("distractor",{"options":weak,"n":item["n_answered"]}))
    return [{"code":code,"priority":FLAG_RULES[code][0],"title":FLAG_RULES[code][1],
             "action":FLAG_RULES[code][2],"detail":detail} for code,detail in
            sorted(code_detail,key=lambda row:FLAG_RULES[row[0]][0])]


def analyze(items, cases):
    """All cases are finished. Stored blanks carry scored zero; absent scores are pending."""
    keys = [item["id"] for item in items]
    complete = [[case["scores"][key]["points"] for key in keys] for case in cases
                if all(key in case["scores"] for key in keys)]
    columns = list(zip(*complete)) if complete else [() for _ in keys]
    totals = [sum(row) for row in complete]
    observations = []
    for i,item in enumerate(items):
        key = item["id"]
        scores = [case["scores"][key]["points"] for case in cases if key in case["scores"]]
        n = len(scores)
        answered = sum(bool(case["answers"].get(key)) for case in cases)
        points = item["points"]
        mean = fsum(scores)/n if n>=MIN_DESCRIPTIVE else None
        observed = {**{name:item[name] for name in ("id","type","points")}, "n_graded":n,
                    "n_answered":answered,"n_blank":len(cases)-answered,"n_pending":len(cases)-n,
                    "mean_score":round(mean,6) if mean is not None else None,
                    "score_rate":round(mean/points,6) if mean is not None else None,
                    "full_credit":full_credit(item,scores),"item_rest":item_rest(columns,totals,i),
                    "options":option_rates(item,cases,answered)}
        observed["flags"] = flags_for(observed)
        observations.append(observed)
    return {"items":observations,"complete_n":len(complete),"alpha":alpha(columns,totals),"finished_n":len(cases)}


def items_for(paper):
    material = paper["snapshot"]["blueprint"]["material_id"]
    for section in paper["snapshot"]["sections"]:
        for item in section["items"]:
            yield {**{field:item[field] for field in ("stem","type","options","answer")},
                   "section":section["title"],"points":section["points"],
                   "source":{"material_id":material,"point_id":item.get("point_id"),"quote":item.get("quote"),
                             "chapter_title":item.get("chapter_title"),"locator":item.get("locator"),
                             "question_id":item["question_id"],"question_version":item["question_version"]}}


def csv_field(value):
    if isinstance(value,str) and normalize("NFKC",value).lstrip().startswith(("=","+","-","@")):
        return "'"+value
    return value


def export_csv(report):
    handle = io.StringIO()
    writer = csv.writer(handle)
    writer.writerow(["记录类型","场次","卷务版本","观察时间UTC","题号","题型","值或计数","分母","原因或备注","区间下界","区间上界"])
    context = [csv_field(report["session"]["title"]), "V"+str(report["paper"]["version"]), report["observed_at"]]
    def row(kind,item,measure_value,n,reason=None,band=None):
        writer.writerow([kind,*context,item["id"] if item else None,item["type"] if item else None,measure_value,n,
                         REASONS.get(reason,reason),band["lower"] if band else None,band["upper"] if band else None])
    cohort = report["cohort"]
    row("已交卷",None,report["finished_n"],cohort["roster"],METHOD)
    row("到时收卷",None,cohort["deadline"],report["finished_n"])
    row("缺考",None,cohort["absent"],cohort["roster"])
    row("完整评分",None,report["complete_n"],report["finished_n"])
    row("待批简答卷",None,cohort["partial"],report["finished_n"])
    alpha_result = report["alpha"]
    row("原始α",None,alpha_result["value"],alpha_result["n"],alpha_result["reason"])
    for item in report["items"]:
        row("已作答",item,item["n_answered"],report["finished_n"])
        row("平均原始得分",item,item["mean_score"],item["n_graded"],"small_n" if item["mean_score"] is None else None)
        row("平均得分率",item,item["score_rate"],item["n_graded"],"small_n" if item["score_rate"] is None else None)
        row("空白",item,item["n_blank"],report["finished_n"])
        row("待评分",item,item["n_pending"],report["finished_n"])
        full = item["full_credit"]
        row("满分比例",item,full["rate"],full["n"],full["reason"],full["interval"])
        if full["successes"] is not None:
            row("满分份数",item,full["successes"],full["n"])
        rest = item["item_rest"]
        row("题目-其余总分相关",item,rest["value"],rest["n"],rest["reason"])
        for option in item["options"]:
            row("选项选择计数",item,option["selected"],option["n"],option["label"]+(" · 答案键" if option["key"] else ""))
        for flag in item["flags"]:
            row("复核提示",item,flag["priority"],None,flag["title"])
    return handle.getvalue().encode("utf-8-sig")


def agent_summary(report):
    """Pseudonym-free numeric packet with an explicit minimum cohort."""
    if report["finished_n"]<10:
        raise Conflict("至少需要 10 份交卷才能导出智能体摘要。")
    items = []
    for row in report["items"]:
        score_n, rest = row["n_graded"],row["item_rest"]
        items.append({"slot":int(row["id"]),"scored_n":score_n,
                      "mean_fraction":row["score_rate"] if score_n>=10 else None,
                      "full_n":row["full_credit"]["successes"] if score_n>=10 else None,
                      "rest_n":rest["n"],"rest_r":rest["value"] if rest["n"]>=10 else None})
    reliability = report["alpha"]
    return {"schema":"question-studio.exam-quality-summary.v1","submitted":report["finished_n"],"items":items,
            "reliability":{"complete_n":reliability["n"],"alpha":reliability["value"] if reliability["n"]>=10 else None}}


def report_digest(report):
    payload = {key:value for key,value in report.items() if key not in ("digest","observed_at")}
    body = json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    return sha256(body.encode()).hexdigest()


class ExamQuality:
    def __init__(self, exams):
        self.exams = exams
        self.store = exams.store
        with self.store.db() as con:
            con.executescript(SCHEMA)

    @staticmethod
    def _snapshots(con, key):
        return [{"id":row["id"],"created":iso(row["created"]),"digest":row["digest"]} for row in con.execute(
            "SELECT id,created,digest FROM quality_snapshots WHERE session_id=? ORDER BY created DESC,rowid DESC",(key,))]

    def closed_cohort(self, con, key):
        record = self.exams._record(con,key)
        now = self.exams.now()
        if now<record["closes_at"]:
            raise Conflict("关场后可读取测验诊断。")
        paper = self.exams.assessments._load_paper(con,record["paper_id"],record["paper_version"])
        roster = Counter()
        cases = []
        for row in con.execute("""SELECT p.*,e.started_at,e.finish_reason FROM exam_seats e
                JOIN practice_attempts p ON p.id=e.attempt_id WHERE e.session_id=?
                AND p.paper_id=? AND p.paper_version=? ORDER BY e.position""",(key,record["paper_id"],record["paper_version"])):
            roster["roster"] += 1
            if row["started_at"] is None:
                roster["absent"] += 1
                continue
            reason = row["finish_reason"]
            if row["state"]=="draft":
                row,seat = self.exams.gate(con,row,now)
                reason = seat["finish_reason"]
            if row["state"] not in ("submitted","released"):
                continue
            roster[reason] += 1
            cases.append({"id":row["id"],"state":row["state"],"revision":row["revision"],
                          "released":row["released"],"finish_reason":reason,
                          "answers":json.loads(row["answers"]),"scores":json.loads(row["scores"])})
        return record,paper,now,roster,cases

    def _live(self, con, key):
        record,paper,now,roster,cases = self.closed_cohort(con,key)
        frozen = [{"id":str(i),**item} for i,item in enumerate(items_for(paper),1)]
        result = analyze(frozen,cases)
        for observed,item in zip(result["items"],frozen):
            observed.update({field:item[field] for field in ("stem","section","source")})
        report = {"method":METHOD,"limits":{"descriptive":MIN_DESCRIPTIVE,"wilson":MIN_WILSON,
                  "item_rest":MIN_ITEM_REST,"alpha":MIN_ALPHA,"alpha_items":3,"distractor":MIN_DISTRACTOR},
                  "session":{"id":key,"title":record["title"],"closes_at":iso(record["closes_at"])},
                  "paper":paper_summary(paper),**result,
                  "cohort":{**{field:roster[field] for field in ("roster","absent","manual","deadline")},
                            "partial":result["finished_n"]-result["complete_n"]}}
        return {**report,"digest":report_digest(report),"observed_at":iso(now)}

    def report(self, key, snapshot=None):
        with self.store.db() as con:
            con.execute("BEGIN" if snapshot else "BEGIN IMMEDIATE")
            if snapshot:
                row = con.execute("SELECT id,created,digest,body FROM quality_snapshots WHERE session_id=? AND id=?",(key,snapshot)).fetchone()
                if row is None:
                    raise KeyError("找不到这份诊断快照。")
                body = json.loads(row["body"])
                if body.get("digest")!=row["digest"] or report_digest(body)!=row["digest"] or body.get("session",{}).get("id")!=key:
                    raise Conflict("诊断快照校验失败。")
                report = {**body,"snapshot":{"id":row["id"],"created":iso(row["created"])}}
            else:
                report = self._live(con,key)
            return {**report,"snapshots":self._snapshots(con,key)}

    def freeze(self, key, digest):
        if not isinstance(digest,str) or len(digest)!=64:
            raise ValueError("需提供当前报告的诊断指纹。")
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            report = self._live(con,key)
            stale = digest!=report["digest"]
            if not stale:
                existing = con.execute("SELECT id FROM quality_snapshots WHERE session_id=? AND digest=?",(key,digest)).fetchone()
                snapshot = existing["id"] if existing else uuid.uuid4().hex
                if not existing:
                    con.execute("INSERT INTO quality_snapshots VALUES (?,?,?,?,?)",
                                (snapshot,key,digest,self.exams.now(),json.dumps(report,ensure_ascii=False)))
        if stale:
            raise Conflict("评分或统计已更新，请刷新诊断后再保存快照。")
        return self.report(key,snapshot)
