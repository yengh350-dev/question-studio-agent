"""Immutable textbook-edition comparison and explicit draft carry-forward."""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import uuid

from engine import generate, nearest, validate
from evidence import trace_for
from materials import source_points
from store import Conflict, now
from assessments import validate_blueprint

EDITION_ALGORITHM = "textbook-impact-v1"
STATUSES = ("exact", "relocated", "edited", "ambiguous", "missing")
SAFE = {"exact", "relocated"}
SCOPE = re.compile(r"^(?:但(?:是|仅)?|仅|除|特例|例外|不过|若|如果|另有|以上|以下|注意|重要|(?:note|however|unless|except|only|if)\b)|"
                   r"(?:只适用|仅适用|仅针对|除外|另有规定|本节前提|适用范围|不得使用原规则|不再适用|已作废|改用|"
                   r"\bscope\b|\bexception\b|\bapplies only\b|\bno longer\b)",re.I)
HEADING_SCOPE = re.compile(r"废止|废弃|历史版本|旧规|存档|不适用|过时|禁止|现行|试行|适用范围|"
                           r"\b(?:obsolete|deprecated|archived|current|retired|invalid|draft)\b",re.I)
CHAPTER_SCOPE = re.compile(r"本章|本节|全章|本教材|所有步骤|以下(?:各条|各节|规定)|上述(?:各条|规定)|全书|"
                           r"\b(?:this chapter|this section|the following rules|throughout)\b",re.I)
NUMBERS = re.compile(r"(?<![\w.])[-+−＋]?\d+(?:[.,]\d+)?", re.ASCII)
UNITS = re.compile(r"[-+−＋]?\d+(?:[.,]\d+)?\s*(毫秒|分钟|小时|毫米|厘米|百分点|每秒|每分钟|天|次|个|人|页|件|份|条|秒|周|米|%|％|[A-Za-z]+)")
LOGIC = re.compile(r"不允许|除非|除外|没有|不再|并非|不得|禁止|不低于|不超过|不大于|不少于|至少|至多|最多|超过|小于|大于|不|无须|无需|仅限|"
                  r"[≤≥<>≠]|\b(?:except|unless|never|must not|does not|is not|no|not|only)\b",re.I)
SCHEMA = """
CREATE TABLE IF NOT EXISTS edition_reports (
  id TEXT PRIMARY KEY, old_id TEXT NOT NULL REFERENCES materials(id), new_id TEXT NOT NULL REFERENCES materials(id),
  overview TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS edition_rows (
  report_id TEXT NOT NULL REFERENCES edition_reports(id), question_id TEXT NOT NULL REFERENCES questions(id),
  position INTEGER NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY(report_id,question_id));
CREATE INDEX IF NOT EXISTS edition_rows_lookup ON edition_rows(report_id,state,position);
CREATE TABLE IF NOT EXISTS edition_decisions (
  id INTEGER PRIMARY KEY, report_id TEXT NOT NULL, question_id TEXT NOT NULL,
  action TEXT NOT NULL, target_point TEXT, note TEXT NOT NULL,
  new_question_id TEXT REFERENCES questions(id), created TEXT NOT NULL,
  FOREIGN KEY(report_id,question_id) REFERENCES edition_rows(report_id,question_id));
CREATE INDEX IF NOT EXISTS edition_decision_history ON edition_decisions(report_id,question_id,id);
CREATE TABLE IF NOT EXISTS edition_links (
  old_question_id TEXT REFERENCES questions(id), old_version INTEGER NOT NULL,
  new_id TEXT REFERENCES materials(id), target_point TEXT NOT NULL,
  new_question_id TEXT NOT NULL REFERENCES questions(id),
  PRIMARY KEY(old_question_id,old_version,new_id,target_point));
CREATE TABLE IF NOT EXISTS edition_example (key TEXT PRIMARY KEY, report_id TEXT NOT NULL REFERENCES edition_reports(id));
"""


