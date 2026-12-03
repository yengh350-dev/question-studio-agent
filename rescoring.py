"""Teacher-only review of alternate scoring for one frozen objective item."""
from collections import Counter
import csv
from hashlib import sha256
import io
import json
import re
import uuid

from assessments import line, number
from exam_sessions import iso
from practice import checked_answer, paper_summary
from quality import csv_field, items_for
from store import Conflict

POLICIES = {"replace":"更换答案键","accept_alternate":"接受额外答案组合","full_credit":"已交卷全员满分"}
STATUSES = {"pending":"待决定","adopted":"已采纳","declined":"未采纳","superseded":"已由新版接替"}
METHOD = "objective-review-1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS rescoring_proposals (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES exam_sessions(id),
    slot INTEGER NOT NULL, request_id TEXT NOT NULL, request_digest TEXT NOT NULL,
    seal TEXT NOT NULL, report_digest TEXT NOT NULL, report TEXT NOT NULL,
    reason TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('pending','adopted','declined','superseded')),
    revision INTEGER NOT NULL, edition INTEGER, created INTEGER NOT NULL, decided INTEGER,
    UNIQUE(session_id,request_id), UNIQUE(session_id,slot,edition));
CREATE UNIQUE INDEX IF NOT EXISTS rescoring_current
    ON rescoring_proposals(session_id,slot) WHERE status='adopted';
CREATE TABLE IF NOT EXISTS rescoring_events (
    id INTEGER PRIMARY KEY, proposal_id TEXT NOT NULL REFERENCES rescoring_proposals(id),
    action TEXT NOT NULL, revision INTEGER NOT NULL, created INTEGER NOT NULL, note TEXT NOT NULL,
    related_proposal TEXT REFERENCES rescoring_proposals(id));
