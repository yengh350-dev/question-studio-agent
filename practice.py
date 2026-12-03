"""Local practice attempts on frozen versions, and teacher-owned marking."""
from collections import Counter
from hashlib import sha256
import json
import secrets
import uuid

from assessments import line, number
from store import Conflict, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS practice_attempts (
  id TEXT PRIMARY KEY, paper_id TEXT NOT NULL, paper_version INTEGER NOT NULL,
  alias TEXT NOT NULL, alias_key TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
  state TEXT NOT NULL CHECK (state IN ('draft','submitted','released')),
  revision INTEGER NOT NULL, answers TEXT NOT NULL, scores TEXT NOT NULL,
  created TEXT NOT NULL, updated TEXT NOT NULL, submitted TEXT, released TEXT,
  FOREIGN KEY (paper_id, paper_version) REFERENCES assessment_versions(paper_id, version),
  UNIQUE (paper_id, paper_version, alias_key));
CREATE INDEX IF NOT EXISTS practice_paper_attempts ON practice_attempts(paper_id, paper_version, updated);
CREATE TABLE IF NOT EXISTS practice_events (
  id INTEGER PRIMARY KEY, attempt_id TEXT NOT NULL REFERENCES practice_attempts(id),
  action TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS practice_attempt_events ON practice_events(attempt_id,id);
"""
PAPER_FIELDS = ("id", "version", "title")
QUESTION_FIELDS = ("stem", "type", "options")
TEACHER_FIELDS = ("answer", "explanation", "quote", "locator", "chapter_title", "knowledge", "question_version", "difficulty")
TOKEN_SIZE = 43


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def token_digest(value):
    return sha256(value.encode("ascii")).hexdigest()


def questions_for(paper, teacher=False):
    questions = []
    for section in paper["snapshot"]["sections"]:
        for question in section["items"]:
            fields = QUESTION_FIELDS + TEACHER_FIELDS if teacher else QUESTION_FIELDS
            questions.append({**{key: question[key] for key in fields if key in question},
                              "id": str(len(questions) + 1), "section": section["title"], "points": section["points"]})
    return questions


def paper_summary(paper):
    blueprint = paper["snapshot"]["blueprint"]
    return {**{key: paper[key] for key in PAPER_FIELDS},
            **{key: blueprint[key] for key in ("duration", "question_count", "total_points")}}


def checked_answer(question, value):
    if question["type"] == "brief":
        if not isinstance(value, str) or len(value) > 2400:
            raise ValueError("简答内容最多 2400 字。")
        return value.strip()
    size = len(question["options"])
    limit = size if question["type"] == "multiple" else 1
    if (not isinstance(value, list) or len(value) > limit
            or any(type(idx) is not int or not 0 <= idx < size for idx in value)
            or len(set(value)) != len(value)):
        raise ValueError("答案选项无效。")
    return sorted(value)


def grading_scores(questions, answers):
    scores = {}
    for item in questions:
        key = item["id"]
        response = answers.get(key)
        if item["type"] == "brief" and response:
            continue
        scores[key] = {
            "points": item["points"] if response and response == sorted(item["answer"]) else 0,
            "method": "blank" if not response else "auto",
        }
    return scores


def results(scores, count):
    return {"graded": len(scores), "pending": count - len(scores),
            "points": sum(score["points"] for score in scores.values())}


class Practice:
    def __init__(self, store, assessments):
        self.store = store
        self.assessments = assessments
        self.exams = None
        with store.db() as con:
            con.executescript(SCHEMA)

    @staticmethod
    def _row(con, key):
        row = con.execute("SELECT * FROM practice_attempts WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError("找不到作答记录。")
        return row

    @staticmethod
    def _student_row(con, credential):
        if (not isinstance(credential, str) or len(credential) != TOKEN_SIZE
                or not credential.isascii()
                or any(not (char.isalnum() or char in "-_") for char in credential)):
            raise KeyError("作答链接无效或已更换。")
        row = con.execute("SELECT * FROM practice_attempts WHERE token_hash=?", (token_digest(credential),)).fetchone()
        if row is None:
            raise KeyError("作答链接无效或已更换。")
        return row

    def _paper(self, con, row):
        return self.assessments._load_paper(con, row["paper_id"], row["paper_version"])

    @staticmethod
    def _version(row, request):
        supplied = number(request.get("revision"), 1, 2**31 - 1, "作答修订号")
        if supplied != row["revision"]:
            raise Conflict("此记录已在另一个页面更新。请重新载入后继续。")

    @staticmethod
    def _event(con, row, action, body, timestamp):
        con.execute("INSERT INTO practice_events(attempt_id,action,body,created) VALUES (?,?,?,?)",
                    (row["id"], action, encode(body), timestamp))

    @staticmethod
    def _overview(row, count):
        scores = json.loads(row["scores"])
        return {**{key: row[key] for key in ("id", "alias", "state", "revision", "updated", "submitted", "released")},
                "answered": len(json.loads(row["answers"])),
                "result": results(scores, count) if row["state"] != "draft" else None}

    def _view(self, con, row, teacher=False):
        paper = self._paper(con, row)
        questions = questions_for(paper, teacher)
        summary = self._overview(row, len(questions))
        body = {**summary, "paper": paper_summary(paper), "items": questions, "answers": json.loads(row["answers"])}
        if teacher or row["state"] == "released":
            body["marks"] = json.loads(row["scores"])
        else:
            body["result"] = None
        if teacher:
            recent = con.execute("""
                SELECT action,body,created FROM practice_events WHERE attempt_id=?
                ORDER BY id DESC LIMIT 80
            """, (row["id"],))
            body["history"] = [{**dict(event), "body": json.loads(event["body"])} for event in recent]
            seat = self.exams.seat(con,row["id"]) if self.exams else None
            if seat is not None:
                body["exam"] = {"id":seat["session_id"],"title":seat["title"]}
        return body

    def create(self, request):
        paper_id = line(request.get("paper_id"), "试卷编号", 64)
        version = number(request.get("paper_version"), 1, 2**31 - 1, "试卷版本")
        alias = line(request.get("alias"), "考生代号", 32)
        if any(ord(char) < 32 for char in alias):
            raise ValueError("考生代号仅接受可见字符。")
        key, credential, timestamp = uuid.uuid4().hex, secrets.token_urlsafe(32), now()
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            paper = self.assessments._load_paper(con, paper_id, version)
            only_individual = " AND NOT EXISTS(SELECT 1 FROM exam_seats WHERE attempt_id=practice_attempts.id)" if self.exams else ""
            count = con.execute("SELECT COUNT(*) FROM practice_attempts WHERE paper_id=? AND paper_version=?"+only_individual,
                                (paper_id, version)).fetchone()[0]
            if count >= 500:
                raise Conflict("该试卷版本已达到本地工作台 500 条作答上限。")
            if con.execute("SELECT 1 FROM practice_attempts WHERE paper_id=? AND paper_version=? AND alias_key=?",
                           (paper_id, version, alias.casefold())).fetchone():
                raise Conflict("此试卷版本已有同名代号。请选择不同代号，或重新生成已有作答的链接。")
            con.execute("""
                INSERT INTO practice_attempts
                (id,paper_id,paper_version,alias,alias_key,token_hash,state,revision,answers,scores,created,updated)
                VALUES (?,?,?,?,?,?,'draft',1,'{}','{}',?,?)
            """, (key, paper_id, version, alias, alias.casefold(), token_digest(credential), timestamp, timestamp))
            row = self._row(con, key)
            self._event(con, row, "created", {}, timestamp)
            return {**self._overview(row, paper["snapshot"]["blueprint"]["question_count"]), "credential": credential}

    def teacher_attempt(self, key):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE" if self.exams else "BEGIN")
            row = self._row(con,key)
            if self.exams:
                row,_ = self.exams.gate(con,row,self.exams.now())
            return self._view(con,row,teacher=True)

    def student_attempt(self, credential):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE" if self.exams else "BEGIN")
            row,seat,instant = self._gate(con,credential)
            return self._student_packet(con,row,seat,instant)

    def _gate(self,con,credential):
        row = self._student_row(con,credential)
        if self.exams:
            instant = self.exams.now()
            row,seat = self.exams.gate(con,row,instant)
            return row,seat,instant
        return row,None,None

    def _student_packet(self,con,row,seat,instant):
        return self.exams.student_view(con,row,seat,instant) if seat is not None else self._view(con,row)

    def _submit_row(self,con,row,submitted,updated,reason,items=None):
        items = items if items is not None else questions_for(self._paper(con,row),teacher=True)
        answers=json.loads(row["answers"])
        scores=grading_scores(items,answers)
        con.execute("""UPDATE practice_attempts SET state='submitted',scores=?,revision=revision+1,submitted=?,updated=? WHERE id=?""",
                    (encode(scores),submitted,updated,row["id"]))
        if self.exams:
            con.execute("UPDATE exam_seats SET finish_reason=? WHERE attempt_id=?",(reason,row["id"]))
        action = "deadline" if reason=="deadline" else "submitted"
        self._event(con,row,action,{"answered":len(answers)},updated)
        return self._row(con,row["id"])

    def save(self, credential, request):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row,seat,instant = self._gate(con,credential)
            if row["state"]=="draft" and (seat is None or self.exams.phase(row,seat,instant)=="running"):
                self._version(row, request)
                item_id = request.get("item_id")
                item = next((q for q in questions_for(self._paper(con,row)) if q["id"]==item_id),None)
                if item is None:
                    raise ValueError("请指定当前试卷的题号。")
                response = checked_answer(item,request.get("response"))
                answers = json.loads(row["answers"])
                if response:
                    answers[item_id] = response
                else:
                    answers.pop(item_id,None)
                stamp = self.exams.stamp(instant) if seat is not None else now()
                con.execute("UPDATE practice_attempts SET answers=?,revision=revision+1,updated=? WHERE id=?",
                            (encode(answers),stamp,row["id"]))
                return self._student_packet(con,self._row(con,row["id"]),seat,instant)
        # Commit a triggered deadline receipt before rejecting the incoming answer.
        raise Conflict("当前时间无法保存作答。已交卷或到时的作答内容已锁定。")

    def submit(self, credential, request):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row,seat,instant = self._gate(con,credential)
            if row["state"] != "draft":
                return self._student_packet(con,row,seat,instant)
            if seat is not None and self.exams.phase(row,seat,instant)!="running":
                raise Conflict("尚未开始作答，当前无法交卷。")
            self._version(row, request)
            items = questions_for(self._paper(con, row), teacher=True)
            answers = json.loads(row["answers"])
            if len(answers) < len(items) and request.get("confirm_blanks") is not True:
                raise ValueError(f"还有 {len(items) - len(answers)} 题未作答，请确认是否交卷。")
            timestamp = self.exams.stamp(instant) if seat is not None else now()
            updated = self._submit_row(con,row,timestamp,timestamp,"manual",items)
            return self._student_packet(con,updated,self.exams.seat(con,row["id"]) if seat is not None else None,instant)

    def teacher_action(self, key, action, request):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, key)
            self._version(row, request)
            questions = questions_for(self._paper(con, row), teacher=True)
            scores = json.loads(row["scores"])
            timestamp = now()
            state, released = row["state"], row["released"]
            event = {}
            new_credential = None
            if action == "rotate":
                new_credential = secrets.token_urlsafe(32)
                con.execute("UPDATE practice_attempts SET token_hash=? WHERE id=?", (token_digest(new_credential), key))
            elif action == "mark":
                if state != "submitted":
                    raise Conflict("当前记录无法批阅。已发布的成绩需要先撤回。")
                item_key = request.get("item_id")
                question = next((q for q in questions if q["id"] == item_key), None)
                if question is None or question["type"] != "brief" or item_key not in json.loads(row["answers"]):
                    raise ValueError("请选择已提交有效回答的简答题。")
                points = number(request.get("points"), 0, question["points"], "批阅分数")
                feedback = request.get("feedback", "")
                if not isinstance(feedback, str) or len(feedback) > 800:
                    raise ValueError("评语最多 800 字。")
                prior = scores.get(item_key)
                scores[item_key] = {"points": points, "feedback": feedback.strip(), "method": "teacher"}
                event = {"item_id": item_key, "points": points, "previous_points": prior["points"] if prior else None}
            elif action == "release":
                if self.exams and self.exams.seat(con,key):
                    raise Conflict("场次成绩请在考试场次完成统一发布。")
                if state != "submitted" or len(scores) != len(questions):
                    raise Conflict("所有待批简答处理后才能发布成绩。")
                state, released = "released", timestamp
                event = {"points": results(scores, len(questions))["points"]}
            elif action == "reopen":
                if state != "released":
                    raise Conflict("只有已发布的成绩可撤回。")
                line(request.get("reason"), "撤回原因", 120)
                state, released = "submitted", None
                event = {"reason": request["reason"].strip()}
            else:
                raise KeyError("未知的批阅操作。")
            con.execute("""
                UPDATE practice_attempts SET scores=?,state=?,released=?,revision=revision+1,updated=? WHERE id=?
            """, (encode(scores), state, released, timestamp, key))
            self._event(con, row, action, event, timestamp)
            output = self._view(con, self._row(con, key), teacher=True)
            if new_credential:
                output["credential"] = new_credential
            return output

    def report(self, paper_id, version, session_id=None):
        if session_id and self.exams:
            session=self.exams.report(session_id)
            if (session["paper"]["id"],session["paper"]["version"])!=(paper_id,version):
                raise ValueError("场次与试卷版本不一致。")
        with self.store.db() as con:
            con.execute("BEGIN")
            paper = self.assessments._load_paper(con, paper_id, version)
            items = questions_for(paper)
            join = " LEFT JOIN exam_seats e ON e.attempt_id=p.id" if self.exams else ""
            scope = " AND e.session_id=? AND e.started_at IS NOT NULL" if self.exams and session_id else " AND e.attempt_id IS NULL" if self.exams else ""
            arguments=(paper_id,version,session_id) if self.exams and session_id else (paper_id,version)
            rows = list(con.execute("SELECT p.* FROM practice_attempts p"+join+
                " WHERE p.paper_id=? AND p.paper_version=?"+scope+" ORDER BY p.updated DESC,p.rowid DESC",arguments))
            attempts = [self._overview(row, len(items)) for row in rows]
            submitted = [(json.loads(row["answers"]), json.loads(row["scores"])) for row in rows if row["state"] != "draft"]
        summary = Counter(attempt["state"] for attempt in attempts)
        metrics = []
        for item in items:
            key = item["id"]
            marks = [scores[key]["points"] for _, scores in submitted if key in scores]
            responded = [answers[key] for answers, _ in submitted if key in answers]
            choices = Counter(choice for answer in responded for choice in answer) if item["type"] != "brief" else {}
            metrics.append({**item, "submitted": len(submitted), "answered": len(responded),
                            "graded": len(marks), "full_marks": sum(mark == item["points"] for mark in marks),
                            "score_mean": round(sum(marks) / len(marks), 2) if marks else None,
                            "choice_counts": [choices.get(idx, 0) for idx in range(len(item["options"]))]})
        return {"paper": paper_summary(paper), "attempts": attempts, "metrics": metrics,
                "counts": {**{state: summary[state] for state in ("draft", "submitted", "released")},
                           "waiting": sum(attempt["result"]["pending"] for attempt in attempts if attempt["result"]) },
                **({"session":{"id":session["id"],"title":session["title"]}} if session_id and self.exams else {})}
