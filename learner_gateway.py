"""Learner-only HTTP listener for a teacher-owned installation."""

import argparse
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from learner_origin import canonical_origin
from main import BASE, RequestHandler, make_server


STATIC_FILES = frozenset({"/practice", "/static/studio.css", "/static/practice.css", "/static/learner.js", "/static/trial-workspace.css"})
READ = frozenset({"/api/learner/attempt"})
WRITE = frozenset({"/api/learner/start", "/api/learner/answer", "/api/learner/submit"})


class LearnerHandler(RequestHandler):
    server_version = "QuestionStudioLearner"
    sys_version = ""

    def setup(self):
        self.request.settimeout(12)
        super().setup()

    def log_request(self, code="-", size="-"):
        # Invitations are URLs with a fragment. Never write a supplied URL or credential to the access log.
        return

    def packet(self, status, data, mime, **headers):
        return super().packet(status, data, mime, Connection="close", **headers)

    def allowed_authority(self):
        hosts = self.headers.get_all("Host", [])
        return len(hosts) == 1 and hosts[0].lower() == self.server.learner_authority

    def route(self):
        self.close_connection = True
        if self.headers.get_all("Transfer-Encoding"):
            return self.json(400, {"error": "不支持此请求传输方式。"})
        if self.command in ("GET", "HEAD"):
            if self.path == "/":
                return self.static("learner.html")
            if self.path in STATIC_FILES:
                return super().route()
        if not ((self.command == "GET" and self.path in READ) or (self.command == "POST" and self.path in WRITE)):
            return self.json(404, {"error": "在考生入口找不到该功能。"})
        origins = self.headers.get_all("Origin", [])
        if origins not in ([], [self.server.learner_origin]) or self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.json(403, {"error": "请在老师发送的考生入口打开此链接。"})
        if len(self.headers.get_all("Authorization", [])) != 1 or not self.learner_credential():
            return self.json(404, {"error": "无效或过期的作答入口。"})
        if self.command == "POST":
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or not re.fullmatch(r"[1-9][0-9]{0,4}", lengths[0]) or int(lengths[0]) > 32768:
                return self.json(400, {"error": "请提交完整且大小合规的作答请求。"})
        return super().route()


class LearnerServer(ThreadingHTTPServer):
    request_queue_size = 128


def make_portal(port, db, origin=None):
    public = canonical_origin(origin) if origin else None
    server = make_server("127.0.0.1", port, db, handler=LearnerHandler, server_class=LearnerServer)
    server.learner_origin = public or f"http://127.0.0.1:{server.server_port}"
    server.learner_authority = urlsplit(server.learner_origin).netloc
    return server


def main():
    parser = argparse.ArgumentParser(description="题研工坊独立考生入口")
    parser.add_argument("--port", type=int, default=8178)
    parser.add_argument("--db", type=Path, default=Path(os.getenv("QUESTION_STUDIO_DB", BASE / "runtime/studio.sqlite3")))
    parser.add_argument("--origin", default=os.getenv("QUESTION_LEARNER_ORIGIN"), help="考生看到的完整站点来源地址")
    args = parser.parse_args()
    try:
        portal = make_portal(args.port, args.db, args.origin)
    except ValueError as exc:
        parser.error(str(exc))
    with portal:
        print(f"题研工坊考生入口监听 http://127.0.0.1:{portal.server_port} · 作答地址 {portal.learner_origin}/practice", flush=True)
        try:
            portal.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
