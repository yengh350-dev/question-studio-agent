"""Create an isolated synthetic classroom using the ordinary assessment and attempt APIs."""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from assessments import Assessments
from engine import generate
from exam_sessions import ExamSessions, iso
from practice import Practice
from quality import ExamQuality, items_for
from store import Store

START = int(datetime(2026, 6, 16, 2, 0, tzinfo=timezone.utc).timestamp())


def frozen_paper(store, assessments):
    material = store.material("demo-algorithms")
    kinds = ("single","multiple","judge","brief")
    plans = {"count":12,"chapter_ids":[chapter["id"] for chapter in material["chapters"]],
             "types":dict.fromkeys(kinds,3),"difficulty":{"easy":3,"medium":5,"hard":4}}
    store.create_questions(material,generate(material,plans))
    for question in store.questions():
        if question["status"]=="draft":
            question = store.change(question["id"],{"version":question["version"],"status":"review"},"transition")
        if question["status"]=="review":
            store.change(question["id"],{"version":question["version"],"status":"banked","ack_duplicate":True},"transition")
    blueprint = assessments.save_blueprint({"title":"算法与可靠性 · 单元测验","material_id":material["id"],
        "duration":25,"sections":[{"title":title,"type":kind,"count":count,"points":points} for title,kind,count,points in
            [("概念与边界","single",3,6),("综合判断","multiple",2,8),("实例判断","judge",1,6),("情境论证","brief",2,12)]]})
    preview = assessments.preview(blueprint)
    return assessments.create_paper({"blueprint_id":blueprint["id"],"blueprint_version":1,
                                     "preview_token":preview["preview_token"]})


def scenario(db):
    store = Store(db)
    assessments = Assessments(store)
    practice = Practice(store,assessments)
    clock = [START-60]
    exams = ExamSessions(store,assessments,practice,clock=lambda:clock[0])
    quality = ExamQuality(exams)
    paper = frozen_paper(store,assessments)
    session = exams.create({"request_id":"local-quality-demo-v1","title":"可靠性工程 · 合成课堂演练",
        "paper_id":paper["id"],"paper_version":1,"duration_minutes":25,"opens_at":iso(START),
        "closes_at":iso(START+1800),"aliases":[f"合成席-{i:02d}" for i in range(1,37)]})
    items = list(items_for(paper))
    outcomes = []
    rng = random.Random(218)
    for index,seat in enumerate(session["invitations"][:34]):
        clock[0] = START+index
        skill = (index*11%34)/33
        token = seat["credential"]
        revision = exams.start(token,{"revision":1})["revision"]
        grades = {}
        for item_index,item in enumerate(items,1):
            key = str(item_index)
            if item["type"]=="brief":
                if index%13==0:
                    continue
                response = "先描述条件与证据，再举一个边界案例说明操作选择。"
                grades[key] = max(0,min(item["points"],round(1+skill*item["points"]+rng.uniform(-1.4,1.4))))
            else:
                if item_index!=1 and (index+item_index*3)%17==0:
                    continue
                chance = {1:1,2:1-skill,3:.26+skill*.6,4:.43+skill*.5,5:.17+skill*.72,6:.31+skill*.65}[item_index]
                if rng.random()<chance:
                    response = item["answer"]
                else:
                    distractor = next(option for option in range(len(item["options"])) if option not in item["answer"])
                    response = [distractor]
            revision = practice.save(token,{"revision":revision,"item_id":key,"response":response})["revision"]
        if index%3!=0:
            practice.submit(token,{"revision":revision,"confirm_blanks":True})
        outcomes.append((seat["id"],grades))
    clock[0]=START+1900
    before = quality.report(session["id"])
    quality.freeze(session["id"],before["digest"])
    for seat_id, grades in outcomes[:30]:
        revision = practice.teacher_attempt(seat_id)["revision"]
        for item_id,points in grades.items():
            revision = practice.teacher_action(seat_id,"mark",{"revision":revision,"item_id":item_id,"points":points,
                "feedback":"合成课堂演练的示例批阅。"})["revision"]
    return quality.report(session["id"])


def create_demo(destination,builder=scenario):
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        raise FileExistsError(f"已存在工作库：{destination}")
    with TemporaryDirectory(prefix=".quality-demo-",dir=destination.parent) as stage:
        tmp = Path(stage)/"classroom.sqlite3"
        report = builder(tmp)
        with Store(tmp).db() as con:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        os.link(tmp,destination)
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description="用实际作答事件生成独立的合成班级诊断工作库")
    parser.add_argument("--db",type=Path,required=True,help="必须为尚不存在的工作库路径")
    args = parser.parse_args()
    try:
        report = create_demo(args.db)
    except FileExistsError as error:
        parser.error(str(error))
    print(f"已创建诊断演示库 {args.db}。交卷 {report['finished_n']} 份，完整评分 {report['complete_n']} 份。")
    print(f"场次编号 {report['session']['id']}")
