"""Check the isolated portal with an actual timed, parallel 24-seat classroom rehearsal."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learner_gateway import make_portal
from main import make_server


@contextmanager
def http(server):
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()

    def request(path, body=None, credential=None, *, status=200, extra=None, raw=False):
        headers = dict(extra or {})
        if credential:
            headers["Authorization"] = f"Bearer {credential}"
        if body is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(body, ensure_ascii=False).encode()
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=12)
        try:
            connection.request("GET" if body is None else "POST", path, body=body, headers=headers)
            reply = connection.getresponse()
            payload = reply.read()
            assert reply.status == status, (path, reply.status, status)
            return payload if raw else json.loads(payload)
        finally:
            connection.close()

    try:
        yield request
    finally:
        server.shutdown()
        worker.join(timeout=5)
        server.server_close()


def stamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")


def make_session(teacher, opens):
    blueprint = teacher("/api/blueprints", {"title": "课堂通道验收", "material_id": "demo-algorithms",
        "duration": 10, "sections": [{"title": "事实核对", "type": "single", "count": 1, "points": 5}]}, status=201)
    assembled = teacher("/api/assembly/preview", blueprint)
    test_paper = teacher("/api/papers", {"blueprint_id": blueprint["id"], "blueprint_version": blueprint["version"],
        "preview_token": assembled["preview_token"], "seed": assembled["seed"]}, status=201)
    return teacher("/api/exam-sessions", {"title": "课堂通道验收", "paper_id": test_paper["id"], "paper_version": 1,
        "opens_at": stamp(opens), "closes_at": stamp(opens + 140), "duration_minutes": 1,
        "request_id": "gateway-classroom-proof", "aliases": [f"演练-{index+1:02d}" for index in range(24)]}, status=201)


def verify(database):
    clock = [int(datetime(2026, 11, 26, 8, tzinfo=timezone.utc).timestamp())]
    main = make_server("127.0.0.1", 0, database)
    portal = make_portal(0, database)
    main.exams.clock = portal.exams.clock = lambda: clock[0]
    opens = clock[0] + 10
    with http(main) as teacher, http(portal) as learner, ThreadPoolExecutor(max_workers=24) as pool:
        room = make_session(teacher, opens)
        roster = room["invitations"]
        room_path = f"/api/exam-sessions/{room['id']}"
        token = roster[0]["credential"]
        for path in (room_path, "/api/materials", "/api/papers", "/api/questions", "/api/practice/report", "/static/studio.js"):
            learner(path, credential=token, status=404)
        learner(room_path + "/publish", {}, token, status=404)
        teacher("/api/materials", extra={"Host": "unknown.school.example"}, status=421)
        learner("/api/learner/attempt", credential=token, extra={"Origin": "https://unrelated.example"}, status=403)
        learner("/api/learner/attempt", status=404)
        assert b"learner.js" in learner("/practice", raw=True)

        def open_waiting(invite):
            view = learner("/api/learner/attempt", credential=invite["credential"])
            assert view["alias"] == invite["alias"] and view["exam"]["phase"] == "waiting" and view["items"] == []
            return view

        waiting = list(pool.map(open_waiting, roster))
        clock[0] = opens

        def answer_one(index):
            invite, previous = roster[index], waiting[index]
            access = invite["credential"]
            view = learner("/api/learner/start", {"revision": previous["revision"]}, access)
            assert view["exam"]["phase"] == "running" and view["exam"]["deadline"] == stamp(opens+60).replace("+00:00","Z")
            item = view["items"][0]
            assert "answer" not in item and "quote" not in item and view["result"] is None
            saved = learner("/api/learner/answer", {"revision": view["revision"], "item_id": item["id"], "response": [0]}, access)
            assert saved["answered"] == 1
            if index < 8:
                handin = learner("/api/learner/submit", {"revision": saved["revision"]}, access)
                assert handin["exam"]["phase"] == "submitted" and handin["result"] is None
            return saved["revision"], item["id"]

        answered = list(pool.map(answer_one, range(16)))
        clock[0] = opens + 60

        def expired(index):
            access = roster[index]["credential"]
            revision, item = answered[index]
            learner("/api/learner/answer", {"revision": revision, "item_id": item, "response": [1]}, access, status=409)
            finished = learner("/api/learner/attempt", credential=access)
            assert finished["exam"]["phase"] == "expired" and finished["answers"][item] == [0] and finished["result"] is None

        list(pool.map(expired, range(8,16)))
        clock[0] = opens + 140
        result = teacher(room_path)
        assert [result["counts"][key] for key in ("roster","submitted","absent","released")] == [24,16,8,0]
        absent = learner("/api/learner/attempt", credential=roster[-1]["credential"])
        assert absent["exam"]["phase"] == "absent" and absent["items"] == []
        export = teacher(room_path + "/export", raw=True)
        assert all(invite["credential"].encode() not in export for invite in roster)
        selected = [{"id": row["id"], "revision": row["revision"]} for row in result["seats"] if row["state"] == "submitted"]
        published = teacher(room_path + "/publish", {"seats": selected})
        assert published["counts"]["released"] == 16
        assert learner("/api/learner/attempt", credential=token)["exam"]["phase"] == "released"

    with http(make_portal(0,database,origin="https://student.example.org")) as school:
        school("/practice", status=421)
        html = school("/practice", extra={"Host": "student.example.org"}, raw=True)
        assert b"learner.js" in html
    print("PASS: two isolated listeners, 24 concurrent candidates, 8 manual submissions, 8 deadline submissions, 8 absent; CSV and gated release.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="classroom-gateway-") as directory:
        verify(Path(directory) / "classroom.sqlite3")
