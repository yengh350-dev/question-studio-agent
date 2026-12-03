"""Build a standalone synthetic released exam and a first versioned correction."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from assessments import Assessments
from exam_sessions import ExamSessions
from practice import Practice
from quality import ExamQuality
from rescoring import ExamRescoring
from store import Store
from tools.demo_exam_quality import START, create_demo, scenario


def example(db):
    report = scenario(db)
    store = Store(db)
    assessments = Assessments(store)
    practice = Practice(store,assessments)
    exams = ExamSessions(store,assessments,practice,clock=lambda:START+2000)
    service = ExamRescoring(ExamQuality(exams))
    session = report["session"]["id"]
    roster = exams.report(session)["seats"]
    exams.publish(session,{"seats":[{"id":seat["id"],"revision":seat["revision"]}
                                   for seat in roster if seat["result"] is not None and seat["result"]["pending"]==0][:8]})
    item = service.catalog(session)["items"][1]
    extra = next(i for i in range(len(item["options"])) if i not in item["answer"])
    rule = {"slot":item["slot"],"policy":"accept_alternate","answer":[extra]}
    preview = service.preview(session,rule)
    draft = service.create(session,{**rule,"seal":preview["seal"],"request_id":"example-rescore-edition-1",
                                  "reason":"合成演练：保存一份已采纳的额外选项口径，以演示历史版本。"})
    return service.decide(session,draft["id"],{"revision":draft["revision"],"decision":"adopt","replaces":None,
                                              "note":"合成演练：先归档校正 V1，原成绩继续保留。"})


def main():
    parser = argparse.ArgumentParser(description="生成独立的合成考试答案键复核工作库")
    parser.add_argument("--db",type=Path,required=True,help="必须为尚不存在的工作库路径")
    args = parser.parse_args()
    try:
        record = create_demo(args.db,example)
    except FileExistsError as failure:
        parser.error(str(failure))
    report = record["report"]
    print(f"已创建复核演示库 {args.db}。原已发布 {report['impact']['released']['n']} 份，现存校正 V{record['edition']}。")
    print(f"场次编号 {report['session']['id']}")


if __name__=="__main__":
    main()