def pack(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def hash_data(data):
    return sha256(pack(data).encode()).hexdigest()


def folded(text):
    return " ".join(text.split())


def quote_spans(needle, source):
    """Find all matches ignoring whitespace runs, then recover original Unicode offsets."""
    words = list(re.finditer(r"\S+",source))
    normalized = " ".join(word.group() for word in words)
    locations = []
    for index, word in enumerate(words):
        if index:
            locations.append(words[index - 1].end())
        locations.extend(range(word.start(),word.end()))
    normalized_needle = folded(needle)
    output = []
    if not normalized_needle:
        return output
    offset = normalized.find(normalized_needle)
    while offset >= 0:
        end = offset + len(normalized_needle)
        lo, hi = locations[offset], locations[end-1]+1
        output.append({"start":lo,"end":hi,"text":source[lo:hi]})
        offset = normalized.find(normalized_needle, offset+1)
    return output


def grams(text):
    return {text[n:n+size] for size in (2,3) for n in range(len(text)-size+1)}


def guards(points, index):
    point = points[index]
    result = [folded(text) for text in (point["chapter_title"],point["label"]) if SCOPE.search(text) or HEADING_SCOPE.search(text)]
    surroundings = []
    for neighbor in points[max(0,index-1):index+2]:
        if neighbor["id"] != point["id"] and neighbor["chapter_id"] == point["chapter_id"]:
            if HEADING_SCOPE.search(neighbor["label"]):
                result.append(folded(neighbor["label"]))
            surroundings.extend([neighbor["label"], neighbor["quote"]])
    return tuple(result + [folded(text) for text in surroundings if SCOPE.search(text)])


def signature(text):
    return NUMBERS.findall(text), UNITS.findall(text), [token.casefold() for token in LOGIC.findall(text)]


def edit_ranges(left,right):
    return [{"old_start":a,"old_end":b,"new_start":c,"new_end":d} for kind,a,b,c,d
            in SequenceMatcher(None,left,right,autojunk=False).get_opcodes() if kind != "equal"]


def protected_changes(left,right,left_scope,right_scope):
    a,b = signature(left),signature(right)
    result = [key for key,old,new in zip(("number","unit","logic"),a,b) if old != new]
    if left_scope != right_scope:
        result.append("scope")
    return result


class CandidateIndex:
    def __init__(self, material):
        self.points = source_points(material,[section["id"] for section in material["chapters"]])
        positions = list(self.points.values())
        preambles = defaultdict(list)
        for point in positions:
            if CHAPTER_SCOPE.search(point["quote"]) and (SCOPE.search(point["quote"]) or LOGIC.search(point["quote"])):
                preambles[point["chapter_id"]].append(folded(point["quote"]))
        title_scope = (folded(material["title"]),) if SCOPE.search(material["title"]) or HEADING_SCOPE.search(material["title"]) else ()
        self.scopes = {point["id"]:tuple(dict.fromkeys((*title_scope,*preambles[point["chapter_id"]],*guards(positions,n))))
                       for n,point in enumerate(positions)}
        self.texts = {key:folded(point["quote"]) for key,point in self.points.items()}
        self.terms = defaultdict(set)
        for key,text in self.texts.items():
            for token in grams(text):
                self.terms[token].add(key)
        self.matches = {}

    def nearby(self, previous, quote):
        key = previous["id"],quote
        if key in self.matches:
            return self.matches[key]
        normalized = folded(quote)
        rare = min(grams(normalized),key=lambda token:(len(self.terms.get(token,())),token),default="")
        exact_quotes = {}
        for point_id in sorted(self.terms.get(rare,())):
            if normalized in self.texts[point_id]:
                hits = quote_spans(quote,self.points[point_id]["quote"])
                if hits:
                    exact_quotes[point_id] = hits
        votes = Counter(item for token in grams(folded(previous["quote"])) for item in self.terms.get(token,()))
        order = sorted(votes,key=lambda item:(-votes[item], item))
        previous_text = folded(previous["quote"])
        similar = []
        for target in set(order[:28]) | set(exact_quotes):
            ratio = SequenceMatcher(None,previous_text,self.texts[target],autojunk=False).ratio()
            if ratio >= .45 or target in exact_quotes:
                similar.append((target,ratio))
        similar.sort(key=lambda item:(item[0] not in exact_quotes,-item[1],item[0]))
        result = exact_quotes,similar
        self.matches[key] = result
        return result


def point_view(point):
    return {key: point[key] for key in ("id","label","chapter_id","chapter_title","locator","quote")}


def generated_prefix(question, point):
    evidence = question.get("evidence") or {}
    if evidence.get("basis") == "derived" and evidence.get("spans"):
        char = evidence["spans"][0]["start"]+1
        return f"据「{point['label']}」原文（{point['locator']}，第 {char} 字起），"
    return None


def location_conflict(question, previous, target):
    if all(previous[key] == target[key] for key in ("locator","label","chapter_title")):
        return False
    prefix = generated_prefix(question,previous)
    protected = []
    if previous["locator"] != target["locator"]:
        protected.append(previous["locator"])
    if previous["label"] != target["label"]:
        protected.append(f"「{previous['label']}」")
        if len(previous["label"]) >= 4:
            protected.append(previous["label"])
    if previous["chapter_title"] != target["chapter_title"]:
        protected.append(f"「{previous['chapter_title']}」")
        if len(previous["chapter_title"]) >= 4:
            protected.append(previous["chapter_title"])
    relevant = (question["stem"][len(prefix):] if prefix and question["stem"].startswith(prefix) else question["stem"],
                question["explanation"],*(question.get("options") or []))
    if isinstance(question["answer"],str):
        relevant += (question["answer"],)
    return any(token and token in line for token in protected for line in relevant)


def align(question, before, after):
    old = before.points.get(question["point_id"])
    base = {"question_id":question["id"],"question_version":question["version"],"question_status":question["status"],
            "stem":question["stem"],"type":question["type"],"knowledge":question["knowledge"]}
    if not old:
        return {**base,"state":"missing","can_clone":False,"reason":"invalid_old_anchor","candidates":[],"old":None}
    evidence = quote_spans(question["quote"],old["quote"])
    base["old"] = {**point_view(old),"spans":evidence,"guards":list(before.scopes[old["id"]])}
    exact,similar = after.nearby(old,question["quote"])
    candidates = []
    for key,ratio in similar[:5]:
        target = after.points[key]
        candidates.append({**point_view(target),"similarity":round(ratio,3),"spans":exact.get(key,[]),
                           "guards":list(after.scopes[key]),"flags":protected_changes(old["quote"],target["quote"],
                              before.scopes[old["id"]],after.scopes[key]),"edits":edit_ranges(old["quote"],target["quote"])})
    state,reason = "missing","no_candidate"
    stable = len(exact)==1 and sum(len(hits) for hits in exact.values())==1 and len(evidence)==1
    if stable:
        key = next(iter(exact))
        target = after.points[key]
        if before.texts[old["id"]] == after.texts[key] and before.scopes[old["id"]]==after.scopes[key]:
            stationary = (old["chapter_title"],old["locator"],old["label"]) == (target["chapter_title"],target["locator"],target["label"])
            state,reason = ("exact","same_context") if stationary else ("relocated","moved_context")
            if location_conflict(question,old,target):
                reason = "manual_location"
        else:
            state,reason = "edited","context_changed"
    elif exact or (len(similar)>1 and similar[0][1]-similar[1][1] < .035):
        state,reason = "ambiguous","multiple_candidates"
    elif similar:
        state,reason = "edited","similar_text"
    return {**base,"state":state,"reason":reason,
            "can_clone":state in SAFE and reason!="manual_location","candidates":candidates}


class Editions:
    def __init__(self, store, assessments=None):
        self.store = store
        self.assessments = assessments
        with store.db() as con:
            con.executescript(SCHEMA)

    @staticmethod
    def _material(con,key):
        if not isinstance(key,str) or not key:
            raise ValueError("请选择有效教材。")
        row = con.execute("SELECT hash,body FROM materials WHERE id=?",(key,)).fetchone()
        if row is None:
            raise KeyError("找不到当前教材。")
        return json.loads(row["body"]), row["hash"]

    @staticmethod
    def _header(row):
        if row is None:
            raise KeyError("找不到教材换版报告。")
        return {**json.loads(row["overview"]),"id":row["id"],"created":row["created"]}

    def reports(self,offset=0,limit=20):
        with self.store.db() as con:
            found = con.execute("SELECT * FROM edition_reports ORDER BY rowid DESC LIMIT ? OFFSET ?",(limit,offset))
            return {"items":[self._header(row) for row in found],"total":con.execute("SELECT COUNT(*) FROM edition_reports").fetchone()[0],
                    "offset":offset,"limit":limit}

    def _documents(self,con,old_id,new_id):
        if old_id == new_id:
            raise ValueError("旧版与新版须选择不同的教材文件。")
        return self._material(con,old_id), self._material(con,new_id)

    @staticmethod
    def _frozen_references(con,old_id):
        counts, papers = Counter(), []
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assessment_versions'").fetchone():
            return counts,papers
        rows = con.execute("""
            SELECT v.paper_id,v.version,v.body,p.title FROM assessment_versions v
            JOIN assessment_papers p ON p.id=v.paper_id ORDER BY v.paper_id,v.version
        """)
        for row in rows:
            version = json.loads(row["body"])
            if version["blueprint"]["material_id"] != old_id:
                continue
            questions = {q["question_id"] for group in version["sections"] for q in group["items"]}
            counts.update(questions)
            papers.append({"id":row["paper_id"],"version":row["version"],"title":row["title"]})
        return counts,papers

    def _create(self,con,old_id,new_id):
        (old,old_hash),(new,new_hash) = self._documents(con,old_id,new_id)
        before,after = CandidateIndex(old),CandidateIndex(new)
        counts,refs = self._frozen_references(con,old_id)
        rows = con.execute("SELECT * FROM questions WHERE material_id=? AND status<>'discarded' ORDER BY rowid",(old_id,))
        entries = []
        for row in rows:
            question = self.store._question(row)
            item = align(question,before,after)
            entries.append({**item,"frozen_uses":counts[row["id"]]})
        rollup = Counter(data["state"] for data in entries)
        overview = {
            "algorithm":EDITION_ALGORITHM,"scope_digest":hash_data([old_hash,new_hash,entries]),
            "old":{"id":old_id,"title":old["title"],"filename":old["filename"],"file_hash":old_hash},
            "new":{"id":new_id,"title":new["title"],"filename":new["filename"],"file_hash":new_hash},
            "total":len(entries),"counts":{key:rollup[key] for key in STATUSES},"frozen_versions":len(refs),
            "paper_examples":refs[:5],
        }
        report = uuid.uuid4().hex
        con.execute("INSERT INTO edition_reports VALUES (?,?,?,?,?)",(report,old_id,new_id,pack(overview),now()))
        con.executemany("INSERT INTO edition_rows VALUES (?,?,?,?,?)",
                        [(report,item["question_id"],position,item["state"],pack(item)) for position,item in enumerate(entries)])
        return report

    def create(self,body):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            report = self._create(con,body.get("old_id"),body.get("new_id"))
        return self.report(report)

    def report(self,key,state="",offset=0,limit=15):
        condition = " AND r.state=?" if state else ""
        data = (key,state) if state else (key,)
        with self.store.db() as con:
            con.execute("BEGIN")
            report = self._header(con.execute("SELECT * FROM edition_reports WHERE id=?",(key,)).fetchone())
            rows = con.execute("""SELECT r.body,e.id AS decision_id,e.action,e.target_point,e.note,e.new_question_id,e.created
                FROM edition_rows r LEFT JOIN edition_decisions e ON e.id=(
                    SELECT MAX(id) FROM edition_decisions WHERE report_id=r.report_id AND question_id=r.question_id)
                WHERE r.report_id=?"""+condition+" ORDER BY r.position LIMIT ? OFFSET ?",(*data,limit,offset))
            items = [{**json.loads(row["body"]), "decision": {key:row[key] for key in
                      ("decision_id","action","target_point","note","new_question_id","created")} if row["decision_id"] else None}
                     for row in rows]
        return {**report,"items":items,"offset":offset,"limit":limit,
                "matched":report["counts"][state] if state else report["total"]}

    def _clone(self,con,report,entry,target):
        if not entry["can_clone"] or len(entry["candidates"])<1 or entry["candidates"][0]["id"]!=target:
            raise ValueError("此差异需要人工查看新版原文并重新出题。")
        q = self.store._question(con.execute("SELECT * FROM questions WHERE id=?",(entry["question_id"],)).fetchone())
        if q["version"] != entry["question_version"] or q["status"] == "discarded":
            raise Conflict("旧题已更新，请重新运行换版报告。")
        (old,old_hash),(new,new_hash) = self._documents(con,report["old"]["id"],report["new"]["id"])
        before,after = CandidateIndex(old),CandidateIndex(new)
        replay = align(q,before,after)
        if q["material_id"]!=old["id"] or old_hash!=report["old"]["file_hash"] or new_hash!=report["new"]["file_hash"] or not replay["can_clone"] or replay["candidates"][0]["id"]!=target:
            raise Conflict("教材或原文定位已变化，请重新核对。")
        lineage = (q["id"],q["version"],new["id"],target)
        existing = con.execute("""SELECT new_question_id FROM edition_links
            WHERE old_question_id=? AND old_version=? AND new_id=? AND target_point=?""",lineage).fetchone()
        if existing:
            return existing["new_question_id"]
        previous,point = before.points[q["point_id"]],after.points[target]
        span = replay["candidates"][0]["spans"][0]
        stem,prefix = q["stem"],generated_prefix(q,previous)
        if prefix and stem.startswith(prefix):
            stem = f"据「{point['label']}」原文（{point['locator']}，第 {span['start']+1} 字起），"+stem[len(prefix):]
        checked = validate({**q,"point_id":target,"paragraph_id":target,"quote":span["text"],"stem":stem},point)
        peers = [self.store._question(row) for row in con.execute(
            "SELECT * FROM questions WHERE material_id=? AND status<>'discarded' ORDER BY rowid DESC LIMIT 500",(new["id"],))]
        draft = self.store._insert_question(con,new["id"],{**checked,"mode":q["mode"],"duplicate":nearest(checked,peers),
            "evidence":trace_for(point,span["text"],"rebound",new["id"]),
            "edition_link":{"report_id":report["id"],"old_question_id":q["id"],"old_version":q["version"]}},
            "draft","教材换版复制草稿，等待教师复核。")
        con.execute("INSERT INTO edition_links VALUES (?,?,?,?,?)",(*lineage,draft["id"]))
        return draft["id"]

    def decide(self,key,body):
        qid,action,note = body.get("question_id"),body.get("action"),body.get("note","")
        target,expected = body.get("target_point"),body.get("expected_decision")
        if not isinstance(qid,str) or action not in ("defer","clone") or type(expected) is not int or expected<0:
            raise ValueError("请重新选择待处理题目及操作。")
        if not isinstance(note,str) or len(note)>300 or (target is not None and not isinstance(target,str)):
            raise ValueError("人工复核备注最多 300 字。")
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            report = self._header(con.execute("SELECT * FROM edition_reports WHERE id=?",(key,)).fetchone())
            row = con.execute("SELECT body FROM edition_rows WHERE report_id=? AND question_id=?",(key,qid)).fetchone()
            if row is None:
                raise KeyError("此题不在换版报告内。")
            entry = json.loads(row["body"])
            before = con.execute("SELECT * FROM edition_decisions WHERE report_id=? AND question_id=? ORDER BY id DESC LIMIT 1",(key,qid)).fetchone()
            if before and before["action"]=="clone":
                if action=="clone" and before["target_point"]==target:
                    return self._decision(before)
                raise Conflict("这道题已有新版草稿。")
            if expected != (before["id"] if before else 0):
                raise Conflict("复核记录已更新，请刷新报告。")
            if target is not None and target not in {candidate["id"] for candidate in entry["candidates"]}:
                raise ValueError("请选择当前报告中的新版候选片段。")
            new_question = self._clone(con,report,entry,target) if action=="clone" else None
            created = now()
            cursor = con.execute("INSERT INTO edition_decisions(report_id,question_id,action,target_point,note,new_question_id,created) VALUES (?,?,?,?,?,?,?)",
                                 (key,qid,action,target,note.strip(),new_question,created))
            return self._decision(con.execute("SELECT * FROM edition_decisions WHERE id=?",(cursor.lastrowid,)).fetchone())

    @staticmethod
    def _decision(row):
        return {"decision_id":row["id"],**{key:row[key] for key in ("action","target_point","note","new_question_id","created")}}

    def decisions(self,key,qid):
        with self.store.db() as con:
            if not con.execute("SELECT 1 FROM edition_rows WHERE report_id=? AND question_id=?",(key,qid)).fetchone():
                raise KeyError("此题不在换版报告内。")
            rows = con.execute("SELECT * FROM edition_decisions WHERE report_id=? AND question_id=? ORDER BY id DESC LIMIT 80",(key,qid))
            return {"items":[self._decision(row) for row in rows]}

    def example(self):
        filenames = ("数字档案质检实训.md","数字档案质检实训-修订版.md")
        directory = Path(__file__).resolve().parent/"data"
        old,new = [self.store.import_material(name,(directory/name).read_bytes()) for name in filenames]
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            previous = con.execute("SELECT report_id FROM edition_example WHERE key='archival-edition-v1'").fetchone()
            if previous:
                report = previous["report_id"]
            else:
                labels = {"页面采样量","缓存大小","暂停条件","文件交接","双人抽查","目录映射"}
                for chapter in old["chapters"]:
                    for point in chapter["points"]:
                        if point["label"] not in labels:
                            continue
                        plan = {"count":1,"chapter_ids":[chapter["id"]],"types":{"single":1},"difficulty":{"hard":1},
                                "point_counts":{point["id"]:1}}
                        item = generate(old,plan)[0]
                        self.store._insert_question(con,old["id"],{**item,"duplicate":None},"banked","原创教材换版样题")
                if self.assessments:
                    self._example_exam(con,old)
                report = self._create(con,old["id"],new["id"])
                con.execute("INSERT INTO edition_example VALUES (?,?)",("archival-edition-v1",report))
        return self.report(report)

    def _example_exam(self,con,material):
        stamp, key = now(),uuid.uuid4().hex
        template = {"title":"档案质检 · 原教材测验","material_id":material["id"],"duration":20,
                    "sections":[{"title":"原版证据","count":2,"points":10,"type":"single","chapter_id":material["chapters"][0]["id"]}]}
        blueprint = validate_blueprint(template,material)
        con.execute("INSERT INTO assessment_blueprints VALUES (?,?,?,?,?,?)",
                    (key,material["id"],pack(blueprint),1,stamp,stamp))
        snapshot = self.assessments._assemble(con,{**blueprint,"id":key,"version":1},17)
        self.assessments._require_ready(snapshot)
        self.assessments._insert_paper(con,key,blueprint["title"],snapshot,stamp)
