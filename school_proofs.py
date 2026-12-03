"""Class-specific errata for previously issued, immutable school papers."""
import json

from exports import OFFICE, REL, W, pack
from school_word import paragraph, styles
from store import Conflict, now


FIELDS = (("stem", "题干", True), ("options", "选项", True), ("answer", "参考答案", False),
          ("rubric", "评分依据", False))


def flatten(snapshot):
    return {q["number"]:q for section in snapshot["sections"] for q in section["items"]}


def differences(original, previous, current):
    """List cumulative amendments, including fields that must be restored after an older notice."""
    result = []
    for number, old in original.items():
        fields = []
        for key, label, public in FIELDS:
            start, last, end = (q.get(key) for q in (old, previous[number], current[number]))
            if start == end and last == end:
                continue
            def display(value):
                if isinstance(value, list):
                    return "\n".join(f"{chr(65+i)}. {option}" for i,option in enumerate(value))
                return str(value or "")
            fields.append({"label":label, "public":public, "before":display(last if start == end else start),
                           "after":display(end), "restored":start == end, "new":last != end})
        if fields:
            result.append({"number":number, "fields":fields})
    return result


def notice_word(receipt, target, sequence, rows, teacher):
    role = "教师留存" if teacher else "学生用"
    heading = f"试卷勘误单 · {role}"
    body = [paragraph(heading, "Title"), paragraph(receipt["title"], "Meta"),
            paragraph(f'{receipt["class_label"]}　{receipt["code"]}　原卷 V{receipt["version"]}　'
                      f'校订稿 V{target["version"]}　第 {sequence} 单', "Meta"),
            paragraph("本单取代同一印发号此前的同用途勘误单。所列各项按本单，其余内容使用原卷。", "Normal")]
    if not teacher and not any(f["public"] for r in rows for f in r["fields"]):
        body.append(paragraph("撤下此前学生用勘误单，全部题面恢复原印发卷。", "Q"))
    for row in rows:
        fields = [f for f in row["fields"] if teacher or f["public"]]
        if not fields:
            continue
        body.append(paragraph(f'第 {row["number"]} 题', "Section", True))
        for field in fields:
            body.append(paragraph(field["label"] + ("　恢复原卷" if field["restored"] else ""), "Q", True))
            prefix = "上单　" if field["restored"] else "原印　"
            body.append(paragraph(prefix+field["before"], "Normal"))
            body.append(paragraph("现用　"+field["after"], "Normal"))
    footer = f'{receipt["code"]}　{role}　第 {sequence} 单　V{target["version"]}'
    body.append('<w:sectPr><w:footerReference w:type="default" r:id="footer"/>'
                '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1100" '
                'w:bottom="1100" w:left="1100" w:footer="420"/></w:sectPr>')
    parts = {"word/document.xml":f'<w:document xmlns:w="{W}" xmlns:r="{OFFICE.rstrip("/")}"><w:body>'
                                 +"".join(body)+'</w:body></w:document>',
             "word/styles.xml":styles(teacher),
             "word/footer.xml":f'<w:ftr xmlns:w="{W}">'+paragraph(footer,"Meta")+'</w:ftr>',
             "word/_rels/document.xml.rels":f'<Relationships xmlns="{REL}"><Relationship Id="styles" Type="{OFFICE}styles" Target="styles.xml"/>'
                                            f'<Relationship Id="footer" Type="{OFFICE}footer" Target="footer.xml"/></Relationships>'}
    return pack(parts,{"word/document.xml":"wordprocessingml.document.main","word/styles.xml":"wordprocessingml.styles",
                       "word/footer.xml":"wordprocessingml.footer"},"word/document.xml")


