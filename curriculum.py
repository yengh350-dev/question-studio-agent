"""Local, reproducible school practice papers organised by a six-three grade path."""
from functools import lru_cache
import random

from data import curriculum_inquiry as inquiry
from data import curriculum_math as maths
from data import curriculum_studio as studio
from data import k12_chinese, k12_english

STAGES = {"primary": ("小学", range(1,7)), "middle": ("初中", range(7,10)), "high": ("高中", range(10,13))}
MODES = {"practice":"专项练习", "mock":"综合模拟卷"}
GRADE_TITLES = "一年级 二年级 三年级 四年级 五年级 六年级 七年级 八年级 九年级 高一 高二 高三".split()
SUBJECTS = {
    "chinese": ("语文","语言与文学"), "math": ("数学","数学与科学"), "english": ("英语","语言与文学"),
    "civics": ("道德与法治","人文与社会"), "politics": ("思想政治","人文与社会"),
    "history": ("历史","人文与社会"), "geography": ("地理","人文与社会"),
    "science": ("科学","数学与科学"), "physics": ("物理","数学与科学"),
    "chemistry": ("化学","数学与科学"), "biology": ("生物学","数学与科学"),
    "information": ("信息科技","技术与实践"), "engineering": ("技术与工程","技术与实践"),
    "music": ("音乐","艺术与运动"), "art": ("美术","艺术与运动"), "pe": ("体育与健康","艺术与运动"),
    "labor": ("劳动","技术与实践"), "project": ("综合实践活动","技术与实践"),
}
ACTIVITIES = {"music","art","pe","labor","project","engineering"}
NOTES = [
    "按小学六年、初中三年、普通高中三年组织。年级主题为本工作台教学样例，可结合当地课程与教材进度选用。",
    "外语先提供英语，一至二年级为校内听说拓展。初中可选综合科学或分科；高中按本校修习进度选用。",
    "艺术提供音乐和美术两类任务。地理、生物等九年级入口也可用于已有内容的复习。",
    "样卷采用原创情境与课堂参考结构，题型、用时及分值由本工作台设定。实践课程使用作品、动作或过程记录评价。",
]
SOURCES=[
    {"title":"教育部《义务教育课程方案（2022年版）》","url":"https://www.moe.gov.cn/srcsite/A26/s8001/202204/W020220420582343217634.pdf"},
    {"title":"教育部《普通高中课程方案》及学科课程标准（2017年版2025年修订，学校转载原件）","url":"https://www.scmlzx.net/news/202511/497838942620618752.html"},
]


def _offered(g):
    ids=["chinese","math","english","civics" if g<=9 else "politics"]
    if g>=7:
        ids+=["history","geography"]
    if g<=9:
        ids+=["science"]
    if g>=8:
        ids+=["physics"]
    if g>=9:
        ids+=["chemistry"]
    if g>=7:
        ids+=["biology"]
    if 3<=g<=8 or g>=10:
        ids+=["information"]
    if g>=10:
        ids+=["engineering"]
    return ids+["music","art","pe","labor","project"]


def _subject_title(subject,g):
    if subject=="english" and g<=2:
        return "英语听说（拓展）"
    if subject=="science" and g>=7:
        return "科学（综合）"
    return SUBJECTS[subject][0]


def _topics(subject,g):
    if subject=="chinese":
        if g<=2:
            return ["听故事抓要点","角色对话","现场叙述"]
        if g<=6:
            return ["语言积累","古诗文","阅读理解","材料阅读","习作表达"]
        return ["语言运用","古诗文阅读","文学阅读","多材料阅读","写作表达"]
    if subject=="english":
        if g<=2:
            return ["听辨指令","日常问候","简单口语互动"]
        return ["听力理解","词句运用","阅读理解","信息提取","口头表达" if g==3 else "书面表达"]
    if subject=="math":
        return maths.TOPICS[g-1].split("·")
    if subject in inquiry.BUILDERS:
        return inquiry.BUILDERS[subject](g,random.Random(0))["topics"]
    return studio.FACTORIES[subject](g,random.Random(0))[1].split("·")


