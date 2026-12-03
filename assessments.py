"""Reusable blueprints, constraint-based selection, and immutable paper versions."""
import json
import hashlib
import re
import uuid
from collections import Counter

from engine import LEVELS, TYPES, normalize, seed_value, validate
from materials import source_points
from optimizer import PRESETS, fingerprint, optimize
from parallel import solve_pair
from store import Conflict, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS assessment_blueprints (
  id TEXT PRIMARY KEY, material_id TEXT NOT NULL REFERENCES materials(id),
  body TEXT NOT NULL, version INTEGER NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assessment_papers (
  id TEXT PRIMARY KEY, blueprint_id TEXT NOT NULL REFERENCES assessment_blueprints(id),
  title TEXT NOT NULL, latest_version INTEGER NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assessment_versions (
  paper_id TEXT NOT NULL REFERENCES assessment_papers(id), version INTEGER NOT NULL,
  body TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY (paper_id, version));
CREATE INDEX IF NOT EXISTS questions_material_status ON questions(material_id, status, id);
CREATE TABLE IF NOT EXISTS assessment_pairs (
  id TEXT PRIMARY KEY, blueprint_id TEXT NOT NULL REFERENCES assessment_blueprints(id),
  paper_a TEXT NOT NULL REFERENCES assessment_papers(id), paper_b TEXT NOT NULL REFERENCES assessment_papers(id),
  preview_token TEXT NOT NULL UNIQUE, body TEXT NOT NULL, created TEXT NOT NULL);
"""


def line(value, label, limit):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or any(ch in value for ch in "\r\n"):
        raise ValueError(f"{label}须为 1 至 {limit} 字的单行文字。")
    return value.strip()


def number(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label}须为 {low} 至 {high} 的整数。")
    return value


def validate_strategy(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("组卷策略必须为对象。")
    preset = value.get("preset", "balanced")
    if not isinstance(preset, str) or preset not in PRESETS:
        raise ValueError("组卷目标无效。")
    target = number(value.get("target_ease", 60), 30, 90, "目标参考得分率")
    excluded = value.get("excluded_question_ids", [])
    if not isinstance(excluded, list) or len(excluded) > 100 or any(
            not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", key) for key in excluded):
        raise ValueError("最多填写 100 个有效题库编号。")
    avoid = value.get("avoid")
    if avoid is not None:
        if not isinstance(avoid, dict):
            raise ValueError("请选择用于回避的冻结卷。")
        avoid = {"paper_id": line(avoid.get("paper_id"), "回避卷编号", 64),
                 "version": number(avoid.get("version"), 1, 2**31 - 1, "回避卷版本")}
    return {"preset": preset, "target_ease": target, "excluded_question_ids": sorted(set(excluded)), "avoid": avoid}


def snapshot_items(snapshot):
    return [item for group in snapshot["sections"] for item in group["items"]]


def validate_blueprint(body, material):
    title = line(body.get("title"), "蓝图名称", 80)
    duration = number(body.get("duration"), 5, 240, "限时")
    raw = body.get("sections")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 12 or any(not isinstance(s, dict) for s in raw):
        raise ValueError("请添加 1 至 12 个题组。")
    chapters = {chapter["id"]: chapter["title"] for chapter in material["chapters"]}
    sections = []
    for item in raw:
        kind, level, chapter = item.get("type", ""), item.get("difficulty", ""), item.get("chapter_id", "")
        if kind not in ("", *TYPES) or level not in ("", *LEVELS):
            raise ValueError("题组的题型或难度无效。")
        if not isinstance(chapter, str) or chapter and chapter not in chapters:
            raise ValueError("题组章节不属于所选教材。")
        sections.append({
            "title": line(item.get("title"), "题组名称", 48),
            "count": number(item.get("count"), 1, 50, "题组题量"),
            "points": number(item.get("points"), 1, 100, "每题分值"),
            "type": kind, "difficulty": level, "chapter_id": chapter,
            "chapter_title": chapters.get(chapter, ""),
        })
    if len({s["title"].casefold() for s in sections}) != len(sections):
        raise ValueError("同一蓝图内的题组名称须不同。")
    question_count = sum(s["count"] for s in sections)
    total_points = sum(s["count"] * s["points"] for s in sections)
    if question_count > 50 or total_points > 500:
        raise ValueError("整卷最多 50 题，总分不超过 500 分。")
    return {"title": title, "material_id": material["id"], "material_title": material["title"],
            "duration": duration, "sections": sections, "question_count": question_count, "total_points": total_points}


def match_blueprint(blueprint, pool, seed):
    """Find a complete maximum matching even when broader sections share candidates."""
    groups = []
    for section in blueprint["sections"]:
        matches = {}
        for item in pool:
            if any(section[key] and section[key] != item[key] for key in ("type", "difficulty", "chapter_id")):
                continue
            fingerprint = normalize(item["stem"])
            if fingerprint:
                matches.setdefault(fingerprint, item)
        groups.append(matches)

    slots = [index for index, section in enumerate(blueprint["sections"]) for _ in range(section["count"])]
    preferences = [sorted(group, key=lambda key: (seed_value("assembly", seed, index, key), key))
                   for index, group in enumerate(groups)]
    owners = {}

    def allocate(slot, seen):
        for key in preferences[slots[slot]]:
            if key in seen:
                continue
            seen.add(key)
            if key not in owners or allocate(owners[key], seen):
                owners[key] = slot
                return True
        return False

    for slot in sorted(range(len(slots)), key=lambda i: (len(groups[slots[i]]), i)):
        allocate(slot, set())

    selections = {slot: key for key, slot in owners.items()}
    output = []
    offset = 0
    for index, section in enumerate(blueprint["sections"]):
        items = []
        for slot in range(offset, offset + section["count"]):
            if slot in selections:
                items.append(groups[index][selections[slot]])
        offset += section["count"]
        output.append({**section, "available": len(groups[index]), "assigned": len(items),
                       "shortage": section["count"] - len(items), "items": items})
    return {"sections": output, "ready": len(owners) == len(slots), "assigned": len(owners)}


class Assessments:
    def __init__(self, store):
        self.store = store
        with store.db() as con:
            con.executescript(SCHEMA)

    @staticmethod
    def _material(con, material_id):
        if not isinstance(material_id, str) or not material_id:
            raise ValueError("请选择有效教材。")
        row = con.execute("SELECT body FROM materials WHERE id=?", (material_id,)).fetchone()
        if row is None:
            raise KeyError("找不到蓝图所用教材。")
        return json.loads(row["body"])

    @staticmethod
    def _blueprint(row):
        if row is None:
            raise KeyError("找不到蓝图。")
        return {**json.loads(row["body"]), **{k: row[k] for k in ("id", "version", "created", "updated")}}

    def blueprints(self):
        with self.store.db() as con:
            return [self._blueprint(row) for row in con.execute(
                "SELECT * FROM assessment_blueprints ORDER BY updated DESC, rowid DESC")]

    def blueprint(self, key):
        with self.store.db() as con:
            return self._blueprint(con.execute("SELECT * FROM assessment_blueprints WHERE id=?", (key,)).fetchone())

    def save_blueprint(self, body, key=None):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            validated = validate_blueprint(body, self._material(con, body.get("material_id")))
            timestamp = now()
            serialized = json.dumps(validated, ensure_ascii=False)
            if key is None:
                key = uuid.uuid4().hex
                con.execute("INSERT INTO assessment_blueprints VALUES (?,?,?,?,?,?)",
                            (key, validated["material_id"], serialized, 1, timestamp, timestamp))
            else:
                current = self._blueprint(con.execute("SELECT * FROM assessment_blueprints WHERE id=?", (key,)).fetchone())
                version = number(body.get("version"), 1, 2**31 - 1, "蓝图版本")
                if version != current["version"]:
                    raise Conflict("蓝图已在别处更新，请重新打开再编辑。")
                con.execute("UPDATE assessment_blueprints SET material_id=?,body=?,version=?,updated=? WHERE id=?",
                            (validated["material_id"], serialized, version + 1, timestamp, key))
            return self._blueprint(con.execute("SELECT * FROM assessment_blueprints WHERE id=?", (key,)).fetchone())

    def _history(self, con, material_id):
        exposures = Counter()
        papers = {}
        for row in con.execute("SELECT paper_id,version,body FROM assessment_versions"):
            snapshot = json.loads(row["body"])
            if snapshot["blueprint"]["material_id"] != material_id:
                continue
            questions = snapshot_items(snapshot)
            exposures.update({fingerprint(question) for question in questions})
            papers[(row["paper_id"], row["version"])] = questions
        correct, samples = Counter(), Counter()
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='practice_attempts' AND type='table'").fetchone():
            for row in con.execute("SELECT paper_id,paper_version,scores FROM practice_attempts WHERE state<>'draft'"):
                questions = papers.get((row["paper_id"], row["paper_version"]))
                if questions is None:
                    continue
                marks = json.loads(row["scores"])
                for position, question in enumerate(questions, 1):
                    mark = marks.get(str(position))
                    if question["type"] == "brief" or not mark or mark["method"] not in ("auto", "blank"):
                        continue
                    key = (question["question_id"], question["question_version"])
                    samples[key] += 1
                    correct[key] += mark["points"] > 0
        return exposures, {key: (correct[key], count) for key, count in samples.items()}

    def _candidate_pool(self, con, blueprint):
        material = self._material(con, blueprint["material_id"])
        points = source_points(material, [chapter["id"] for chapter in material["chapters"]])
        pool = []
        excluded = 0
        for row in con.execute("SELECT * FROM questions WHERE material_id=? AND status='banked' ORDER BY id",
                               (blueprint["material_id"],)):
            item = self.store._question(row)
            try:
                checked = validate(item, points[item["point_id"]])
            except (KeyError, TypeError, ValueError):
                excluded += 1
                continue
            if item.get("evidence"):
                checked["evidence"] = item["evidence"]
            pool.append({**checked, "question_id": item["id"], "question_version": item["version"]})
        return pool, excluded

    def _filter_pool(self, con, blueprint, pool, strategy):
        blocked_ids = set(strategy["excluded_question_ids"])
        frozen_stems = set()
        avoid = strategy["avoid"]
        if avoid:
            reference = self._load_paper(con, avoid["paper_id"], avoid["version"])["snapshot"]
            if reference["blueprint"]["material_id"] != blueprint["material_id"]:
                raise ValueError("回避卷必须与当前蓝图使用同一教材。")
            frozen_items = snapshot_items(reference)
            frozen_stems = {fingerprint(question) for question in frozen_items}
            blocked_ids.update(question["question_id"] for question in frozen_items)
        return [item for item in pool if item["question_id"] not in blocked_ids and fingerprint(item) not in frozen_stems]

    def _assemble(self, con, blueprint, seed, strategy=None):
        pool, excluded = self._candidate_pool(con, blueprint)
        if strategy is not None:
            eligible = self._filter_pool(con, blueprint, pool, strategy)
            baseline = match_blueprint(blueprint, eligible, seed)
            result = optimize(blueprint, eligible, seed, strategy, self._history(con, blueprint["material_id"]), baseline)
            result["optimization"]["excluded_hard"] = len(pool) - len(eligible)
            result["optimization"]["available_bank"] = len(eligible)
        else:
            result = match_blueprint(blueprint, pool, seed)
        signature = {
            "rules": {k: blueprint[k] for k in ("title", "duration", "material_id", "sections")},
            "seed": seed,
            "items": [[(q["question_id"], q["question_version"]) for q in group["items"]] for group in result["sections"]],
        }
        if strategy is not None:
            signature["optimization"] = result["optimization"]
        token = hashlib.sha256(json.dumps(signature, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        return {**result, "blueprint": blueprint, "seed": seed, "banked": len(pool), "excluded": excluded,
                "preview_token": token}

    def preview(self, body):
        seed = number(body.get("seed", 17), 0, 2**31 - 1, "组卷种子")
        strategy = validate_strategy(body.get("strategy"))
        with self.store.db() as con:
            con.execute("BEGIN")
            blueprint = validate_blueprint(body, self._material(con, body.get("material_id")))
            return self._assemble(con, blueprint, seed, strategy)

    @staticmethod
    def _paper(row):
        if row is None:
            raise KeyError("找不到试卷。")
        return dict(row)

    def papers(self):
        with self.store.db() as con:
            rows = con.execute("""
               SELECT p.*, v.body FROM assessment_papers p JOIN assessment_versions v
               ON p.id = v.paper_id AND p.latest_version = v.version ORDER BY p.updated DESC, p.rowid DESC
            """)
            output = []
            for row in rows:
                blueprint = json.loads(row["body"])["blueprint"]
                output.append({**{k: row[k] for k in ("id", "title", "latest_version", "updated")},
                               **{k: blueprint[k] for k in ("material_id", "question_count", "total_points")}})
            return output

    def _load_paper(self, con, key, version=None):
        paper = self._paper(con.execute("SELECT * FROM assessment_papers WHERE id=?", (key,)).fetchone())
        version = paper["latest_version"] if version is None else number(version, 1, 2**31 - 1, "试卷版本")
        revisions = con.execute("SELECT version, created FROM assessment_versions WHERE paper_id=? ORDER BY version DESC", (key,)).fetchall()
        row = con.execute("SELECT body FROM assessment_versions WHERE paper_id=? AND version=?", (key, version)).fetchone()
        if row is None:
            raise KeyError("找不到该试卷版本。")
        return {**paper, "version": version, "snapshot": json.loads(row["body"]),
                "versions": [dict(revision) for revision in revisions]}

    def paper(self, key, version=None):
        with self.store.db() as con:
            con.execute("BEGIN")
            return self._load_paper(con, key, version)

    @staticmethod
    def _insert_paper(con, blueprint_id, title, snapshot, timestamp):
        key = uuid.uuid4().hex
        con.execute("INSERT INTO assessment_papers VALUES (?,?,?,?,?,?)",
                    (key, blueprint_id, title, 1, timestamp, timestamp))
        con.execute("INSERT INTO assessment_versions VALUES (?,?,?,?)",
                    (key, 1, json.dumps(snapshot, ensure_ascii=False), timestamp))
        return key

    def _pair_options(self, con, body, frozen=None):
        key = line(body.get("blueprint_id"), "蓝图编号", 64)
        blueprint = frozen or self._blueprint(con.execute("SELECT * FROM assessment_blueprints WHERE id=?", (key,)).fetchone())
        version = number(body.get("blueprint_version"), 1, 2**31 - 1, "蓝图版本")
        if blueprint["id"] != key or blueprint["version"] != version:
            raise Conflict("蓝图版本已更新，请重新打开平行卷。")
        options = {
            "seed": number(body.get("seed", 17), 0, 2**31 - 1, "组卷种子"),
            "max_overlap": number(body.get("max_overlap", 0), 0, blueprint["question_count"], "允许共用题数"),
            "title": line(body.get("title", blueprint["title"][:69] + " · 平行卷"), "平行卷名称", 75),
            "strategy": validate_strategy(body.get("strategy")) or validate_strategy({}),
        }
        return blueprint, options

    def _assemble_pair(self, con, blueprint, options):
        pool, excluded = self._candidate_pool(con, blueprint)
        strategy = options["strategy"]
        eligible = self._filter_pool(con, blueprint, pool, strategy)
        first = match_blueprint(blueprint, eligible, options["seed"])
        raw = solve_pair(blueprint, eligible, options["seed"], options["max_overlap"],
                         strategy, self._history(con, blueprint["material_id"]), first)
        fields = ("question_id", "question_version", "stem", "knowledge", "type", "difficulty", "locator")
        report = {key: raw[key] for key in ("algorithm", "ready", "filled", "requested", "overlap", "combined_cost",
                                           "balance", "stats", "baseline", "weights", "unique_coverage")}
        report["forms"] = [
            [{**group, "items": [{**{key: question[key] for key in fields},
                                  "estimate": raw["features"][question["question_id"]]}
                                 for question in group["items"]]}
             for group in form]
            for form in raw["forms"]
        ]
        report.update({"blueprint": blueprint, "options": options, "available_bank":len(eligible),
                       "excluded_hard":len(pool)-len(eligible), "excluded_invalid":excluded})
        report["preview_token"] = hashlib.sha256(json.dumps(report, ensure_ascii=False, sort_keys=True,
                                                             separators=(",", ":")).encode("utf-8")).hexdigest()
        return report, raw["forms"]

    def pair_preview(self, body):
        with self.store.db() as con:
            con.execute("BEGIN")
            blueprint, options = self._pair_options(con, body)
            return self._assemble_pair(con, blueprint, options)[0]

    @staticmethod
    def _pair_record(row):
        if row is None:
            raise KeyError("找不到平行卷。")
        report = json.loads(row["body"])
        return {**report, "id": row["id"], "created": row["created"], "papers": [
            {"id": row["paper_a"], "edition": "A", "version": 1},
            {"id": row["paper_b"], "edition": "B", "version": 1}]}

    def pairs(self):
        with self.store.db() as con:
            pairs = [self._pair_record(row) for row in con.execute("SELECT * FROM assessment_pairs ORDER BY rowid DESC")]
        return [{"id": pair["id"], "created": pair["created"], "title": pair["options"]["title"],
                 "question_count": pair["blueprint"]["question_count"], "overlap": pair["overlap"]}
                for pair in pairs]

    def pair(self, key):
        with self.store.db() as con:
            return self._pair_record(con.execute("SELECT * FROM assessment_pairs WHERE id=?", (key,)).fetchone())

    def freeze_pair(self, body):
        token = body.get("preview_token")
        if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token):
            raise ValueError("请先计算平行卷方案。")
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            existing = con.execute("SELECT * FROM assessment_pairs WHERE preview_token=?", (token,)).fetchone()
            if existing is not None:
                prior = self._pair_record(existing)
                _, options = self._pair_options(con, body, prior["blueprint"])
                if prior["options"] == options:
                    return prior
                raise Conflict("当前配置与已冻结的平行卷不同。")
            blueprint, options = self._pair_options(con, body)
            report, forms = self._assemble_pair(con, blueprint, options)
            if token != report["preview_token"]:
                raise Conflict("题库、历史或参数已变化，请重新计算平行卷。")
            if not report["ready"]:
                raise ValueError(f"两份试卷合计缺 {report['requested'] - report['filled']} 道。请扩大题库或调整共用上限。")
            key, timestamp = uuid.uuid4().hex, now()
            members = []
            for edition, form in zip(("A", "B"), forms):
                snapshot = {
                    "sections": form, "blueprint": blueprint, "ready": True, "assigned": blueprint["question_count"],
                    "seed": options["seed"], "banked": report["available_bank"], "excluded": report["excluded_invalid"],
                    "parallel": {"id":key, "edition":edition, "algorithm":report["algorithm"]},
                }
                members.append(self._insert_paper(con,blueprint["id"],options["title"] + " · " + edition + "卷",snapshot,timestamp))
            con.execute("INSERT INTO assessment_pairs VALUES (?,?,?,?,?,?,?)",
                        (key, blueprint["id"], *members, token, json.dumps(report,ensure_ascii=False),timestamp))
            return self._pair_record(con.execute("SELECT * FROM assessment_pairs WHERE id=?", (key,)).fetchone())

    @staticmethod
    def _require_ready(result):
        if not result["ready"]:
            shortages = "、".join(f"{s['title']}缺 {s['shortage']} 题" for s in result["sections"] if s["shortage"])
            raise ValueError(f"题库未满足蓝图：{shortages}。请调整约束或先审校入库。")

    def create_paper(self, body):
        blueprint_id = body.get("blueprint_id")
        if not isinstance(blueprint_id, str):
            raise ValueError("请先保存并选择组卷蓝图。")
        expected = number(body.get("blueprint_version"), 1, 2**31 - 1, "蓝图版本")
        seed = number(body.get("seed", 17), 0, 2**31 - 1, "组卷种子")
        strategy = validate_strategy(body.get("strategy"))
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            blueprint = self._blueprint(con.execute("SELECT * FROM assessment_blueprints WHERE id=?", (blueprint_id,)).fetchone())
            if blueprint["version"] != expected:
                raise Conflict("蓝图版本已更新，请刷新并重新预检。")
            title = line(body.get("title", blueprint["title"]), "试卷名称", 80)
            snapshot = self._assemble(con, blueprint, seed, strategy)
            self._require_ready(snapshot)
            if body.get("preview_token") != snapshot["preview_token"]:
                raise Conflict("组卷结果已变化，请重新预检后再冻结。")
            key = self._insert_paper(con, blueprint_id, title, snapshot, now())
            return self._load_paper(con, key)

    def revise_paper(self, key, body):
        expected = number(body.get("version"), 1, 2**31 - 1, "试卷版本")
        seed = number(body.get("seed", 17), 0, 2**31 - 1, "组卷种子")
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            current = self._load_paper(con, key)
            if current["version"] != expected:
                raise Conflict("试卷已生成新版本，请刷新后重试。")
            strategy = current["snapshot"].get("optimization", {}).get("policy")
            snapshot = self._assemble(con, current["snapshot"]["blueprint"], seed, strategy)
            self._require_ready(snapshot)
            version, timestamp = expected + 1, now()
            con.execute("INSERT INTO assessment_versions VALUES (?,?,?,?)",
                        (key, version, json.dumps(snapshot, ensure_ascii=False), timestamp))
            con.execute("UPDATE assessment_papers SET latest_version=?,updated=? WHERE id=?", (version, timestamp, key))
            return self._load_paper(con, key)
