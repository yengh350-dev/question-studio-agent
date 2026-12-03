"""Local-first question authoring API and offline-capable web workbench."""
import argparse
import json
import mimetypes
import os
import re
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import curriculum
import exports
from school_papers import SchoolPapers, edition_view, preview_paper
import pilot
from school_proofs import SchoolProofs
from school_issues import SchoolIssues
from school_word import word_paper
from teaching_sheets import frozen_sheet, teaching_sheet
from assessments import Assessments
from engine import generate
from exam_sessions import ExamSessions
from evidence import material_index
from learner_origin import canonical_origin
from revisions import Editions, STATUSES as EDITION_STATES
from materials import MAX_BYTES
from practice import Practice
from quality import ExamQuality, agent_summary, export_csv as quality_csv
from rescoring import ExamRescoring, agent_summary as rescoring_summary, export_csv as rescoring_csv
from store import Conflict, Store
from tools.workspace_snapshot import DB_DEFAULT, database_fingerprint
from tools.trial_workspace import trial_database, render_trial_html

BASE = Path(__file__).resolve().parent
RELEASE_VERSION = (BASE / "VERSION").read_text(encoding="utf-8").strip()
STATIC = (BASE / "static").resolve()
FORMATS = {
    "xlsx": (exports.xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "docx": (exports.docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "md": (exports.markdown, "text/markdown; charset=utf-8"),
}
CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "host.docker.internal"}


class RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def packet(self, status, data, mime, **headers):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for name, val in headers.items():
            self.send_header(name.replace("_", "-"), val)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, status, value):
        return self.packet(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def read_body(self, maximum):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("请求长度无效。") from exc
        if size < 1 or size > maximum:
            self.close_connection = True
            raise ValueError("请求为空或超过临时处理上限。")
        data = self.rfile.read(size)
        if len(data) != size:
            raise ValueError("上传数据不完整。")
        return data

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            self.close_connection = True
            raise ValueError("请求需使用 JSON。")
        try:
            body = json.loads(self.read_body(512 * 1024))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("JSON 无法读取。") from exc
        if not isinstance(body, dict):
            raise ValueError("JSON 对象格式无效。")
        return body

    def static(self, path):
        file = (STATIC / path.lstrip("/")).resolve()
        if not file.is_relative_to(STATIC) or not file.is_file():
            raise KeyError("找不到该页面。")
        mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        payload = file.read_bytes()
        if file.name in ("index.html", "pilot.html", "learner.html") and self.server.is_field_trial:
            payload = render_trial_html(payload, file.name)
        return self.packet(200, payload, mime)

    def quality_report(self, segments):
        quality = self.server.quality
        key, rest = segments[2], segments[4:]
        if self.command == "POST" and rest == ["snapshots"]:
            return self.json(200,quality.freeze(key,self.read_json().get("digest")))
        if self.command not in ("GET","HEAD"):
            raise KeyError("找不到该页面。")
        snapshot = None
        if len(rest)>=2 and rest[0]=="snapshots":
            snapshot, rest = rest[1], rest[2:]
        if rest == []:
            return self.json(200,quality.report(key,snapshot))
        if rest == ["export"]:
            return self.packet(200,quality_csv(quality.report(key,snapshot)),"text/csv; charset=utf-8",
                               Content_Disposition='attachment; filename="exam-quality.csv"')
        if rest == ["agent-summary"]:
            data = agent_summary(quality.report(key,snapshot))
            return self.packet(200,json.dumps(data,ensure_ascii=False,indent=2).encode(),"application/json; charset=utf-8",
                               Content_Disposition='attachment; filename="exam-quality-agent.json"')
        raise KeyError("找不到该页面。")

    def rescoring_report(self, segments):
        service = self.server.rescoring
        key, rest = segments[2],segments[4:]
        if self.command=="POST":
            if rest==["preview"]:
                return self.json(200,service.preview(key,self.read_json()))
            if rest==["proposals"]:
                return self.json(200,service.create(key,self.read_json()))
            if len(rest)==3 and rest[0]=="proposals" and rest[2]=="decision":
                return self.json(200,service.decide(key,rest[1],self.read_json()))
        if self.command in ("GET","HEAD"):
            if not rest:
                return self.json(200,service.catalog(key))
            if 2<=len(rest)<=3 and rest[0]=="proposals":
                if rest[2:]==["seat-ledger"]:
                    return self.packet(200,service.seat_ledger(key,rest[1]),"text/csv; charset=utf-8",
                                       Content_Disposition='attachment; filename="exam-rescore-seat-ledger.csv"')
                record = service.detail(key,rest[1])
                if len(rest)==2:
                    return self.json(200,record)
                if rest[2]=="export":
                    return self.packet(200,rescoring_csv(record),"text/csv; charset=utf-8",
                                       Content_Disposition='attachment; filename="exam-rescore-impact.csv"')
                if rest[2]=="agent-summary":
                    data = json.dumps(rescoring_summary(record),indent=2).encode()
                    return self.packet(200,data,"application/json; charset=utf-8",
                                       Content_Disposition='attachment; filename="exam-rescore-agent.json"')
        raise KeyError("找不到该页面。")

    def school_paper_route(self, segments, params, method):
        service = self.server.school_papers
        issues = self.server.school_issues
        proofs = self.server.school_proofs
        if len(segments) == 4 and segments[3] == "proof":
            if method == "GET":
                return self.json(200, proofs.desk(segments[2],params.get("code")))
            if method == "POST":
                notice,created = proofs.publish(segments[2],self.read_json())
                return self.json(201 if created else 200,notice)
        if method == "POST" and len(segments)==7 and segments[2]=="issued" and segments[4]=="notices" and segments[6]=="handover":
            if self.read_json():
                raise ValueError("转交登记只需核对印发号和勘误单号。")
            return self.json(200, proofs.hand_over(segments[3],segments[5]))
        if method == "GET" and len(segments)==7 and segments[2]=="issued" and segments[4]=="notices":
            code, sequence, role = segments[3], segments[5], segments[6]
            data = proofs.document(code,sequence,role)
            audience = "教师留存" if role=="teacher" else "学生用"
            name = quote(f"{audience}-勘误单-{code}-{sequence}.docx",safe="")
            return self.packet(200,data,FORMATS["docx"][1],Content_Disposition=f"attachment; filename=errata-{role}.docx; filename*=UTF-8''{name}")
        if len(segments) == 4 and segments[3] == "issues":
            if method == "GET":
                return self.json(200, issues.desk(segments[2]))
            if method == "POST":
                receipt, created = issues.register(segments[2], self.read_json())
                return self.json(201 if created else 200, receipt)
        if method == "GET" and len(segments) in (4, 5) and segments[2] == "issued":
            if len(segments) == 4:
                return self.json(200, issues.find(segments[3]))
            edition = segments[4]
            receipt, binary = issues.find(segments[3], edition)
            label = "教师留存" if edition == "teacher" else "学生用卷"
            classroom = re.sub(r'[^\w\-（）()]+', '-', receipt["class_label"]).strip('-') or "班级"
            name = quote(f"{label}-{classroom}-V{receipt['version']}-{receipt['code']}.docx", safe="")
            return self.packet(200, binary, FORMATS["docx"][1],
                               Content_Disposition=f"attachment; filename={edition}-{receipt['code']}.docx; filename*=UTF-8''{name}")
        if method == "POST" and segments[2:] == ["preview"]:
            return self.json(200, preview_paper(self.read_json()))
        if method == "POST" and len(segments) == 2:
            paper, created = service.create(self.read_json())
            return self.json(201 if created else 200, paper)
        if len(segments)==4 and segments[3]=="revisions":
            if method=="GET":
                return self.json(200,{"items":service.history(segments[2])})
            if method=="POST":
                paper,created=service.revise(segments[2], self.read_json())
                return self.json(201 if created else 200,paper)
        if method == "GET":
            if len(segments) == 2:
                return self.json(200, service.listing(params))
            if len(segments) == 3 or (len(segments) == 4 and segments[3] == "export"):
                paper = service.paper(segments[2], params.get("edition", "student"))
                if len(segments) == 3:
                    return self.json(200, paper)
                edition = "教师卷" if paper["edition"] == "teacher" else "学生卷"
                version = f"-V{paper['edition_number']}" if paper.get("edition_number") else ""
                name = quote(paper["title"] + version + "-" + edition + ".docx",safe="")
                return self.packet(200,word_paper(paper),FORMATS["docx"][1],
                                   Content_Disposition=f"attachment; filename=school-{paper['edition']}.docx; filename*=UTF-8''{name}")
        raise KeyError("找不到该模拟试卷功能。")

    def route(self):
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        segments = path.strip("/").split("/")
        params = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
        store = self.server.store
        assessments = self.server.assessments
        editions = self.server.editions
        practice = self.server.practice
        exams = self.server.exams
        method = "GET" if self.command == "HEAD" else self.command
        origin = self.headers.get("Origin")
        if method == "POST" and origin and urlsplit(origin).netloc != self.headers.get("Host"):
            self.close_connection = True
            return self.json(403, {"error": "请求来源与应用地址不匹配。"})
        if method == "GET" and path == "/api/trial-checks":
            return self.json(200, {**pilot.report(), "release_version": RELEASE_VERSION,
                                  "workspace_mode": "trial" if self.server.is_field_trial else "regular"})
        if method == "GET" and path == "/api/trial-word":
            paper = pilot.sample(params.get("subject"))
            edition = params.get("edition","student")
            result = word_paper(edition_view(paper, edition))
            title = paper["title"] + ("-教师卷" if edition=="teacher" else "-学生卷")
            return self.packet(200, result, FORMATS["docx"][1],
                               Content_Disposition="attachment; filename*=UTF-8''"+quote(title+".docx",safe=""))
        if method == "GET" and path == "/api/teaching-sheet":
            sheet = teaching_sheet(store, assessments, params)
            if params.get("format", "json") == "json":
                return self.json(200, sheet)
            if params["format"] != "docx":
                raise ValueError("请选择 Word 格式。")
            label = "教师卷" if sheet["edition"] == "teacher" else "学生卷"
            name = quote(f"{sheet['title']}-{sheet['grade_title']}-{label}.docx", safe="")
            return self.packet(200,word_paper(sheet),FORMATS["docx"][1],
                               Content_Disposition=f"attachment; filename=worksheet.docx; filename*=UTF-8''{name}")
        if method == "GET" and path == "/api/school-catalog":
            return self.json(200, curriculum.catalog())
        if segments[:2] == ["api","school-papers"]:
            return self.school_paper_route(segments,params,method)
        if len(segments)>=4 and segments[:2]==["api","exam-sessions"] and segments[3]=="quality":
            return self.quality_report(segments)
        if len(segments)>=4 and segments[:2]==["api","exam-sessions"] and segments[3]=="rescoring":
            return self.rescoring_report(segments)
        if method == "GET":
            if path == "/":
                return self.static("index.html")
            if path == "/practice":
                return self.static("learner.html")
            if path.startswith("/static/"):
                return self.static(path.removeprefix("/static/"))
            if path == "/api/health":
                return self.json(200, {"status": "ok", "model_ready": bool(os.getenv("QUESTION_MODEL_URL") and os.getenv("QUESTION_MODEL_NAME")),
                                       "learner_origin": self.server.learner_origin,
                                       "release_version": RELEASE_VERSION, "field_trial": self.server.is_field_trial, "workspace_fingerprint": database_fingerprint(store.path)})
            if path == "/api/exam-sessions":
                return self.json(200,exams.sessions())
            if len(segments)==3 and segments[:2]==["api","exam-sessions"]:
                return self.json(200,exams.report(segments[2]))
            if len(segments)==4 and segments[:2]==["api","exam-sessions"] and segments[3]=="export":
                return self.packet(200,exams.csv(segments[2]),"text/csv; charset=utf-8",
                                   Content_Disposition='attachment; filename="exam-outcomes.csv"')
            if path == "/api/materials":
                return self.json(200, {"items": store.materials()})
            if segments[:2] == ["api","material-revisions"]:
                try:
                    offset,limit = int(params.get("offset","0")),int(params.get("limit","15"))
                except ValueError as failure:
                    raise ValueError("报告分页参数无效。") from failure
                if offset<0 or not 1<=limit<=60:
                    raise ValueError("报告每页可查看 1 至 60 项。")
                if len(segments)==2:
                    return self.json(200,editions.reports(offset,limit))
                if len(segments)==3:
                    state = params.get("state","")
                    if state and state not in EDITION_STATES:
                        raise ValueError("请选择有效的换版差异状态。")
                    return self.json(200,editions.report(segments[2],state,offset,limit))
                if len(segments)==4 and segments[3]=="decisions":
                    return self.json(200,editions.decisions(segments[2],params.get("question_id","")))
            if len(segments) == 3 and segments[:2] == ["api", "materials"]:
                return self.json(200, store.material(segments[2]))
            if len(segments) == 4 and segments[:2] == ["api", "materials"] and segments[3] == "batches":
                return self.json(200, {"items":store.batches(segments[2],params.get("chapter_id"))})
            if len(segments) == 4 and segments[:2] == ["api", "materials"] and segments[3] == "evidence":
                try:
                    offset, limit = int(params.get("offset", "0")), int(params.get("limit", "30"))
                except ValueError as failure:
                    raise ValueError("证据分页参数无效。") from failure
                if not 0 <= offset <= 1600 or not 1 <= limit <= 60:
                    raise ValueError("证据索引每页可查看 1 至 60 条。")
                state = params.get("state", "all")
                if state not in ("all", "supported", "passage"):
                    raise ValueError("请选择有效的证据状态。")
                return self.json(200, material_index(store.material(segments[2]), params.get("chapter_id"),
                                                   params.get("point_id"), offset, limit, state))
            if path == "/api/questions":
                filters = {key: params[key] for key in ("search", "status", "kind", "level", "material_id") if key in params}
                if "ids" in params:
                    filters["ids"] = params["ids"].split(",")
                return self.json(200, {"items": store.questions(**filters)})
            if len(segments) == 3 and segments[:2] == ["api", "questions"]:
                return self.json(200, store.question(segments[2]))
            if path == "/api/blueprints":
                return self.json(200, {"items": assessments.blueprints()})
            if len(segments) == 3 and segments[:2] == ["api", "blueprints"]:
                return self.json(200, assessments.blueprint(segments[2]))
            if path == "/api/papers":
                return self.json(200, {"items": assessments.papers()})
            if path == "/api/paper-pairs":
                return self.json(200, {"items": assessments.pairs()})
            if len(segments) == 3 and segments[:2] == ["api", "paper-pairs"]:
                return self.json(200, assessments.pair(segments[2]))
            if len(segments) == 3 and segments[:2] == ["api", "papers"]:
                version = int(params["version"]) if "version" in params else None
                return self.json(200, assessments.paper(segments[2], version))
            if path == "/api/practice/report":
                version = int(params.get("version", "0"))
                return self.json(200, practice.report(params.get("paper_id", ""), version, params.get("session_id")))
            if path == "/api/learner/attempt":
                return self.json(200, practice.student_attempt(self.learner_credential()))
            if len(segments) == 4 and segments[:3] == ["api", "practice", "attempts"]:
                return self.json(200, practice.teacher_attempt(segments[3]))
        if method == "POST":
            if path == "/api/exam-sessions":
                session=exams.create(self.read_json())
                return self.json(201 if session["created"] else 200,session)
            if len(segments)==4 and segments[:2]==["api","exam-sessions"] and segments[3]=="publish":
                return self.json(200,exams.publish(segments[2],self.read_json()))
            if segments[:2] == ["api","material-revisions"]:
                if len(segments)==2:
                    return self.json(201,editions.create(self.read_json()))
                if len(segments)==3 and segments[2]=="example":
                    self.read_json()
                    return self.json(201,editions.example())
                if len(segments)==4 and segments[3]=="decision":
                    return self.json(201,editions.decide(segments[2],self.read_json()))
            if path == "/api/practice/attempts":
                return self.json(201, practice.create(self.read_json()))
            if len(segments) == 5 and segments[:3] == ["api", "practice", "attempts"]:
                return self.json(200, practice.teacher_action(segments[3], segments[4], self.read_json()))
            if path == "/api/learner/answer":
                return self.json(200, practice.save(self.learner_credential(), self.read_json()))
            if path == "/api/learner/start":
                return self.json(200, exams.start(self.learner_credential(),self.read_json()))
            if path == "/api/learner/submit":
                return self.json(200, practice.submit(self.learner_credential(), self.read_json()))
            if path == "/api/materials":
                filename = Path(params.get("filename", "").replace("\\", "/")).name
                if len(filename) > 180:
                    raise ValueError("文件名过长。")
                return self.json(201, store.import_material(filename, self.read_body(MAX_BYTES)))
            if path == "/api/generate":
                body = self.read_json()
                key = body.get("material_id")
                if not isinstance(key, str):
                    raise ValueError("请选择有效资料。")
                material = store.material(key)
                items = generate(material, body)
                preview = body.get("preview_only") is True
                saved = store.create_questions(material, items, preview, body.get("chapter_ids"))
                return self.json(200 if preview else 201, {
                    "items": saved, "count": len(saved), "preview_only": preview,
                    "counts": {key: dict(Counter(item[key] for item in saved)) for key in ("type", "difficulty", "point_id")},
                    "evidence_counts": dict(Counter(item["evidence"]["basis"] for item in saved if item.get("evidence"))),
                })
            if len(segments) == 4 and segments[:2] == ["api", "questions"] and segments[3] in ("transition", "edit"):
                return self.json(200, store.change(segments[2], self.read_json(), segments[3]))
            if path == "/api/blueprints":
                return self.json(201, assessments.save_blueprint(self.read_json()))
            if len(segments) == 3 and segments[:2] == ["api", "blueprints"]:
                return self.json(200, assessments.save_blueprint(self.read_json(), segments[2]))
            if path == "/api/assembly/preview":
                return self.json(200, assessments.preview(self.read_json()))
            if path == "/api/assembly/pair-preview":
                return self.json(200, assessments.pair_preview(self.read_json()))
            if path == "/api/paper-pairs":
                return self.json(201, assessments.freeze_pair(self.read_json()))
            if path == "/api/papers":
                return self.json(201, assessments.create_paper(self.read_json()))
            if len(segments) == 4 and segments[:2] == ["api", "papers"]:
                if segments[3] == "revisions":
                    return self.json(201, assessments.revise_paper(segments[2], self.read_json()))
                if segments[3] == "export":
                    body = self.read_json()
                    kind, edition = body.get("format"), body.get("edition")
                    if kind not in ("docx", "md") or edition not in ("student", "teacher"):
                        raise ValueError("请选择试卷格式和版本用途。")
                    if type(body.get("version")) is not int or body["version"] < 1:
                        raise ValueError("请选择已冻结的试卷版本。")
                    paper = assessments.paper(segments[2], body["version"])
                    binary = (word_paper(edition_view(frozen_sheet(paper), edition)) if kind == "docx"
                              else exports.paper_markdown(paper, edition == "teacher"))
                    return self.packet(200, binary, FORMATS[kind][1],
                                       Content_Disposition=f'attachment; filename="paper-v{paper["version"]}-{edition}.{kind}"')
            if path == "/api/export":
                body = self.read_json()
                kind = body.get("format")
                ids = body.get("ids")
                if not isinstance(kind, str) or kind not in FORMATS:
                    raise ValueError("请选择有效的导出格式。")
                if not isinstance(ids, list) or not 1 <= len(ids) <= 500 or any(not isinstance(qid, str) for qid in ids):
                    raise ValueError("请勾选 1 至 500 道题。")
                questions = store.export_questions(ids)
                if any(question["status"] != "banked" for question in questions):
                    raise ValueError("导出仅支持已审校入库的题目。")
                writer, mime = FORMATS[kind]
                binary = writer(questions, body.get("answers") is not False)
                return self.packet(200, binary, mime, Content_Disposition=f'attachment; filename="question-studio.{kind}"')
        raise KeyError("找不到所请求的功能。")

    def learner_credential(self):
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        return token if scheme.lower() == "bearer" else None

    def allowed_authority(self):
        values = self.headers.get_all("Host", [])
        if len(values) != 1 or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", values[0]):
            return False
        host = urlsplit("//" + values[0])
        try:
            return host.port != 0 and host.hostname in self.server.teacher_hosts
        except ValueError:
            return False

    def handle_call(self):
        try:
            if not self.allowed_authority():
                self.close_connection = True
                return self.json(421, {"error": "请求地址与配置的工作台地址不匹配。"})
            self.route()
        except Conflict as exc:
            self.json(409, {"error": str(exc)})
        except (ValueError, UnicodeError) as exc:
            self.json(400, {"error": str(exc)})
        except KeyError as exc:
            self.json(404, {"error": exc.args[0]})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as exc:
            self.log_error("unexpected %s", type(exc).__name__)
            self.json(500, {"error": "处理未完成，请确认服务状态并重试。"})

    do_GET = handle_call
    do_HEAD = handle_call
    do_POST = handle_call


def make_server(host, port, db, *, handler=RequestHandler, server_class=ThreadingHTTPServer):
    configured_origin=os.getenv("QUESTION_LEARNER_ORIGIN")
    learner_origin=canonical_origin(configured_origin) if configured_origin else ""
    store = Store(db)
    assessments = Assessments(store)
    server = server_class((host, port), handler)
    server.is_field_trial = Path(db).resolve() == trial_database(BASE / DB_DEFAULT)
    server.store = store
    server.assessments = assessments
    server.school_papers = SchoolPapers(store)
    server.school_issues = SchoolIssues(store)
    server.school_proofs = SchoolProofs(store)
    server.editions = Editions(store,assessments)
    server.practice = Practice(store, assessments)
    server.exams = ExamSessions(store,assessments,server.practice)
    server.quality = ExamQuality(server.exams)
    server.rescoring = ExamRescoring(server.quality)
    server.learner_origin = learner_origin
    allowed = {name.strip().lower() for name in os.getenv("QUESTION_STUDIO_ALLOWED_HOSTS", "").split(",") if name.strip()}
    server.teacher_hosts = LOCAL_HOSTS | allowed | ({host.lower()} if host not in ("", "0.0.0.0") else set())
    return server


def main():
    parser = argparse.ArgumentParser(description="题研工坊本地工作台")
    parser.add_argument("--port", type=int, default=8177)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--db", default=os.getenv("QUESTION_STUDIO_DB", BASE / "runtime/studio.sqlite3"))
    args = parser.parse_args()
    with make_server(args.host, args.port, args.db) as server:
        print(f"题研工坊在线 · http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