def _duration(subject,g,mode):
    if g<=2:
        return 12 if mode=="practice" else 20
    if subject in ACTIVITIES:
        return 15 if mode=="practice" else 35
    if subject in ("chinese","english"):
        if mode=="practice":
            return 20 if g<=6 else 30
        if subject=="english":
            return 35 if g<=6 else 45 if g<=9 else 55
        return 60 if g<=6 else 75 if g<=9 else 100
    if mode=="practice":
        return 15 if g<=6 else 20
    return (35 if g<=6 else 45) if subject=="math" else 30


def _build(subject,g,rng,mode):
    if subject=="chinese":
        return k12_chinese.build(g,rng,mode)
    if subject=="english":
        return k12_english.build(g,rng,mode)
    if subject=="math":
        return maths.build(g,rng,mode)
    if subject in ACTIVITIES:
        return studio.build(subject,g,rng,mode)
    return inquiry.build(subject,g,rng,mode)


def generate(stage,grade,subject,mode="mock",seed=1):
    if not isinstance(stage,str) or stage not in STAGES or type(grade) is not int or grade not in STAGES[stage][1]:
        raise ValueError("学段与年级不匹配。")
    if not isinstance(subject,str) or subject not in _offered(grade):
        raise ValueError("该年级没有这项学科入口。")
    if not isinstance(mode,str) or mode not in MODES:
        raise ValueError("请选择专项练习或综合模拟。")
    if type(seed) is not int or not 0<=seed<=2**31-1:
        raise ValueError("随机种子应为 0 至 2147483647 的整数。")
    rng=random.Random(f"school-1/{stage}/{grade}/{subject}/{mode}/{seed}")
    sections=_build(subject,grade,rng,mode)
    count=total=0
    for group in sections:
        group["points"]=sum(item["points"] for item in group["items"])
        total+=group["points"]
        for item in group["items"]:
            count+=1
            item["number"]=count
    activity=grade<=2 or subject in ACTIVITIES
    label=("单项活动练习卡" if mode=="practice" else "综合活动练习卡") if activity else ("材料探究模拟卷" if mode=="mock" and subject in inquiry.BUILDERS else MODES[mode])
    title=f"{GRADE_TITLES[grade-1]}{_subject_title(subject,grade)} · {label}"
    notes=["教师按任务提供材料，可根据学生的表达、作品和过程记录观察要点。"] if activity else ["按题组作答，保留推理、计算或引用材料的过程。"]
    return dict(stage=stage,stage_title=STAGES[stage][0],grade=grade,grade_title=GRADE_TITLES[grade-1],
                subject=subject,subject_title=_subject_title(subject,grade),title=title,mode=mode,seed=seed,
                assessment_type="activity" if activity else "paper",duration=_duration(subject,grade,mode),
                total_points=total,item_count=count,sections=sections,notes=notes)


def _profile(stage,g,subject,mode):
    paper=generate(stage,g,subject,mode,1)
    return {"duration":paper["duration"],"total_points":paper["total_points"],"item_count":paper["item_count"],
            "sections":[dict(title=s["title"],points=s["points"],item_count=len(s["items"])) for s in paper["sections"]]}


@lru_cache(maxsize=1)
def catalog():
    stages=[]
    for stage,(title,years) in STAGES.items():
        grades=[]
        for g in years:
            subjects=[]
            for s in _offered(g):
                subjects.append(dict(id=s,title=_subject_title(s,g),group=SUBJECTS[s][1],topics=_topics(s,g),
                                     assessment_type="activity" if g<=2 or s in ACTIVITIES else "paper",
                                     profiles={mode:_profile(stage,g,s,mode) for mode in MODES}))
            grades.append(dict(grade=g,title=GRADE_TITLES[g-1],subjects=subjects))
        stages.append(dict(id=stage,title=title,grades=grades))
    return {"stages":stages,"modes":[dict(id=k,title=v) for k,v in MODES.items()],"notes":NOTES,"sources":SOURCES}