CREATE INDEX IF NOT EXISTS rescoring_stream ON rescoring_events(proposal_id,id);
"""


def content_hash(value):
    data = json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
    return sha256(data).hexdigest()


def checked_policy(body, item):
    policy = body.get("policy")
    if not isinstance(policy,str) or policy not in POLICIES:
        raise ValueError("请选择可用的计分口径。")
    if policy=="full_credit":
        if body.get("answer") not in (None,[]):
            raise ValueError("全员满分口径无需提交答案组合。")
        return policy,[]
    answer = checked_answer(item,body.get("answer"))
    if not answer:
        raise ValueError("请选出完整的备选答案组合。")
    if answer==sorted(item["answer"]):
        raise ValueError("备选答案与冻结答案相同。")
    return policy,answer


def mark_pairs(item,policy,answer,cases):
    original_key = sorted(item["answer"])
    slot, maximum = str(item["slot"]), item["points"]
    for case in cases:
        scores, response = case["scores"], sorted(case["answers"].get(slot,[]))
        if slot not in scores:
            raise Conflict("冻结客观题缺少原始计分，请先核对该场次数据。")
        old = scores[slot]["points"]
        accepted = response and (response==answer or (policy=="accept_alternate" and response==original_key))
        new = maximum if policy=="full_credit" or accepted else 0
        yield case,old,new,not response


def compare(item, policy, answer, cases):
    """Compute differences from original marks without restamping an attempt."""
    from_mark, to_mark = Counter(), Counter()
    cohorts = {key:Counter() for key in ("all","released","unreleased","complete","pending")}
    changes = Counter()
    released_changes = Counter()
    maximum = item["points"]
    for case,old,new,blank in mark_pairs(item,policy,answer,cases):
        delta = new-old
        named = "raises" if delta>0 else "lowers" if delta<0 else "unchanged"
        released = case["state"]=="released"
        complete = case["complete"]
        for group in ("all","released" if released else "unreleased","complete" if complete else "pending"):
            counters = cohorts[group]
            counters.update({"n":1,named:1,"baseline_full":int(old==maximum),"scenario_full":int(new==maximum),
                             "delta_total":delta,"blank":int(blank)})
        changes[delta] += 1
        if released:
            released_changes[delta] += 1
        if complete:
            total = sum(value["points"] for value in case["scores"].values())
            from_mark[total] += 1
            to_mark[total+delta] += 1
    fields = ("n","raises","lowers","unchanged","baseline_full","scenario_full","delta_total","blank")
    result = {key:{name:group[name] for name in fields} for key,group in cohorts.items()}
    complete_n = result["complete"]["n"]
    result["complete"].update({"mean_before":round(sum(score*n for score,n in from_mark.items())/complete_n,4) if complete_n else None,
                               "mean_after":round(sum(score*n for score,n in to_mark.items())/complete_n,4) if complete_n else None})
    return {**result,"distribution":[{"delta":delta,"n":changes[delta],"released":released_changes[delta]} for delta in sorted(changes)],
            "complete_scores":[{"points":points,"before":from_mark[points],"after":to_mark[points]}
                               for points in sorted(from_mark.keys()|to_mark.keys())]}


def export_csv(record):
    handle = io.StringIO()
    writer = csv.writer(handle)
    report = record["report"]
    writer.writerow(["用途","校正单","修订","校正记录版","状态","试卷版本","题号","计分口径","口径指纹"])
    writer.writerow(["教师复核汇总",record["id"],record["revision"],record["edition"],STATUSES[record["status"]],
                     report["paper"]["version"],report["item"]["slot"],POLICIES[report["rule"]["policy"]],report["seal"]])
    writer.writerow([])
    writer.writerow(["样本范围","样本数","加分","减分","不变","原口径满分","备选口径满分","净分差","空白"])
    for key,label in [("all","已交卷"),("released","原成绩已发布"),("unreleased","原成绩未发布"),
                      ("complete","完整评分"),("pending","仍待简答评分")]:
        stats = report["impact"][key]
        writer.writerow([label,*[stats[name] for name in ("n","raises","lowers","unchanged","baseline_full","scenario_full","delta_total","blank")]])
    writer.writerow([])
    writer.writerow(["分差","人数","原成绩已发布人数"])
    for group in report["impact"]["distribution"]:
        writer.writerow([group["delta"],group["n"],group["released"]])
    writer.writerow([])
    writer.writerow(["完整卷总分","原口径人数","备选口径人数"])
    for group in report["impact"]["complete_scores"]:
        writer.writerow([group["points"],group["before"],group["after"]])
    return handle.getvalue().encode("utf-8-sig")


def agent_summary(record):
    report = record["report"]
    all_rows, released, complete = (report["impact"][name] for name in ("all","released","complete"))
    if all_rows["n"]<5:
        raise Conflict("至少需要 5 份交卷才能导出智能体摘要。")
    return {"schema_version":"exam-rescore-impact.v1","policy":report["rule"]["policy"],
            "up":all_rows["raises"],"down":all_rows["lowers"],"unchanged":all_rows["unchanged"],
            "released_changed":released["raises"]+released["lowers"],"complete":complete["n"],"submitted":all_rows["n"]}


class ExamRescoring:
    def __init__(self, quality):
        self.quality = quality
        self.store = quality.store
        with self.store.db() as con:
            con.executescript(SCHEMA)

    @staticmethod
    def _summary(row):
        return {**{name:row[name] for name in ("id","slot","status","revision","edition")},
                "created":iso(row["created"]),"decided":iso(row["decided"])}

    @staticmethod
    def _record(con, session, key):
        row = con.execute("SELECT * FROM rescoring_proposals WHERE session_id=? AND id=?",(session,key)).fetchone()
        if row is None:
            raise KeyError("找不到这份计分复核记录。")
        return row

    @staticmethod
    def _active(con,session,slot):
        return con.execute("SELECT * FROM rescoring_proposals WHERE session_id=? AND slot=? AND status='adopted'",
                           (session,slot)).fetchone()

    def _source(self,con,session):
        record,paper,now,roster,cases = self.quality.closed_cohort(con,session)
        items = {i:{"slot":i,**item} for i,item in enumerate(items_for(paper),1)}
        for case in cases:
            case["complete"] = all(str(slot) in case["scores"] for slot in items)
        return items, {"id":session,"title":record["title"],"closes_at":iso(record["closes_at"])}, paper_summary(paper), now, roster, cases

    @staticmethod
    def _paper_item(items, slot):
        item = items.get(slot)
        if item is None:
            raise ValueError("请选择此冻结卷的题号。")
        if item["type"]=="brief":
            raise ValueError("简答题请在场次批阅中人工复核。")
        return item

    @staticmethod
    def _seal(item, session, paper, cases,rule):
        # Do not include feedback, invited-link changes, or other text unrelated to scoring.
        basis = [(case["id"],case["state"],case["released"],case["finish_reason"],case["answers"].get(str(item["slot"]),[]),
                  {key:mark["points"] for key,mark in case["scores"].items()}) for case in cases]
        return content_hash([METHOD,session["id"],paper["id"],paper["version"],item,basis,rule])

    def _preview(self,source,body):
        items,session,paper,now,roster,cases = source
        slot = number(body.get("slot"),1,50,"卷面题号")
        item = self._paper_item(items,slot)
        policy, answer = checked_policy(body,item)
        rule = {"policy":policy,"answer":answer}
        return {"method":METHOD,"session":session,"paper":paper,"item":item,"rule":rule,
                "seal":self._seal(item,session,paper,cases,rule),"observed_at":iso(now),
                "cohort":{key:roster[key] for key in ("roster","absent","manual","deadline")},
                "impact":compare(item,policy,answer,cases)}

    @staticmethod
    def _event(con,key,action,rev,when,note,related=None):
        con.execute("INSERT INTO rescoring_events(proposal_id,action,revision,created,note,related_proposal) VALUES (?,?,?,?,?,?)",
                    (key,action,rev,when,note,related))

    def _detail(self,con,row,source):
        report = json.loads(row["report"])
        if content_hash(report)!=row["report_digest"] or report["seal"]!=row["seal"]:
            raise Conflict("此计分复核记录校验失败。")
        items, session, paper, _, _,cases = source
        item = self._paper_item(items,row["slot"])
        active = self._active(con,row["session_id"],row["slot"])
        history = [{**dict(event),"created":iso(event["created"])} for event in con.execute(
            """SELECT action,revision,created,note,related_proposal
               FROM rescoring_events WHERE proposal_id=? ORDER BY id DESC""",(row["id"],))]
        return {**self._summary(row),"reason":row["reason"],"report":report,"events":history,
                "current_seal":row["seal"]==self._seal(item,session,paper,cases,report["rule"]),
                "active":self._summary(active) if active is not None else None}

    def catalog(self,session):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            items, session_info, paper, _, roster, _ = self._source(con,session)
            rows = con.execute("SELECT * FROM rescoring_proposals WHERE session_id=? ORDER BY created DESC,rowid DESC",(session,))
            return {"session":session_info,"paper":paper,"items":[item for item in items.values() if item["type"]!="brief"],
                    "cohort":{name:roster[name] for name in ("roster","absent","manual","deadline")},
                    "proposals":[self._summary(row) for row in rows]}

    def preview(self,session,body):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            return self._preview(self._source(con,session),body)

    def create(self,session,body):
        request_id = line(body.get("request_id"),"复核请求编号",64)
        if not re.fullmatch(r"[A-Za-z0-9_-]{12,64}",request_id):
            raise ValueError("复核请求编号格式无效。")
        reason = line(body.get("reason"),"发起依据",500)
        seal = body.get("seal")
        if not isinstance(seal,str) or not re.fullmatch("[a-f0-9]{64}",seal):
            raise ValueError("请先试算并提供有效的样本指纹。")
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            source = self._source(con,session)
            report = self._preview(source,body)
            digest = content_hash([report["item"]["slot"],report["rule"],seal,reason])
            old = con.execute("SELECT * FROM rescoring_proposals WHERE session_id=? AND request_id=?",(session,request_id)).fetchone()
            if old is not None:
                if old["request_digest"]!=digest:
                    raise Conflict("该复核编号已用于不同方案。")
                return self._detail(con,old,source)
            if report["seal"]!=seal:
                raise Conflict("交卷、评分或发布状态已变化，请重新试算。")
            key, now = uuid.uuid4().hex, source[3]
            con.execute("""INSERT INTO rescoring_proposals
                (id,session_id,slot,request_id,request_digest,seal,report_digest,report,reason,status,revision,created)
                VALUES (?,?,?,?,?,?,?,?,?,'pending',1,?)""",(key,session,report["item"]["slot"],request_id,digest,seal,
                content_hash(report),json.dumps(report,ensure_ascii=False),reason,now))
            self._event(con,key,"filed",1,now,reason)
            return self._detail(con,self._record(con,session,key),source)

    def detail(self,session,key):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            return self._detail(con,self._record(con,session,key),self._source(con,session))

    def seat_ledger(self,session,key):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._record(con,session,key)
            if row["status"]!="adopted":
                raise Conflict("逐席核对单仅对当前已采纳版本开放。")
            source = self._source(con,session)
            entry = self._detail(con,row,source)
            if not entry["current_seal"]:
                raise Conflict("原评分或发布状态已变化，请重新试算并确认新版校正。")
            aliases = dict(con.execute("""SELECT p.id,p.alias FROM exam_seats e
                JOIN practice_attempts p ON p.id=e.attempt_id WHERE e.session_id=?""",(session,)))
            report,cases = entry["report"],source[-1]
            policy,answer = report["rule"]["policy"],report["rule"]["answer"]
            slot = report["item"]["slot"]
            pairs = list(mark_pairs(report["item"],policy,answer,cases))
            pairs.sort(key=lambda pair:(pair[1]==pair[2],pair[0]["state"]!="released"))
            handle = io.StringIO()
            writer = csv.writer(handle)
            writer.writerow([f"教师本地核对 · 校正 V{entry['edition']} · 本表仅供核对，原发布成绩以场次记录为准"])
            writer.writerow(["考生代号","卷面题号","原题分","备选题分","分差","原成绩已发布","原卷面总分","备选卷面总分"])
            for case,old,new,_ in pairs:
                delta = new-old
                total = sum(value["points"] for value in case["scores"].values()) if case["complete"] else None
                writer.writerow([csv_field(aliases[case["id"]]),slot,old,new,delta,
                                 "是" if case["state"]=="released" else "否",total,
                                 total+delta if total is not None else None])
            return handle.getvalue().encode("utf-8-sig")

    def decide(self,session,key,body):
        expected = number(body.get("revision"),1,2**31-1,"复核修订号")
        decision = body.get("decision")
        if decision not in ("adopt","decline"):
            raise ValueError("请选择采纳或不采纳。")
        note = line(body.get("note"),"教师决定理由",500)
        replaces = body.get("replaces")
        if replaces is not None and (not isinstance(replaces,str) or not re.fullmatch("[a-f0-9]{32}",replaces)):
            raise ValueError("当前校正版本标识无效。")
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._record(con,session,key)
            if row["status"]!="pending" or row["revision"]!=expected:
                raise Conflict("该复核记录已经另行决定。请刷新档案。")
            source = self._source(con,session)
            record = self._detail(con,row,source)
            active = record["active"]
            edition, now = None,source[3]
            if decision=="adopt":
                if not record["current_seal"]:
                    raise Conflict("原评分或发布状态已经变化，请用当前数据重新开单。")
                if replaces != (active["id"] if active else None):
                    raise Conflict("同题的已采纳方案已变化，请刷新并确认替换版本。")
                previous = con.execute("SELECT MAX(edition) FROM rescoring_proposals WHERE session_id=? AND slot=?",
                                       (session,row["slot"])).fetchone()[0]
                edition = (previous or 0)+1
                if active:
                    con.execute("UPDATE rescoring_proposals SET status='superseded',revision=revision+1 WHERE id=?",(replaces,))
                    self._event(con,replaces,"superseded",active["revision"]+1,now,"同题采用新版校正记录。",key)
            status = "adopted" if decision=="adopt" else "declined"
            con.execute("UPDATE rescoring_proposals SET status=?,revision=revision+1,edition=?,decided=? WHERE id=?",(status,edition,now,key))
            self._event(con,key,status,expected+1,now,note,replaces if decision=="adopt" else None)
            return self._detail(con,self._record(con,session,key),source)