class SchoolProofs:
    def __init__(self, store):
        self.store = store
        with store.db() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS school_errata (
                code TEXT NOT NULL REFERENCES school_issues(code),
                sequence INTEGER NOT NULL, target TEXT NOT NULL REFERENCES school_papers(id),
                published TEXT NOT NULL, student_doc BLOB, teacher_doc BLOB NOT NULL, handed_at TEXT,
                PRIMARY KEY(code,sequence), UNIQUE(code,target))""")

    def _desk(self, con, paper_id, code):
        root = con.execute("""SELECT COALESCE(root,id) FROM school_papers
            LEFT JOIN school_paper_revisions ON child=id WHERE id=?""", (paper_id,)).fetchone()
        if not root:
            raise KeyError("没有找到这个卷本。")
        family = con.execute("""SELECT p.id, p.snapshot, COALESCE(r.version,1) AS version
            FROM school_papers p LEFT JOIN school_paper_revisions r ON r.child=p.id
            WHERE p.id=? OR r.root=? ORDER BY version""",(root[0],root[0])).fetchall()
        versions, questions = {}, {}
        for row in family:
            snapshot = json.loads(row["snapshot"])
            versions[row["id"]] = {"id":row["id"],"title":snapshot["title"],"version":row["version"]}
            questions[row["id"]] = flatten(snapshot)
        latest = versions[family[-1]["id"]]
        archives = con.execute("""SELECT i.receipt, n.sequence, n.target, n.published, n.handed_at,
                n.student_doc IS NOT NULL AS has_student
            FROM school_issues i LEFT JOIN school_paper_revisions r ON i.paper=r.child
            LEFT JOIN school_errata n ON n.code=i.code
            WHERE i.paper=? OR r.root=? ORDER BY i.rowid, n.sequence DESC""",(root[0],root[0]))
        classes = {}
        for row in archives:
            receipt = json.loads(row["receipt"])
            entry = classes.setdefault(receipt["code"],{"receipt":receipt,"notices":[]})
            if row["sequence"]:
                entry["notices"].append({"sequence":row["sequence"],"target":row["target"],
                                         "version":versions[row["target"]]["version"],"created":row["published"],
                                         "student":bool(row["has_student"]), "handed_at":row["handed_at"]})
        if code and code not in classes:
            raise KeyError("这个印发号不在当前卷本的印发记录中。")
        cached = {}
        for entry in classes.values():
            original = entry["receipt"]["paper_id"]
            last = entry["notices"][0]["target"] if entry["notices"] else original
            if (original,last) not in cached:
                cached[original,last] = differences(questions[original],questions[last],questions[latest["id"]])
            rows = cached[original,last]
            new_fields = [f for r in rows for f in r["fields"] if f["new"]]
            # A replacement notice also carries an earlier student sheet awaiting handover.
            outstanding = next(iter(entry["notices"]), None)
            carry_student = outstanding and outstanding["student"] and not outstanding["handed_at"]
            entry.update(pending=bool(new_fields), student=bool(new_fields) and bool(carry_student or any(f["public"] for f in new_fields)),
                         count=sum(any(f["new"] for f in r["fields"]) for r in rows))
        ordered = sorted(classes.values(),key=lambda item:not item["pending"])
        focus = classes.get(code) if code else next(iter(ordered),None)
        changes = []
        if focus:
            source = focus["receipt"]["paper_id"]
            last = focus["notices"][0]["target"] if focus["notices"] else source
            changes = cached[source,last]
        return {"target":latest,"classes":ordered,"selected":focus["receipt"]["code"] if focus else None,
                "changes":changes}

    def desk(self, paper_id, code=None):
        with self.store.db() as con:
            con.execute("BEGIN")
            return self._desk(con,paper_id,code)

    def publish(self, paper_id, body):
        if set(body)!={"code","target"} or not all(isinstance(v,str) and v for v in body.values()):
            raise ValueError("请选择印发班级和已核对的校订版本。")
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            desk = self._desk(con,paper_id,body["code"])
            target = desk["target"]
            if target["id"] != body["target"]:
                raise Conflict("校订稿已经更新，请重新载入并逐题核对。")
            entry = next(item for item in desk["classes"] if item["receipt"]["code"]==body["code"])
            if entry["notices"] and entry["notices"][0]["target"]==target["id"]:
                return entry["notices"][0], False
            if not entry["pending"]:
                raise ValueError("这份印发卷没有需要新出单的题目变化。")
            sequence = len(entry["notices"])+1
            receipt, changes = entry["receipt"], desk["changes"]
            student = notice_word(receipt,target,sequence,changes,False) if entry["student"] else None
            teacher = notice_word(receipt,target,sequence,changes,True)
            created = now()
            con.execute("INSERT INTO school_errata (code,sequence,target,published,student_doc,teacher_doc) VALUES (?,?,?,?,?,?)",
                        (body["code"],sequence,target["id"],created,student,teacher))
            return {"sequence":sequence,"target":target["id"],"version":target["version"],
                    "created":created,"student":bool(student),"handed_at":None}, True

    def hand_over(self, code, sequence):
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT sequence,handed_at FROM school_errata WHERE code=? ORDER BY sequence DESC LIMIT 1",
                              (code,)).fetchone()
            if not row:
                raise KeyError("未找到已签发的勘误单。")
            if str(row["sequence"]) != sequence:
                raise Conflict("本班已有更新的勘误单，请刷新后核对。")
            moment = row["handed_at"] or now()
            if not row["handed_at"]:
                con.execute("UPDATE school_errata SET handed_at=? WHERE code=? AND sequence=?",
                            (moment,code,row["sequence"]))
            return {"handed_at":moment}

    def document(self, code, sequence, role):
        columns = {"teacher":"teacher_doc","student":"student_doc"}
        if role not in columns or not sequence.isascii() or not sequence.isdecimal() or len(sequence)>8:
            raise KeyError("没有找到这份勘误单。")
        with self.store.db() as con:
            row = con.execute("SELECT "+columns[role]+" FROM school_errata WHERE code=? AND sequence=?",
                              (code,int(sequence))).fetchone()
        if not row or not row[0]:
            raise KeyError("没有找到这份勘误单。")
        return row[0]
