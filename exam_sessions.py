"""Local classroom sessions with authoritative opening and submission deadlines."""
from collections import Counter
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
import re
import secrets
import time
from unicodedata import normalize
import uuid

from assessments import line, number
from practice import encode, paper_summary, token_digest
from store import Conflict

SCHEMA = """
CREATE TABLE IF NOT EXISTS exam_sessions (
  id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, request_digest TEXT NOT NULL,
  paper_id TEXT NOT NULL, paper_version INTEGER NOT NULL,
  title TEXT NOT NULL, opens_at INTEGER NOT NULL, closes_at INTEGER NOT NULL,
  duration_minutes INTEGER NOT NULL, created INTEGER NOT NULL,
  FOREIGN KEY(paper_id,paper_version) REFERENCES assessment_versions(paper_id,version));
CREATE TABLE IF NOT EXISTS exam_seats (
  session_id TEXT NOT NULL REFERENCES exam_sessions(id),
  attempt_id TEXT PRIMARY KEY REFERENCES practice_attempts(id),
  position INTEGER NOT NULL, started_at INTEGER, deadline INTEGER, finish_reason TEXT);
CREATE INDEX IF NOT EXISTS exam_seats_session ON exam_seats(session_id,position);
"""
MAX_ROSTER = 120


def iso(seconds):
    return datetime.fromtimestamp(seconds,timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z") if seconds is not None else None


def timestamp(value, label):
    if not isinstance(value,str) or len(value)>40 or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.0{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",value):
        raise ValueError(f"{label}须为含时区的完整时间。")
    try:
        resolved = datetime.fromisoformat(value.replace("Z","+00:00"))
        if not 2000<=resolved.year<=2100:
            raise ValueError()
        return int(resolved.timestamp())
    except (ValueError, OverflowError) as failure:
        raise ValueError(f"{label}日期无效。") from failure


def aliases_for(raw):
    if not isinstance(raw,list) or not 1<=len(raw)<=MAX_ROSTER:
        raise ValueError(f"请填写 1 至 {MAX_ROSTER} 个考生代号。")
    aliases=[line(value,"考生代号",32) for value in raw]
    keys=[normalize("NFKC",alias).casefold() for alias in aliases]
    if len(set(keys))!=len(keys):
        raise ValueError("同一场次中的考生代号须唯一。")
    if any(not char.isprintable() for alias in aliases for char in alias):
        raise ValueError("考生代号仅接受可见字符。")
    return list(zip(aliases,keys))


class ExamSessions:
    def __init__(self,store,assessments,practice,clock=time.time):
        self.store,self.assessments,self.practice = store,assessments,practice
        self.clock = clock
        with store.db() as con:
            con.executescript(SCHEMA)
        practice.exams = self

    def now(self):
        return int(self.clock())

    stamp = staticmethod(iso)

    @staticmethod
    def seat(con,attempt_id):
        return con.execute("""SELECT e.*,s.title,s.opens_at,s.closes_at,s.duration_minutes
          FROM exam_seats e JOIN exam_sessions s ON s.id=e.session_id WHERE e.attempt_id=?""",(attempt_id,)).fetchone()

    @staticmethod
    def _record(con,key):
        row = con.execute("SELECT * FROM exam_sessions WHERE id=?",(key,)).fetchone()
        if row is None:
            raise KeyError("找不到考试场次。")
        return row

    @staticmethod
    def phase(row,seat,instant):
        if row["state"]=="released":
            return "released"
        if row["state"]=="submitted":
            return "expired" if seat["finish_reason"]=="deadline" else "submitted"
        if seat["started_at"] is not None:
            return "running"
        if instant>=seat["closes_at"]:
            return "absent"
        return "waiting" if instant<seat["opens_at"] else "ready"

    def gate(self,con,row,instant,seat=None):
        seat = self.seat(con,row["id"]) if seat is None else seat
        if seat is not None and row["state"]=="draft" and seat["deadline"] is not None and instant>=seat["deadline"]:
            self.practice._submit_row(con,row,iso(seat["deadline"]),iso(instant),"deadline")
            row = self.practice._row(con,row["id"])
            seat = self.seat(con,row["id"])
        return row,seat

    def student_view(self,con,row,seat,instant):
        if seat is None:
            return self.practice._view(con,row)
        phase = self.phase(row,seat,instant)
        if phase in ("waiting","ready","absent"):
            paper=self.practice._paper(con,row)
            body={**self.practice._overview(row,paper["snapshot"]["blueprint"]["question_count"]),
                  "paper":paper_summary(paper),"items":[],"answers":{},"result":None}
        else:
            body=self.practice._view(con,row)
        body["exam"]={"title":seat["title"],"phase":phase,"server_now":iso(instant),"opens_at":iso(seat["opens_at"]),
                      "closes_at":iso(seat["closes_at"]),"duration_minutes":seat["duration_minutes"],
                      "started_at":iso(seat["started_at"]),"deadline":iso(seat["deadline"]),"finish_reason":seat["finish_reason"]}
        return body

    def start(self,credential,request):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            instant = self.now()
            row = self.practice._student_row(con,credential)
            row,seat = self.gate(con,row,instant)
            if seat is None:
                raise ValueError("这条入口使用普通练习模式。")
            if seat["started_at"] is not None:
                return self.student_view(con,row,seat,instant)
            if self.phase(row,seat,instant)!="ready":
                raise Conflict("当前时间无法开始这场考试。")
            self.practice._version(row,request)
            deadline = min(instant+60*seat["duration_minutes"],seat["closes_at"])
            con.execute("UPDATE exam_seats SET started_at=?,deadline=? WHERE attempt_id=?",(instant,deadline,row["id"]))
            con.execute("UPDATE practice_attempts SET revision=revision+1,updated=? WHERE id=?",(iso(instant),row["id"]))
            self.practice._event(con,row,"started",{ "deadline":iso(deadline)},iso(instant))
            return self.student_view(con,self.practice._row(con,row["id"]),self.seat(con,row["id"]),instant)

    def _summary(self,con,record,instant):
        paper=self.assessments._load_paper(con,record["paper_id"],record["paper_version"])
        return {"id":record["id"],"title":record["title"],"paper":paper_summary(paper),"server_now":iso(instant),
                "opens_at":iso(record["opens_at"]),"closes_at":iso(record["closes_at"]),
                "duration_minutes":record["duration_minutes"],
                "phase":"scheduled" if instant<record["opens_at"] else "open" if instant<record["closes_at"] else "closed"}

    def _report(self,con,record,instant):
        result=self._summary(con,record,instant)
        ids=[seat["attempt_id"] for seat in con.execute(
            "SELECT attempt_id FROM exam_seats WHERE session_id=? ORDER BY position",(record["id"],))]
        queue=[]
        total=result["paper"]["question_count"]
        for key in ids:
            row,seat=self.gate(con,self.practice._row(con,key),instant)
            phase=self.phase(row,seat,instant)
            overview=self.practice._overview(row,total)
            queue.append({**overview,"phase":phase,"started_at":iso(seat["started_at"]),
                          "deadline":iso(seat["deadline"]),"finish_reason":seat["finish_reason"]})
        counters=Counter(entry["phase"] for entry in queue)
        result["counts"]={"roster":len(queue),"started":sum(row["started_at"] is not None for row in queue),
            "submitted":sum(counters[key] for key in ("submitted","expired","released")),
            "running":counters["running"],"absent":counters["absent"],"released":counters["released"],
            "pending_short":sum(row["result"]["pending"] for row in queue if row["result"]),
            "publishable":sum(row["state"]=="submitted" and row["result"]["pending"]==0 for row in queue)}
        result["seats"]=queue
        return result

    def create(self,request):
        rid=line(request.get("request_id"),"创建请求编号",64)
        if not re.fullmatch(r"[A-Za-z0-9_-]{12,64}",rid):
            raise ValueError("创建请求编号不符合格式。")
        pid=line(request.get("paper_id"),"试卷编号",64)
        version=number(request.get("paper_version"),1,2**31-1,"试卷版本")
        title=line(request.get("title"),"场次名称",80)
        opens,closes=timestamp(request.get("opens_at"),"开考时间"),timestamp(request.get("closes_at"),"关场时间")
        duration=number(request.get("duration_minutes"),1,240,"作答限时")
        candidates=aliases_for(request.get("aliases"))
        if not 1<=closes-opens<=31*86400:
            raise ValueError("关场须晚于开考，开放窗口最长 31 天。")
        digest=sha256(encode([pid,version,title,opens,closes,duration,candidates]).encode()).hexdigest()
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            instant=self.now()
            old=con.execute("SELECT * FROM exam_sessions WHERE request_id=?",(rid,)).fetchone()
            if old is not None:
                if old["request_digest"]!=digest:
                    raise Conflict("此创建请求已用于不同配置。")
                return {**self._report(con,old,instant),"created":False,"invitations":[]}
            if closes<=instant:
                raise ValueError("请选择尚未结束的考试窗口。")
            self.assessments._load_paper(con,pid,version)
            sid=uuid.uuid4().hex
            con.execute("INSERT INTO exam_sessions VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (sid,rid,digest,pid,version,title,opens,closes,duration,instant))
            invitations=[]
            for position,(alias,key) in enumerate(candidates):
                attempt,token=uuid.uuid4().hex,secrets.token_urlsafe(32)
                # The visible alias is independent of the internal uniqueness namespace.
                con.execute("""INSERT INTO practice_attempts
                    (id,paper_id,paper_version,alias,alias_key,token_hash,state,revision,answers,scores,created,updated)
                    VALUES (?,?,?,?,?,?,'draft',1,'{}','{}',?,?)""",
                    (attempt,pid,version,alias,"\x00"+sid+"\x00"+key,token_digest(token),iso(instant),iso(instant)))
                con.execute("INSERT INTO exam_seats(session_id,attempt_id,position) VALUES (?,?,?)",(sid,attempt,position))
                self.practice._event(con,self.practice._row(con,attempt),"invited",{},iso(instant))
                invitations.append({"id":attempt,"alias":alias,"credential":token})
            return {**self._report(con,self._record(con,sid),instant),"created":True,"invitations":invitations}

    def sessions(self):
        with self.store.db() as con:
            instant=self.now()
            records=con.execute("""SELECT s.*,p.title AS paper_title,
              (SELECT COUNT(*) FROM exam_seats WHERE session_id=s.id) AS roster
              FROM exam_sessions s JOIN assessment_papers p ON p.id=s.paper_id
              ORDER BY s.created DESC,s.rowid DESC""")
            return {"items":[{"id":r["id"],"title":r["title"],"paper_id":r["paper_id"],"paper_title":r["paper_title"],"paper_version":r["paper_version"],
                              "phase":"scheduled" if instant<r["opens_at"] else "open" if instant<r["closes_at"] else "closed",
                              "opens_at":iso(r["opens_at"]),"closes_at":iso(r["closes_at"]),"roster":r["roster"]} for r in records]}

    def report(self,key):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            return self._report(con,self._record(con,key),self.now())

    def publish(self,key,request):
        raw=request.get("seats")
        if not isinstance(raw,list) or not 1<=len(raw)<=MAX_ROSTER or any(not isinstance(item,dict) for item in raw):
            raise ValueError("请选择待发布成绩的考生。")
        chosen=[(line(row.get("id"),"座席编号",64), number(row.get("revision"),1,2**31-1,"作答修订号")) for row in raw]
        if len(set(key for key,_ in chosen))!=len(chosen):
            raise ValueError("同一考生不能重复发布。")
        # Settle the deadline in a separate transaction so a stale publish cannot roll back automatic submission.
        self.report(key)
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            instant=self.now()
            exam=self._record(con,key)
            if instant<exam["closes_at"]:
                raise Conflict("关场之后才能发布成绩。")
            for attempt,revision in chosen:
                row=self.practice._row(con,attempt)
                seat=self.seat(con,attempt)
                if seat is None or seat["session_id"]!=key:
                    raise ValueError("有作答不属于本场次。")
                self.practice._version(row,{"revision":revision})
                if row["state"]!="submitted":
                    raise Conflict("只有完成批阅的作答可发布。")
                n=self.practice._paper(con,row)["snapshot"]["blueprint"]["question_count"]
                marks=self.practice._overview(row,n)["result"]
                if marks["pending"]:
                    raise Conflict("请先完成所选考生的简答批阅。")
                con.execute("""UPDATE practice_attempts SET state='released',released=?,updated=?,revision=revision+1 WHERE id=?""",
                            (iso(instant),iso(instant),attempt))
                self.practice._event(con,row,"release",{"points":marks["points"],"session_id":key},iso(instant))
            return self._report(con,exam,instant)

    def csv(self,key):
        data=self.report(key)
        handle=io.StringIO()
        writer=csv.writer(handle)
        writer.writerow(["考生代号","场次状态","开答(UTC)","截止(UTC)","交卷(UTC)","交卷方式","已录分","满分","待批简答"])
        labels={"ready":"待开答","waiting":"待开考","running":"作答中","absent":"缺考",
                "expired":"到时收卷","submitted":"已交卷","released":"已发布"}
        for seat in data["seats"]:
            alias=seat["alias"]
            if normalize("NFKC",alias).lstrip().startswith(("=","+","-","@")):
                alias="'"+alias
            marks=seat["result"]
            writer.writerow([alias,labels[seat["phase"]],seat["started_at"],seat["deadline"],seat["submitted"],
                {"manual":"主动交卷","deadline":"到时收卷"}.get(seat["finish_reason"],""),
                marks["points"] if marks else "",data["paper"]["total_points"],marks["pending"] if marks else ""])
        return handle.getvalue().encode("utf-8-sig")
