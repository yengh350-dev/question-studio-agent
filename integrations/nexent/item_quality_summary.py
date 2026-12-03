"""Review an operator-provided aggregate without accessing any classroom records."""

from math import sqrt

SCHEMA = "question-studio.exam-quality-summary.v1"
COUNT = {"type": "integer", "minimum": 0, "maximum": 120}
NULL_COUNT = {**COUNT, "type": ["integer", "null"]}


def object_of(fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


ITEM = object_of({
    "slot": {"type": "integer", "minimum": 1, "maximum": 50},
    "scored_n": COUNT,
    "mean_fraction": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
    "full_n": NULL_COUNT,
    "rest_n": COUNT,
    "rest_r": {"type": ["number", "null"], "minimum": -1, "maximum": 1},
})
PACKET = object_of({
    "schema": {"type": "string", "enum": [SCHEMA]},
    "submitted": {**COUNT, "minimum": 10},
    "items": {"type": "array", "minItems": 1, "maxItems": 50, "items": ITEM},
    "reliability": object_of({"complete_n": COUNT,
        "alpha": {"type": ["number", "null"], "minimum": -1e15, "maximum": 1}}),
})


def wilson(successes, total):
    z = 1.959963984540054
    ratio = successes / total
    divisor = 1 + z*z/total
    midpoint = (ratio + z*z/(2*total)) / divisor
    half = z * sqrt(ratio*(1-ratio)/total + z*z/(4*total*total)) / divisor
    return {"lower": round(max(0, midpoint - half), 6), "upper": round(min(1, midpoint + half), 6)}


def explain(packet):
    n, items, reliability = (packet[key] for key in ("submitted", "items", "reliability"))
    complete, alpha = reliability["complete_n"], reliability["alpha"]
    if complete > n or (alpha is not None and (complete < 20 or len(items) < 3)):
        raise ValueError("全份完整计分数或内部一致性口径不可能，请重新导出。")
    if sorted(item["slot"] for item in items) != list(range(1, len(items)+1)):
        raise ValueError("题号应从 1 开始连续且互不重复。")
    result, flags = [], []
    for item in sorted(items, key=lambda row: row["slot"]):
        slot, scored, mean, full, paired, rest = (item[key] for key in
            ("slot", "scored_n", "mean_fraction", "full_n", "rest_n", "rest_r"))
        if not complete <= scored <= n or paired != complete:
            raise ValueError(f"第 {slot} 题分母不一致，请重新导出。")
        if ((scored < 10 and (mean is not None or full is not None))
                or (rest is not None and (paired < 15 or len(items) == 1))
                or (full is not None and (full > scored or (mean is not None and full / scored > mean + 1e-6)))):
            raise ValueError(f"第 {slot} 题计分或小样本抑制口径不一致。")
        interval = wilson(full, scored) if full is not None else None
        result.append({**item, "full_credit_wilson_95": interval})
        checks = (
            (1, rest is not None and rest <= -.20, "题余相关为负，请优先核对答案和评分依据"),
            (3, interval and interval["upper"] < .40, "满分比例偏低，请核对教学范围与题目表述"),
            (4, interval and interval["lower"] > .80, "满分比例偏高，请检查题目是否用于基础达标"),
            (5, rest is not None and -.20 < rest < .15, "区分偏弱，请结合教学目标复核题目"),
            (7, scored < 10, "可计分样本不足，补齐评分后再判断"),
        )
        flags.extend((priority, slot, label) for priority, condition, label in checks if condition)
    return {
        "submitted": n, "reliability": reliability, "items": result,
        "review": [{"slot": slot, "check": label} for _,slot,label in sorted(flags)],
        "basis": "按教师提交的匿名同场同卷摘要解读。低样本、缺分和不适用通过空值保留。复核提示须由教师确认。",
    }
