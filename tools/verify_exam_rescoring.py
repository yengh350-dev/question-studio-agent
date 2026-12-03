"""Verify exact rescoring, review editions, and the teacher seat ledger over HTTP."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from csv import reader
from fractions import Fraction
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learner_gateway import make_portal
from main import make_server
from tools.verify_classroom_gateway import http, stamp

T0 = 1_801_234_560


class Client:
    def __init__(self, server, request):
        self.port = server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.request = request

    def get(self, path, *, token=None, expected=200):
        return self.request(path, credential=token, status=expected)

    def post(self, path, body, *, token=None, expected=200):
        return self.request(path, body, credential=token, status=expected)

    def decide(self, path, body, *, expected):
        # For an actual race either caller may win. Preserve both HTTP results.
        connection = HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            connection.request("POST", path, json.dumps(body).encode(), {"Content-Type": "application/json"})
            reply = connection.getresponse()
            data = reply.read()
            choices = (expected,) if isinstance(expected, int) else expected
            assert reply.status in choices, (path, reply.status, choices)
            return reply.status, json.loads(data)
        finally:
            connection.close()


def new_paper(server):
    for question in server.store.questions():
        if question["status"] == "draft":
            question = server.store.change(question["id"], {
                "version": question["version"], "status": "review",
            }, "transition")
        if question["status"] == "review":
            server.store.change(question["id"], {
                "version": question["version"], "status": "banked", "ack_duplicate": True,
            }, "transition")
    blueprint = server.assessments.save_blueprint({
        "title": "试评分独立验收卷", "material_id": "demo-algorithms", "duration": 25,
        "sections": [{"title": kind, "count": 1, "points": points, "type": kind}
                     for kind, points in (("single", 3), ("multiple", 5), ("brief", 9))],
    })
    preview = server.assessments.preview(blueprint)
    return server.assessments.create_paper({
        "blueprint_id": blueprint["id"], "blueprint_version": 1, "preview_token": preview["preview_token"],
    })


def items_from(paper):
    questions={}
    for section in paper["snapshot"]["sections"]:
        for item in section["items"]:
            slot = str(len(questions)+1)
            questions[slot] = {**item,"id":slot,"points":section["points"]}
    return questions


def official_state(server):
    with server.store.db() as con:
        practice = [tuple(row) for row in con.execute("SELECT * FROM practice_attempts ORDER BY id")]
        papers = [tuple(row) for row in con.execute("SELECT * FROM assessment_versions ORDER BY paper_id,version")]
        ledger = [tuple(row) for row in con.execute("SELECT * FROM practice_events ORDER BY id")]
    return practice,papers,ledger


def cohort(teacher,learner,clock,paper):
    aliases=[f"QA-PRIVATE-CANDIDATE-{i:02d}" for i in range(14)]
    aliases[1]="＝"+aliases[1]
    opens,closes=T0+11,T0+101
    tests={"paper_id":paper["id"],"paper_version":paper["version"],"request_id":"recalculus-qa-session",
           "title":"答案影响独立验证","aliases":aliases,"opens_at":stamp(opens),"closes_at":stamp(closes),"duration_minutes":1}
    session=teacher.post("/api/exam-sessions",tests,expected=201)
    base="/api/exam-sessions/"+session["id"]
    control=teacher.post("/api/exam-sessions",{**tests,"request_id":"recalculus-control-session","aliases":[aliases[0]]},expected=201)
    teacher.post("/api/practice/attempts",{"paper_id":paper["id"],"paper_version":1,"alias":aliases[0]},expected=201)
    items=items_from(paper)
    first,multiple,brief=list(items.values())
    original=set(multiple["answer"])
    spare=next(i for i in range(len(multiple["options"])) if i not in original)
    alternate={min(original),spare}
    assert original!=alternate and len(original)>=2
    masks=[original,alternate,original|alternate,set(),{spare},{min(original)}]*2
    first_other=[next(i for i in range(len(first["options"])) if i not in first["answer"])]

    config={"slot":2,"policy":"replace","answer":sorted(alternate)}
    teacher.post(base+"/rescoring/preview",config,expected=409)
    clock[0] = opens
    done=session["invitations"][:len(masks)]

    def answer(i, seat):
        token=seat["credential"]
        gate="/api/learner/"
        item_calls={"1":list(first["answer"]) if i%3 else first_other,
                    "2":sorted(masks[i]),"3": "QA-PRIVATE-ANSWER-"+str(i)}
        choice=learner.post(gate+"start",{"revision":1},token=token)
        for key,response in item_calls.items():
            if response:
                choice=learner.post(gate+"answer",{"revision":choice["revision"],"item_id":key,"response":response},token=token)
        if i%2==0:
            learner.post(gate+"submit",{"revision":choice["revision"],"confirm_blanks":True},token=token)
        return item_calls

    with ThreadPoolExecutor(max_workers=6) as pool:
        homework = list(pool.map(lambda pair:answer(*pair),enumerate(done)))
    answer(0,control["invitations"][0])
    clock[0] = closes
    assert teacher.get(base)["counts"]["submitted"]==12
    assert teacher.get("/api/exam-sessions/"+control["id"])["counts"]["submitted"]==1

    base_scores=[]
    assert len(done) == len(homework)
    for i,(seat,items_answers) in enumerate(zip(done,homework)):
        at=f"/api/practice/attempts/{seat['id']}"
        record=teacher.get(at)
        if i>=10:
            manual=None
        else:
            manual=(i*3)%10
            teacher.post(at+"/mark",{"revision":record["revision"],"item_id":"3","points":manual,
                                      "feedback":"QA-PRIVATE-FEEDBACK-PASS"})
        base_scores.append({"answers":items_answers,"points":[first["points"] if i%3 else 0,
                                                                 multiple["points"] if masks[i]==original else 0,manual]})
    return session,control,items,config,done,base_scores


def assess_changes(rows, slot, item, policy, answer):
    correct=frozenset(item["answer"])
    alternative=frozenset(answer or [])
    proven=[]
    for sample in rows:
        raw=frozenset(sample["answers"].get(str(slot))) if sample["answers"].get(str(slot)) else frozenset()
        before = sample["points"][slot-1]
        full = policy=="full_credit" or bool(raw) and (raw==alternative or policy=="accept_alternate" and raw==correct)
        after = item["points"] if full else 0
        prior_total = sum(sample["points"]) if None not in sample["points"] else None
        proven.append((before,after,prior_total,prior_total+after-before if prior_total is not None else None))
    return proven


def reconcile(proof,rows, released, item, plan):
    cases=assess_changes(rows,plan["slot"],item,plan["policy"],plan.get("answer"))
    cohorts={"all": list(range(len(cases))), "released": sorted(released),
             "unreleased": [i for i in range(len(cases)) if i not in released],
             "complete": [i for i,(_,_,before,_) in enumerate(cases) if before is not None],
             "pending": [i for i,(_,_,before,_) in enumerate(cases) if before is None]}
    maximum=item["points"]
    stats=proof["impact"]
    assert proof["cohort"]=={"roster":14,"manual":6,"deadline":6,"absent":2}
    for name,subset in cohorts.items():
        old_marks=[cases[i][0] for i in subset]
        new_marks=[cases[i][1] for i in subset]
        deltas=[new-old for old,new in zip(old_marks,new_marks)]
        reference={"n":len(subset),"raises":sum(d>0 for d in deltas),"lowers":sum(d<0 for d in deltas),
                   "unchanged":deltas.count(0),"baseline_full":old_marks.count(maximum),"scenario_full":new_marks.count(maximum),
                   "delta_total":sum(deltas),"blank":sum(not rows[i]["answers"][str(plan["slot"])] for i in subset)}
        if name=="complete":
            reference["mean_before"]=round(float(Fraction(sum(cases[i][2] for i in subset),len(subset))),4) if subset else None
            reference["mean_after"]=round(float(Fraction(sum(cases[i][3] for i in subset),len(subset))),4) if subset else None
        assert stats[name]==reference,(plan,name,stats[name],reference)
    all_changes=Counter(after-before for before,after,_,_ in cases)
    released_changes=Counter(cases[i][1]-cases[i][0] for i in released)
    assert stats["distribution"]==[{"delta":delta,"n":n,"released":released_changes[delta]} for delta,n in sorted(all_changes.items())]
    before_scores=Counter(before for _,_,before,_ in cases if before is not None)
    after_scores=Counter(after for _,_,_,after in cases if after is not None)
    assert stats["complete_scores"]==[{"points":key,"before":before_scores[key],"after":after_scores[key]}
                                      for key in sorted(before_scores.keys()|after_scores.keys())]
    assert proof["rule"]=={"policy":plan["policy"],"answer":sorted(plan.get("answer") or [])}


def seat_ledger(teacher, url, record, seats, rows, items, released):
    expected_columns=["考生代号","卷面题号","原题分","备选题分","分差","原成绩已发布","原卷面总分","备选卷面总分"]
    with urlopen(teacher.origin+url,timeout=6) as response:
        assert response.status==200
        assert response.headers.get_content_type()=="text/csv" and response.headers.get_content_charset()=="utf-8"
        assert response.headers.get("Cache-Control")=="no-store"
        assert response.headers.get("Content-Disposition")=="attachment; filename=\"exam-rescore-seat-ledger.csv\""
        data=response.read()
    assert data.startswith(b"\xef\xbb\xbf")
    csv=data.decode("utf-8-sig")
    note,header,*body=reader(StringIO(csv))
    assert note and note[0] and header==expected_columns, (note,header)
    assert len(body)==len(seats)==12
    assert all(len(line)==len(expected_columns) for line in body)
    by_alias={line[0]:line[1:] for line in body}
    assert len(by_alias)==len(body), "seat aliases must be unique in scene"
    slot=record["slot"]
    policy=record["report"]["rule"]
    expectation=assess_changes(rows,slot,items[str(slot)],policy["policy"],policy["answer"])
    labels={"released":"是","unreleased":"否"}
    assert len(seats) == len(expectation)
    for i,(seat,expected) in enumerate(zip(seats,expectation)):
        alias=seat["alias"]
        key="'"+alias if alias.startswith("＝") else alias
        old,new,old_total,new_total=expected
        published=labels["released" if i in released else "unreleased"]
        values=[str(slot),str(old),str(new),str(new-old),published,
                str(old_total) if old_total is not None else "",str(new_total) if new_total is not None else ""]
        assert by_alias.pop(key)==values,(i,values)
    assert not by_alias
    impact=record["report"]["impact"]
    deltas=Counter(int(line[4]) for line in body)
    expected=Counter({row["delta"]:row["n"] for row in impact["distribution"]})
    assert deltas==expected and sum(int(line[4]) for line in body)==impact["all"]["delta_total"]
    assert sum(line[5]=="是" for line in body)==impact["released"]["n"]==len(released)
    assert sum(not line[6] and not line[7] for line in body)==impact["pending"]["n"]==2
    assert all(seat["credential"] not in csv and seat["id"] not in csv for seat in seats)
    assert "QA-PRIVATE-ANSWER" not in csv and "QA-PRIVATE-FEEDBACK" not in csv
    return len(body)


def verify(server, teacher, learner, clock, paper):
    session,other,items,replace,seats,rows=cohort(teacher,learner,clock,paper)
    base = f"/api/exam-sessions/{session['id']}/rescoring"
    pre_release = teacher.post(base + "/preview", replace)
    other_base=f"/api/exam-sessions/{other['id']}/rescoring"
    token=seats[0]["credential"]
    learner.get(base,token=token,expected=404)
    learner.post(base+"/preview",replace,token=token,expected=404)
    initial=teacher.get(base)
    assert [row["slot"] for row in initial["items"]]==[1,2] and not initial["proposals"]
    assert pre_release["impact"]["released"]["n"]==0

    def submit(plan, preview, ident, *, expected=200, path=base, reason="QA-教师核对本题冻结判分口径。"):
        return teacher.post(path+"/proposals",{**plan,"seal":preview["seal"],"request_id":ident,"reason":reason},expected=expected)

    def decide(key, *, expected=200, revision=1, action="adopt", replaces=None):
        return teacher.decide(base+"/proposals/"+key+"/decision",{"decision":action,"revision":revision,"replaces":replaces,
                                                               "note":"QA-保存比较后的教师书面决定。"},expected=expected)

    def read(key, expected=200):
        return teacher.get(base+"/proposals/"+key,expected=expected)

    pending_release=submit(replace,pre_release,"before-publish-unsafe-old")
    released={0,1}
    releasable=[]
    for i in sorted(released):
        key=seats[i]["id"]
        rev=teacher.get(f"/api/practice/attempts/{key}")["revision"]
        releasable.append({"id":key,"revision":rev})
    teacher.post(f"/api/exam-sessions/{session['id']}/publish",{"seats":releasable})
    assert not read(pending_release["id"])["current_seal"]
    decide(pending_release["id"],expected=409)
    submit(replace,pre_release,"new-stale-release-seal",expected=409)
    decide(pending_release["id"],action="decline")

    baseline=official_state(server)
    learner_baseline=learner.get("/api/learner/attempt",token=token)
    assert learner_baseline["state"]=="released" and learner_baseline["marks"]["2"]["points"]==items["2"]["points"]
    for invalid in [{**replace,"slot":3}, {**replace,"slot":True},{**replace,"answer":[True]}, {**replace,"answer":[0,0]},
                    {**replace,"answer":items["2"]["answer"]}, {**replace,"policy":"full_credit"}]:
        teacher.post(base+"/preview",invalid,expected=400)
    scenario_plans=[replace,{**replace,"policy":"accept_alternate"},{"slot":2,"policy":"full_credit"}]
    reports=[teacher.post(base+"/preview",plan) for plan in scenario_plans]
    assert len({proof["seal"] for proof in reports})==3
    for plan,report in zip(scenario_plans,reports):
        reconcile(report,rows,released,items["2"],plan)
    preview_equivalent=teacher.post(base+"/preview",{**replace,"answer":list(reversed(replace["answer"]))})
    assert preview_equivalent==reports[0]
    assert [report["impact"]["all"]["delta_total"] for report in reports]==[0,10,50]
    assert [report["impact"]["all"]["scenario_full"] for report in reports]==[2,4,12]
    assert official_state(server)==baseline
    submit(scenario_plans[1],reports[0],"different-policy-seal-bad",expected=409)
    submit(replace,reports[0],"different-session-seal-bad",path=other_base,expected=409)

    with ThreadPoolExecutor(4) as pool:
        group=list(pool.map(lambda _:submit(replace,reports[0],"test-racing-proposal-id"),range(4)))
    one=group[0]
    assert all(packet==one for packet in group) and len(one["events"])==1
    assert one["report"]==reports[0] and one["current_seal"]
    submit(replace,reports[0],"test-racing-proposal-id",reason="不相同的人工理由。",expected=409)
    alternate=submit(scenario_plans[1],reports[1],"test-alternate-answers")
    full=submit(scenario_plans[2],reports[2],"test-full-credit-answers")
    with ThreadPoolExecutor(2) as pool:
        decisions=list(pool.map(lambda record:decide(record["id"],expected=(200,409)),[one,alternate]))
    assert sorted(code for code,_ in decisions)==[200,409]
    winning=next(packet for code,packet in decisions if code==200)
    losing=next(row for row in (one,alternate) if row["id"]!=winning["id"])
    assert winning["edition"]==1 and winning["status"]=="adopted"
    assert read(losing["id"])["status"]=="pending"
    decide(losing["id"],expected=409)
    decide(losing["id"],revision=2,replaces=winning["id"],expected=409)
    newstatus,second=decide(losing["id"],replaces=winning["id"])
    assert newstatus==200 and second["status"]=="adopted" and second["edition"]==2
    old=read(winning["id"])
    assert old["status"]=="superseded" and old["report"]==winning["report"]
    assert old["events"][0]["related_proposal"]==second["id"]
    assert second["events"][0]["related_proposal"]==winning["id"]
    assert learner.get("/api/learner/attempt",token=token)==learner_baseline
    assert official_state(server)==baseline

    def ledger_of(record, source=base):
        return source+"/proposals/"+record["id"]+"/seat-ledger"

    checked_rows=seat_ledger(teacher,ledger_of(second),second,seats,rows,items,released)
    for unavailable in (winning,full,pending_release):
        teacher.get(ledger_of(unavailable),expected=409)
    teacher.get(ledger_of(second,other_base),expected=404)
    learner.get(ledger_of(second),token=token,expected=404)
    assert learner.get("/api/learner/attempt",token=token)==learner_baseline
    assert official_state(server)==baseline

    summary=teacher.get(base+"/proposals/"+second["id"]+"/agent-summary")
    assert set(summary)=={"schema_version","policy","up","down","unchanged","released_changed","complete","submitted"}
    expectation=second["report"]["impact"]
    assert summary["submitted"]==expectation["all"]["n"]==12 and summary["complete"]==10
    maker=base+"/proposals/"+second["id"]+"/export"
    with urlopen(teacher.origin+maker,timeout=6) as response:
        assert response.headers.get_content_type()=="text/csv"
        csv=response.read().decode("utf-8-sig")
    for packet in (summary,csv,second,teacher.get(base)):
        dump=json.dumps(packet,ensure_ascii=False)
        assert token not in dump and not any(value in dump for value in ("QA-PRIVATE-CANDIDATE","QA-PRIVATE-ANSWER","QA-PRIVATE-FEEDBACK"))
    teacher.get(other_base+"/proposals/"+second["id"],expected=404)
    control_report=teacher.post(other_base+"/preview",replace)
    assert control_report["impact"]["all"]["n"]==1
    smaller=submit(replace,control_report,"small-cohort-summary-test",path=other_base)
    teacher.get(other_base+"/proposals/"+smaller["id"]+"/agent-summary",expected=409)
    first_plan={"slot":1,"policy":"replace","answer":[next(index for index in range(len(items["1"]["options"])) if index not in items["1"]["answer"])]}
    first_report=teacher.post(base+"/preview",first_plan)
    reconcile(first_report,rows,released,items["1"],first_plan)
    separate=submit(first_plan,first_report,"separate-objective-item-slot")
    decide(separate["id"],replaces=second["id"],expected=409)
    assert decide(separate["id"])[1]["edition"]==1
    tracked=read(second["id"])
    assert tracked["status"]=="adopted" and tracked["edition"]==2
    assert official_state(server)==baseline

    updated_item=teacher.get(f"/api/practice/attempts/{seats[10]['id']}")
    teacher.post(f"/api/practice/attempts/{seats[10]['id']}/mark",{"revision":updated_item["revision"],"item_id":"3",
                    "points":6,"feedback":"独立待批补录。"})
    rows[10]["points"][2]=6
    after_mark=teacher.post(base+"/preview",scenario_plans[2])
    assert after_mark["seal"]!=reports[2]["seal"]
    reconcile(after_mark,rows,released,items["2"],scenario_plans[2])
    assert after_mark["impact"]["complete"]["n"]==11 and not read(full["id"])["current_seal"]
    assert not read(second["id"])["current_seal"]
    after_real_mark=official_state(server)
    teacher.get(ledger_of(second),expected=409)
    assert official_state(server)==after_real_mark
    assert read(full["id"])["report"]==reports[2]
    decide(full["id"],replaces=second["id"],expected=409)
    submit(scenario_plans[2],reports[2],"new-stale-mark-seal",expected=409)

    with server.store.db() as con:
        changed={**second["report"],"observed_at":"2027-01-01T00:00:00Z"}
        con.execute("UPDATE rescoring_proposals SET report=? WHERE id=?",(json.dumps(changed),second["id"]))
    read(second["id"],expected=409)
    print("PASS: 36 exact multiple-answer scores. Replace Δ0, alternate Δ+10, full credit Δ+50.")
    print(f"PASS: {checked_rows} individual teacher CSV rows against exact marks, aggregate shifts/release/pending counts, formula quoting, no-store, and stale/superseded/pending/declined/wrong-scene/learner access rejections. No official grade or learner view changed.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="exam-rescoring-") as directory:
        db = Path(directory) / "session.sqlite3"
        with make_server("127.0.0.1", 0, db) as main, make_portal(0, db) as portal:
            clock = [T0]
            main.exams.clock = portal.exams.clock = lambda: clock[0]
            paper = new_paper(main)
            with http(main) as teacher, http(portal) as learner:
                verify(main, Client(main, teacher), Client(portal, learner), clock, paper)
