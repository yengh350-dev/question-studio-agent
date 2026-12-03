"""SQLite persistence for source materials, question versions and review events."""
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from engine import generate, nearest, validate
from evidence import trace_for
from materials import parse, source_points

BASE = Path(__file__).resolve().parent
NEXT = {"draft": {"review", "discarded"}, "review": {"draft", "banked", "discarded"}, "banked": {"draft", "discarded"}, "discarded": {"draft"}}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS materials (
                  id TEXT PRIMARY KEY, hash TEXT UNIQUE NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS questions (
                  id TEXT PRIMARY KEY, material_id TEXT NOT NULL REFERENCES materials(id), body TEXT NOT NULL,
                  status TEXT NOT NULL, version INTEGER NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS generation_batches (
                  material_id TEXT NOT NULL REFERENCES materials(id), chapter_id TEXT,
                  question_ids TEXT NOT NULL, created TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS generation_batches_scope ON generation_batches(material_id,chapter_id);
                CREATE TABLE IF NOT EXISTS audit (
                  id INTEGER PRIMARY KEY, question_id TEXT NOT NULL REFERENCES questions(id), action TEXT NOT NULL,
                  version INTEGER NOT NULL, timestamp TEXT NOT NULL, note TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS questions_status ON questions(status, updated DESC);
            """)
        self._seed()

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.path, timeout=8)
        con.execute("PRAGMA foreign_keys=ON")
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def _seed(self):
        path = BASE / "data/算法与可靠性讲义.md"
        data = path.read_bytes()
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT 1 FROM materials WHERE id = 'demo-algorithms'").fetchone():
                return
            material = parse(path.name, data)
            material["chapters"] = [c for c in material["chapters"] if c["title"] != "正文"]
            material["id"] = "demo-algorithms"
            self._save_material(con, material, data)
            plan = {"count": 4, "chapter_ids": [c["id"] for c in material["chapters"]],
                    "types": {"single": 1, "multiple": 1, "brief": 1, "judge": 1},
                    "difficulty": {"easy": 1, "medium": 2, "hard": 1}}
            for index, item in enumerate(generate(material, plan)):
                status = ["banked", "review", "draft", "draft"][index]
                self._insert_question(con, material["id"], {**item, "duplicate": None}, status, "原创教材演示样例")

    @staticmethod
    def _save_material(con, material, data):
        con.execute("INSERT INTO materials VALUES (?,?,?,?)",
                    (material["id"], hashlib.sha256(data).hexdigest(), json.dumps(material, ensure_ascii=False), now()))

    def import_material(self, filename, data):
        material = parse(filename, data)
        digest = hashlib.sha256(data).hexdigest()
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            existing = con.execute("SELECT body FROM materials WHERE hash=?", (digest,)).fetchone()
            if existing:
                return {**json.loads(existing["body"]), "already_imported": True}
            material["id"] = f"m-{digest[:20]}"
            self._save_material(con, material, data)
        return material

    def materials(self):
        with self.db() as con:
            rows = con.execute("SELECT body, created FROM materials ORDER BY created DESC, id").fetchall()
        values = []
        for row in rows:
            material = json.loads(row["body"])
            values.append({**{key: material[key] for key in ("id", "title", "filename")},
                           "chapter_count": len(material["chapters"]), "point_count": sum(len(c["points"]) for c in material["chapters"]),
                           "created": row["created"]})
        return values

    def material(self, key):
        with self.db() as con:
            row = con.execute("SELECT body FROM materials WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError("找不到所选资料。")
        return json.loads(row["body"])

    @staticmethod
    def _question(row):
        if row is None:
            raise KeyError("找不到此题目。")
        return {**json.loads(row["body"]), **{key: row[key] for key in ("id", "material_id", "status", "version", "created", "updated")}}

    @staticmethod
    def _insert_question(con, material_id, body, status="draft", note=""):
        qid = uuid.uuid4().hex
        timestamp = now()
        con.execute("INSERT INTO questions VALUES (?,?,?,?,?,?,?)",
                    (qid, material_id, json.dumps(body, ensure_ascii=False), status, 1, timestamp, timestamp))
        con.execute("INSERT INTO audit(question_id,action,version,timestamp,note) VALUES (?,?,?,?,?)",
                    (qid, "create", 1, timestamp, note))
        return {**body, "id": qid, "material_id": material_id, "status": status, "version": 1, "created": timestamp, "updated": timestamp}

    def create_questions(self, material, items, preview=False, chapter_ids=None):
        with self.db() as con:
            if not preview:
                con.execute("BEGIN IMMEDIATE")
            pool = [self._question(row) for row in con.execute(
                "SELECT * FROM questions WHERE material_id=? AND status != 'discarded' ORDER BY updated DESC LIMIT 500", (material["id"],)
            )]
            result = []
            for item in items:
                match = nearest(item, pool)
                body = {**item, "duplicate": match}
                saved = body if preview else self._insert_question(con, material["id"], body)
                pool.append(saved)
                result.append(saved)
            if result and not preview:
                chapters = set(chapter_ids or (item["chapter_id"] for item in items))
                chapter = next(iter(chapters)) if len(chapters) == 1 else None
                con.execute("INSERT INTO generation_batches VALUES (?,?,?,?)",
                            (material["id"], chapter, json.dumps([q["id"] for q in result]), now()))
        return result

    def batches(self, material_id, chapter_id=None):
        self.material(material_id)
        query = "SELECT * FROM generation_batches WHERE material_id=?"
        args = [material_id]
        if chapter_id:
            query += " AND chapter_id=?"
            args.append(chapter_id)
        with self.db() as con:
            rows = con.execute(query + " ORDER BY rowid DESC LIMIT 12", args)
            return [{"created":r["created"], "chapter_id":r["chapter_id"], "ids":json.loads(r["question_ids"])} for r in rows]

    def questions(self, search="", status="", kind="", level="", material_id="", ids=None):
        if status and status not in NEXT:
            raise ValueError("状态不存在。")
        filters = [(key, value) for key, value in (("status", status), ("material_id", material_id)) if value]
        clauses = [f"{key}=?" for key, _ in filters]
        arguments = [value for _, value in filters]
        if ids is not None:
            if not 1 <= len(ids) <= 50 or any(len(key) != 32 or not all(c in "0123456789abcdef" for c in key) for key in ids):
                raise ValueError("本次生成的题目标识无效。")
            clauses.append("id IN (" + ",".join("?" for _ in ids) + ")")
            arguments.extend(ids)
        condition = " WHERE " + " AND ".join(clauses) if clauses else ""
        query = search.strip().casefold()
        result = []
        with self.db() as con:
            rows = con.execute("SELECT * FROM questions" + condition + " ORDER BY updated DESC, rowid DESC",
                               arguments)
            for row in rows:
                item = self._question(row)
                if (kind and kind != item["type"]) or (level and level != item["difficulty"]):
                    continue
                searchable = " ".join(item[key] for key in ("stem", "knowledge", "chapter_title", "explanation"))
                if not query or query in searchable.casefold():
                    result.append(item)
                    if len(result) == 3000:
                        break
        return result

    def export_questions(self, ids):
        with self.db() as con:
            con.execute("BEGIN")
            return [self._question(con.execute("SELECT * FROM questions WHERE id=?", (key,)).fetchone())
                    for key in dict.fromkeys(ids)]

    def question(self, qid):
        with self.db() as con:
            q = self._question(con.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone())
            q["history"] = [dict(row) for row in con.execute(
                "SELECT action,version,timestamp,note FROM audit WHERE question_id=? ORDER BY id DESC", (qid,))]
        return q

    def change(self, qid, body, change_type):
        version = body.get("version")
        if type(version) is not int or version < 1:
            raise ValueError("缺少当前版本，请重开题目。")
        note = body.get("note", "")
        if not isinstance(note, str) or len(note) > 300:
            raise ValueError("审校备注须为 300 字以内。")
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            current = self._question(con.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone())
            if version != current["version"]:
                raise Conflict("题目已更新，请刷新后再操作。")
            before = current["status"]
            old = json.loads(con.execute("SELECT body FROM questions WHERE id=?", (qid,)).fetchone()["body"])
            if change_type == "transition":
                target = body.get("status")
                if not isinstance(target, str) or target not in NEXT[before]:
                    raise ValueError("当前状态不支持该操作。")
                if target == "banked" and old.get("duplicate") and body.get("ack_duplicate") is not True:
                    raise ValueError("此题存在近似题。请核对后确认保留，或修改题目。")
                action = f"{before}→{target}"
                updated = old
            else:
                if before not in ("draft", "review"):
                    raise ValueError("请先将题目退回草稿。")
                edits = body.get("question", {})
                if not isinstance(edits, dict):
                    raise ValueError("题目内容无效。")
                fields = {"stem", "options", "answer", "explanation", "quote"}
                revised = {**old, **{key: value for key, value in edits.items() if key in fields}}
                material = json.loads(con.execute("SELECT body FROM materials WHERE id=?", (current["material_id"],)).fetchone()["body"])
                point = source_points(material, [current["chapter_id"]])[current["point_id"]]
                updated = {**validate(revised, point), "mode": old["mode"], "id": qid}
                if old.get("evidence"):
                    edited = any(updated[key] != old[key] for key in fields)
                    updated["evidence"] = trace_for(point, updated["quote"], "edited", current["material_id"]) if edited else old["evidence"]
                if old.get("edition_link"):
                    updated["edition_link"] = old["edition_link"]
                peers = [self._question(row) for row in con.execute(
                    "SELECT * FROM questions WHERE material_id=? AND id!=? AND status!='discarded' LIMIT 500",
                    (current["material_id"], qid)
                )]
                updated["duplicate"] = nearest(updated, peers)
                updated.pop("id", None)
                target, action = before, "edit"
            timestamp = now()
            con.execute("UPDATE questions SET body=?, status=?, version=?, updated=? WHERE id=?",
                        (json.dumps(updated, ensure_ascii=False), target, version + 1, timestamp, qid))
            con.execute("INSERT INTO audit(question_id,action,version,timestamp,note) VALUES (?,?,?,?,?)",
                        (qid, action, version + 1, timestamp, note.strip()))
        return self.question(qid)
