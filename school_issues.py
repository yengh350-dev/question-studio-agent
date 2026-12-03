"""Retain the two files prepared for a class and identify them from a printed page."""
import json
import re
import secrets
import unicodedata

from school_papers import edition_view
from school_word import word_paper
from store import Conflict, now


class SchoolIssues:
    def __init__(self, store):
        self.store = store
        with store.db() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS school_issues (
                code TEXT PRIMARY KEY, paper TEXT NOT NULL REFERENCES school_papers(id),
                class_key TEXT NOT NULL, receipt TEXT NOT NULL,
                student_doc BLOB NOT NULL, teacher_doc BLOB NOT NULL, UNIQUE(paper, class_key))""")

    @staticmethod
    def _latest(con, paper_id):
        row = con.execute("""SELECT p.id, COALESCE(r.root,p.id) AS root
            FROM school_papers p LEFT JOIN school_paper_revisions r ON r.child=p.id
            WHERE p.id=?""", (paper_id,)).fetchone()
        if not row:
            raise KeyError("找不到这份试卷。")
        last = con.execute("""SELECT child, version FROM school_paper_revisions
            WHERE root=? ORDER BY version DESC LIMIT 1""", (row["root"],)).fetchone()
        return {"id":last["child"], "version":last["version"]} if last else {"id":row["root"], "version":1}

    def register(self, paper_id, body):
        if set(body) != {"class_label", "latest_id", "allow_historical"} or type(body["allow_historical"]) is not bool:
            raise ValueError("请在印发登记中选择班级并确认卷本。")
        label = body["class_label"]
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 50 or any(
                unicodedata.category(c) in {"Cc","Cf","Cs"} or c in "\ufffe\uffff" for c in label):
            raise ValueError("请填写 1 至 50 字的班级名称，使用单行文字。")
        label = label.strip()
        class_key = " ".join(unicodedata.normalize("NFKC", label).casefold().split())
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            latest = self._latest(con, paper_id)
            # Reprinting and retrying both use the original two physical files.
            previous = con.execute("SELECT receipt FROM school_issues WHERE paper=? AND class_key=?",
                                   (paper_id, class_key)).fetchone()
            if previous:
                return json.loads(previous[0]), False
            if latest["id"] != body["latest_id"] or (paper_id != latest["id"] and not body["allow_historical"]):
                raise Conflict("卷本已有新版，请刷新印发登记，核对版本后再登记。")
            row = con.execute("SELECT snapshot FROM school_papers WHERE id=?", (paper_id,)).fetchone()
            snapshot = json.loads(row[0])
            version = snapshot.get("edition_number", 1)
            code = "JF-" + secrets.token_hex(6).upper()
            while con.execute("SELECT 1 FROM school_issues WHERE code=?", (code,)).fetchone():
                code = "JF-" + secrets.token_hex(6).upper()
            receipt = {"code":code, "paper_id":paper_id, "class_label":label, "version":version,
                       "created":now(), "title":snapshot["title"], "stage":snapshot["stage"],
                       "grade":snapshot["grade"], "subject":snapshot["subject"]}
            def render(edition):
                document = edition_view(snapshot, edition)
                document["issue"] = receipt
                return word_paper(document)
            con.execute("INSERT INTO school_issues VALUES (?,?,?,?,?,?)",
                        (code, paper_id, class_key, json.dumps(receipt, ensure_ascii=False),
                         render("student"), render("teacher")))
            return receipt, True

    def desk(self, paper_id):
        with self.store.db() as con:
            con.execute("BEGIN")
            latest = self._latest(con, paper_id)
            rows = con.execute("SELECT receipt FROM school_issues WHERE paper=? ORDER BY rowid DESC",
                               (paper_id,)).fetchall()
        return {"latest":latest, "items":[json.loads(row[0]) for row in rows]}

    def find(self, code, edition=None):
        code = unicodedata.normalize("NFKC", code).strip().upper()
        if not re.fullmatch(r"JF-[A-F0-9]{12}", code):
            raise ValueError("请按卷面填写完整印发号，如 JF- 后接 12 位字母数字。")
        columns = {None:"receipt", "student":"receipt,student_doc", "teacher":"receipt,teacher_doc"}
        if edition not in columns:
            raise ValueError("请选择学生用卷或教师用卷。")
        with self.store.db() as con:
            row = con.execute("SELECT " + columns[edition] + " FROM school_issues WHERE code=?", (code,)).fetchone()
        if not row:
            raise KeyError("在当前工作库没有找到这个印发号。")
        receipt = json.loads(row[0])
        return (receipt, row[1]) if edition else receipt
