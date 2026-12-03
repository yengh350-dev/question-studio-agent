"""Conservative text evidence and reproducible item derivations for uploaded lessons."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
import operator
import re
from unicodedata import normalize as unicode_normalize

from materials import source_points

ALGORITHM = "explicit-evidence-v1"
PREFERRED = ("threshold", "condition", "definition", "sequence")
KINDS = {"threshold": "数值边界", "condition": "条件与结论", "definition": "术语定义", "sequence": "操作顺序"}
POLICIES = ("balanced", "strict")
OPS = {
    "不超过": "<=", "不得超过": "<=", "最多": "<=", "至多": "<=", "小于等于": "<=", "≤": "<=",
    "不少于": ">=", "不得少于": ">=", "至少": ">=", "不低于": ">=", "大于等于": ">=", "≥": ">=",
    "小于": "<", "低于": "<", "少于": "<", "less than": "<", "<": "<",
    "大于": ">", "超过": ">", "高于": ">", "more than": ">", ">": ">",
    "at most": "<=", "no more than": "<=", "at least": ">=", "no less than": ">=",
}
COMPARE = {"<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt}
OP_LABEL = {"<=": "小于或等于", ">=": "大于或等于", "<": "小于", ">": "大于"}
OP_EXPR = "|".join(re.escape(key) for key in sorted(OPS, key=len, reverse=True))
UNIT = r"毫秒|秒|分钟|小时|天|周|次|个|人|页|件|份|条|百分点|%|％|毫米|厘米|米|GHz|MHz|GB|MB|KB|ms|secs?|seconds?|mins?|minutes?|hours?|days?"
NUMBER = re.compile(
    rf"(?<![\w.])(?P<cmp>{OP_EXPR})\s*(?:需要|需)?\s*(?P<number>[0-9]{{1,7}}(?:\.[0-9]{{1,3}})?)\s*(?P<unit>{UNIT})(?![A-Za-z0-9.])", re.I | re.ASCII
)
CONDITION = re.compile(r"^(?:(?:当|如果|若)(?P<left>[^，、,。；;]{4,95}?)(?:时)?[，,](?:则|就)?\s*(?P<right>[^。；;]{4,135})|if\s+(?P<enleft>[^,;]{4,100}),\s*(?:then\s+)?(?P<enright>[^;]{4,135}))$", re.I)
DEFINITION = re.compile(r"^(?P<left>[^，、,。：:；;]{2,42}?)(?:是指|指的是|定义为|\s+(?:is defined as|refers to)\s+)(?P<right>[^；;]{4,145})$", re.I)
SEQUENCE = re.compile(r"^.*?(?:依次(?:执行|完成)?|顺序为)\s*[:：]?\s*(?P<list>[^。；;]{7,130})$")
DELIMITERS = re.compile(r"[。？！；;!?]|(?<=\.)\s+(?=[A-Z])")
TENTATIVE = re.compile(r"约为|大约|不一定|可能|通常|建议|可选|左右|大概|近似|本次测试|实测|样本观测|roughly|approximately|usually|about|measured", re.I)
COMPLEX_BOUNDARY = re.compile(r"且|同时|或者|\band\b|\bor\b|示例|反例|例如|仅供参考|是否|怎样|怎么|除非|无需|不再|无须|\bunless\b", re.I)
EXTERIOR_SCOPE = re.compile(r"不得|严禁|不允许|不应|不能|禁止|没有|避免|不必|无须|不是|并非|\bnot\b|\bnever\b|\bavoid\b", re.I)
REJECTED_RULE = re.compile(r"错误的|作废|失效|无效|废止|不成立|不再适用|不要|不应|不推荐|假设|反例|误写|撤销|obsolete|withdrawn|invalid|incorrect|rejected", re.I)
GUARD = re.compile(r"^(?:当(?!前)|若)|如果|否则|\bif\b|\bwhen\b|\bprovided\b", re.I)
SCALARS = re.compile(r"(?<![0-9.])[0-9]+(?:\.[0-9]+)?(?![0-9.])")


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def canonical(text):
    return re.sub(r"\s+", " ", unicode_normalize("NFKC", text)).strip(" 。？！；;!?").casefold()


def option_identity(text):
    return re.sub(r"[\W_]+", "", text).casefold()


def sentences(text):
    start = 0
    for separator in DELIMITERS.finditer(text):
        yield start, separator.start()
        start = separator.end()
    yield start, len(text)


def segment(quote, start, end, role):
    while start < end and quote[start].isspace():
        start += 1
    while end > start and (quote[end - 1].isspace() or quote[end - 1] in ".。!?！？"):
        end -= 1
    return {"role": role, "start": start, "end": end, "text": quote[start:end]}


def _split_steps(text, base, quote):
    for separator in ("→", "、", "，"):
        if separator in text:
            elements = text.split(separator)
            if not 3 <= len(elements) <= 5:
                return []
            offset = base
            out = []
            for index, element in enumerate(elements, 1):
                out.append(segment(quote, offset, offset + len(element), "step-" + str(index)))
                offset += len(element) + len(separator)
            if 3 <= len({option_identity(part["text"]) for part in out}) == len(out) and all(2 <= len(part["text"]) <= 32 for part in out):
                return out
            return []
    return []


def claims_for(point, namespace=""):
    quote = point["quote"]
    found = []
    for start, end in sentences(quote):
        clause = segment(quote, start, end, "clause")
        content, offset = clause["text"], clause["start"]
        if not 8 <= len(content) <= 240 or (end < len(quote) and quote[end] in "?？"):
            continue
        typed = []
        numbers = list(NUMBER.finditer(content))
        if (len(numbers) == 1 and len(SCALARS.findall(content)) == 1 and not GUARD.search(content)
                and not TENTATIVE.search(content) and not COMPLEX_BOUNDARY.search(content) and not REJECTED_RULE.search(content)):
            match = numbers[0]
            size = Decimal(match["number"])
            prefix = content[:match.start()]
            if size <= 1000000 and not EXTERIOR_SCOPE.search(prefix) and not prefix.endswith(("非", "不", "从不")):
                spans = [segment(quote, offset + match.start(key), offset + match.end(key), role)
                         for key, role in (("cmp", "operator"), ("number", "boundary"), ("unit", "unit"))]
                typed.append(("threshold", spans, {"value": match["number"], "unit": match["unit"],
                                                  "operator": OPS[match["cmp"].lower()]}))
        for pattern, kind, roles in (
            (CONDITION, "condition", ("condition", "conclusion")),
            (DEFINITION, "definition", ("concept", "definition")),
        ):
            matched = pattern.fullmatch(content)
            if not matched:
                continue
            names = ("left", "right") if matched["left"] is not None else ("enleft", "enright")
            spans = [segment(quote, offset + matched.start(key), offset + matched.end(key), role)
                     for key, role in zip(names, roles)]
            left, right = (option_identity(span["text"]) for span in spans)
            if left and right and left != right and left not in right and right not in left:
                typed.append((kind, spans, {}))
        match = SEQUENCE.fullmatch(content)
        if match and not TENTATIVE.search(content) and not REJECTED_RULE.search(content) and not EXTERIOR_SCOPE.search(content[:match.start("list")]):
            steps = _split_steps(match["list"], offset + match.start("list"), quote)
            if steps:
                typed.append(("sequence", steps, {}))
        for kind, spans, facts in typed:
            fingerprint = digest(kind + "\0" + canonical(content))
            anchor = digest(json.dumps([ALGORITHM, namespace, point["id"], point["locator"], kind, clause], ensure_ascii=False, sort_keys=True))
            found.append({"id": "ev-" + anchor[:24], "kind": kind, "label": KINDS[kind], "source_hash": anchor,
                          "canonical_hash": fingerprint, "clause": clause, "parts": spans, "facts": facts})
    return sorted(found, key=lambda item: (PREFERRED.index(item["kind"]), item["clause"]["start"]))


def material_index(material, chapter_id=None, point_id=None, offset=0, limit=30, state="all"):
    chapters = material["chapters"]
    if chapter_id and chapter_id not in {chapter["id"] for chapter in chapters}:
        raise KeyError("找不到指定章节。")
    points = source_points(material, [chapter["id"] for chapter in chapters])
    if point_id and (point_id not in points or (chapter_id and points[point_id]["chapter_id"] != chapter_id)):
        raise KeyError("找不到指定原文锚点。")
    analyses = {key: claims_for(point, material["id"]) for key, point in points.items()}
    matches = Counter(anchor["canonical_hash"] for claims in analyses.values() for anchor in claims)
    groups, listing = [], []
    for chapter in chapters:
        entries = []
        for raw in chapter["points"]:
            key = raw["id"]
            unique = {anchor["kind"] for anchor in analyses[key]}
            repeated = sum(matches[anchor["canonical_hash"]] > 1 for anchor in analyses[key])
            entries.append({"id": key, "label": raw["label"], "locator": raw["locator"],
                            "chapter_id": chapter["id"], "chapter_title": chapter["title"],
                            "claims": len(analyses[key]), "kinds": [kind for kind in PREFERRED if kind in unique],
                            "repeated": repeated})
        groups.append({"id": chapter["id"], "title": chapter["title"], "total": len(entries),
                       "supported": sum(item["claims"] > 0 for item in entries)})
        if not chapter_id or chapter["id"] == chapter_id:
            listing.extend(item for item in entries if state == "all" or bool(item["claims"]) == (state == "supported"))
    point = points.get(point_id) if point_id else points.get(listing[offset]["id"]) if offset < len(listing) else None
    detail = None if point is None else {**point, "claims": [{**anchor, "occurrences": matches[anchor["canonical_hash"]]}
                                                             for anchor in analyses[point["id"]]]}
    counts = Counter(anchor["kind"] for claims in analyses.values() for anchor in claims)
    signature = digest(json.dumps([[key, point["quote"], point["locator"]] for key, point in points.items()],
                                  ensure_ascii=False, separators=(",", ":")))
    return {"material_id": material["id"], "title": material["title"], "filename": material["filename"],
            "index_digest": signature, "algorithm": ALGORITHM, "point_count": len(points),
            "supported": sum(bool(items) for items in analyses.values()), "claim_count": sum(counts.values()),
            "unique_claims": len(matches), "claim_types": dict(counts), "chapters": groups,
            "items": listing[offset:offset + limit], "total": len(listing), "offset": offset, "limit": limit, "point": detail}


def trace_for(point, excerpt, basis="passage", namespace=""):
    start = point["quote"].find(excerpt)
    if start < 0:
        raise ValueError("原文引用与资料无法逐字匹配。")
    span = {"role": "source", "start": start, "end": start + len(excerpt), "text": excerpt}
    proof = digest(json.dumps([ALGORITHM, namespace, point["id"], point["locator"], span], ensure_ascii=False, sort_keys=True))
    return {"basis": basis, "span_id": "ev-" + proof[:24], "source_hash": proof, "spans": [span],
            "algorithm": ALGORITHM, "rule": "exact-source", "checks": []}


def _presentation(value):
    return format(value,"f").rstrip("0").rstrip(".") if "." in format(value,"f") else format(value,"f")


def _numeric(claim, kind, level, serial):
    facts = claim["facts"]
    boundary = Decimal(facts["value"])
    unit, op = facts["unit"], facts["operator"]
    step = Decimal(1).scaleb(boundary.as_tuple().exponent)
    start = max(Decimal(0), boundary - step * (1 + serial % 2))
    values = [start + step * index for index in range(4)]
    boundary_display = _presentation(boundary) + unit
    cases = [_presentation(num) + unit for num in values]
    accepts = [COMPARE[op](num, boundary) for num in values]
    prefix = {"easy": "核对原文的阈值条件", "medium": "复核四条测量记录", "hard": "审查阈值两侧与等于阈值的情形"}[level]
    prefix += f"（给定原文阈值表达：{OP_LABEL[op]} {boundary_display}）"
    if kind == "judge":
        index = next((i for i,num in enumerate(values) if num == boundary),0) if level == "hard" else serial % len(values)
        assertion = accepts[index] if serial % 2 else not accepts[index]
        stem = f"{prefix}。仅按本条数值规定，读数为 {cases[index]} 时，阈值命题{'成立' if assertion else '不成立'}。此判断正确。"
        options = [("正确", assertion == accepts[index]), ("错误", assertion != accepts[index])]
        selected = [index]
    elif kind == "brief":
        selected = list(range(2)) if level == "easy" else [0,1,2]
        stem = f"{prefix}。用原文说明边界是否包含等号，并指出 " + "、".join(cases[i] for i in selected) + " 哪些满足这条数值规定。"
        options = []
    else:
        selected = list(range(4))
        right = {(serial+1) % 4} if kind == "single" else {serial % 4, (serial+2) % 4}
        stem = f"{prefix}。只考虑本条数值规定，以下对读数的判断{'哪一项正确' if kind == 'single' else '哪些正确'}？"
        options = [(case + (" 满足阈值条件" if ok == (i in right) else " 不满足阈值条件"), i in right)
                   for i,(case,ok) in enumerate(zip(cases,accepts))]
    checks = [{"case": cases[i], "matches": accepts[i], "reason": f"比较数值 {cases[i]} 与 {boundary_display}，采用「{OP_LABEL[op]}」规则。"}
              for i in selected]
    explain = f"原文阈值为{OP_LABEL[op]} {boundary_display}。"
    answer = explain + "；".join(row["case"] + ("满足" if row["matches"] else "不满足") for row in checks) + "。"
    return stem, options, answer, answer, checks


def _roles(claim, kind, level, serial):
    left, right = (span["text"] for span in claim["parts"])
    role_a, role_b = ("适用前提","原文结论") if claim["kind"] == "condition" else ("待定义术语","原文定义")
    cue = {"easy":"按原文辨认", "medium":"复核笔记的对应关系", "hard":"审查是否把原文关系颠倒"}[level]
    if kind == "brief":
        return (f"{cue}。请分别写出本段的{role_a}和{role_b}。", [],
                f"{role_a}：{left}。{role_b}：{right}。",
                f"先核对{role_a}「{left}」，再核对{role_b}「{right}」。", [])
    definitions = [(f"{role_a}：{left}", True), (f"{role_b}：{right}", True),
                   (f"{role_a}：{right}", False), (f"{role_b}：{left}", False)]
    if kind == "judge":
        idx = (serial + (level != "easy")) % len(definitions)
        statement, supported = definitions[idx]
        stem = f"{cue}。笔记记为「{statement}」，对应角色与原文一致。"
        options = [("正确", supported), ("错误", not supported)]
    elif kind == "single":
        idx = serial % 2
        stem = f"{cue}。把本段的{role_a}和{role_b}放入两列，哪组填写准确？"
        if idx:
            stem = f"{cue}。需要逐项核对{role_a}及{role_b}时，哪份摘录保留了原文对应关系？"
        options = [(f"{role_a}：{a}；{role_b}：{b}", a == left and b == right)
                   for a,b in ((left,right),(right,left),(left,left),(right,right))]
    else:
        stem = f"{cue}。下列两列提要中哪些标注与本段对应关系一致？"
        options = definitions
    explain = f"{role_a}来自「{left}」。{role_b}来自「{right}」。题目只比较对应关系。"
    return stem, options, "", explain, []


def _sequence(claim, kind, level, serial):
    steps = [part["text"] for part in claim["parts"]]
    label = lambda row: " → ".join(row)
    moves = [steps, steps[1:] + steps[:1], list(reversed(steps)), [steps[1],steps[0],*steps[2:]]]
    cue = {"easy":"核对步骤", "medium":"复核操作记录", "hard":"排查操作顺序被调换的情况"}[level]
    if kind == "single":
        stem, options = f"{cue}。哪一项与原文记录的先后顺序完全一致？", [(label(row),row == steps) for row in moves]
    elif kind == "multiple":
        stem = f"{cue}。只比较先后顺序，下列哪些关系符合原文？"
        options = [(f"{steps[a]} 早于 {steps[b]}", a < b) for a,b in ((0,1),(1,2),(1,0),(2,1))]
    elif kind == "judge":
        order = moves[serial % len(moves)]
        stem = f"{cue}。「{label(order)}」与原文顺序一致。"
        options = [("正确",order == steps),("错误",order != steps)]
    else:
        stem, options = f"{cue}。按原文写出应依次完成的步骤。", []
    explanation = "原文顺序为：" + label(steps) + "。"
    return stem, options, explanation, explanation, []


def derived_question(slot, point, claim, serial, rng):
    rule = claim["kind"]
    build = {"threshold": _numeric, "definition": _roles, "condition": _roles, "sequence": _sequence}[rule]
    stem, options, answer, explain, checks = build(claim, slot["type"], slot["difficulty"], serial)
    stem = f"据「{point['label']}」原文（{point['locator']}，第 {claim['clause']['start'] + 1} 字起），{stem}"
    if slot["type"] in ("single", "multiple"):
        rng.shuffle(options)
    quote = claim["clause"]["text"]
    record = {"basis": "derived", "span_id": claim["id"], "source_hash": claim["source_hash"],
              "canonical_hash": claim["canonical_hash"], "spans": [claim["clause"], *claim["parts"]],
              "algorithm": ALGORITHM, "rule": rule, "checks": checks}
    return ({**slot, "stem": stem, "options": [text for text, _ in options],
             "answer": [i for i, (_, correct) in enumerate(options) if correct] if options else answer,
             "explanation": explain, "quote": quote, "paragraph_id": point["id"]}, record)
