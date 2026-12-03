"""Allocate exact quotas, ground drafts in source spans, and flag duplicates."""
import hashlib
import itertools
import json
import os
import random
import re
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from materials import source_points
from evidence import POLICIES, claims_for, derived_question, trace_for

TYPES = ("single", "multiple", "brief", "judge")
LEVELS = ("easy", "medium", "hard")
BASE = Path(__file__).resolve().parent
SCENARIOS = json.loads((BASE / "data/scenarios.json").read_text(encoding="utf-8"))
CHALLENGES = json.loads((BASE / "data/challenge-scenarios.json").read_text(encoding="utf-8"))
TYPE_NAMES = dict(zip(TYPES, ("单选", "多选", "简答", "判断")))
LEVEL_NAMES = dict(zip(LEVELS, ("基础", "进阶", "挑战")))


def quotas(values, keys, count, label):
    if not isinstance(values, dict) or set(values) - set(keys):
        raise ValueError(f"请检查{label}配额。")
    output = []
    for key in keys:
        number = values.get(key, 0)
        if type(number) is not int or not 0 <= number <= count:
            raise ValueError(f"{label}配额必须为 0 至 {count} 的整数。")
        output.extend([key] * number)
    if len(output) != count:
        raise ValueError(f"{label}配额合计应等于总题量 {count}。")
    return output


def allocate(material, request, eligible=None):
    count = request.get("count")
    if type(count) is not int or not 1 <= count <= 50:
        raise ValueError("题量须为 1 至 50 的整数。")
    scope = request.get("chapter_ids")
    valid_chapters = {chapter["id"] for chapter in material["chapters"]}
    if not isinstance(scope, list) or not scope or any(not isinstance(k, str) or k not in valid_chapters for k in scope):
        raise ValueError("请选择当前资料中的有效章节。")
    points = source_points(material, scope)
    kinds = quotas(request.get("types"), TYPES, count, "题型")
    levels = quotas(request.get("difficulty"), LEVELS, count, "难度")
    specified = request.get("point_counts")
    if specified is not None and not isinstance(specified, dict):
        raise ValueError("知识点配额格式无效。")
    if specified:
        targets = quotas(specified, points, count, "知识点")
    else:
        chapters = [[point["id"] for point in chapter["points"] if eligible is None or point["id"] in eligible]
                    for chapter in material["chapters"] if chapter["id"] in scope]
        interleaved = [point for row in itertools.zip_longest(*chapters) for point in row if point]
        if not interleaved:
            raise ValueError("所选范围缺少可推导证据。请查看教材证据台、扩大范围或切换为允许原文题。")
        targets = list(itertools.islice(itertools.cycle(interleaved), count))
    # Pair type and difficulty in a stable mixed order to avoid locking a type to one level.
    levels = levels[::2] + levels[1::2][::-1]
    slots = [
        {"type": kind, "difficulty": level, "point_id": point}
        for kind, level, point in zip(kinds, levels, targets)
    ]
    return slots, points


def normalize(value):
    return re.sub(r"[\W_]+", "", value, flags=re.UNICODE).casefold()


def similarity(a, b):
    left, right = normalize(a), normalize(b)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    if len(left) < 8 or len(right) < 8:
        return 0.0
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def nearest(question, pool):
    best = None
    for candidate in pool:
        if question.get("id") and question["id"] == candidate.get("id"):
            continue
        score = similarity(question["stem"], candidate["stem"])
        if score >= .79 and (best is None or score > best["score"]):
            best = {"id": candidate.get("id"), "stem": candidate["stem"], "score": round(score, 3)}
    return best


def validate(question, point, slot=None):
    required = ("type", "difficulty", "point_id", "stem", "options", "answer", "explanation", "quote", "paragraph_id")
    if not isinstance(question, dict) or any(key not in question for key in required):
        raise ValueError("题目字段缺失。")
    kind = question["type"]
    if kind not in TYPES or question["difficulty"] not in LEVELS:
        raise ValueError("题型或难度超出配置。")
    if any(question[key] != val for key, val in (slot or {}).items()):
        raise ValueError("返回题目与计划不匹配。")
    if question["point_id"] != point["id"] or question["paragraph_id"] != point["id"]:
        raise ValueError("题目证据不属于指定知识点。")
    for key, limit in (("stem", 650), ("explanation", 1200), ("quote", 600)):
        value = question[key]
        if not isinstance(value, str) or not 4 <= len(value.strip()) <= limit:
            raise ValueError(f"{key} 字段为空或长度超出范围。")
    if question["quote"].strip() not in point["quote"]:
        raise ValueError("原文引用与资料无法逐字匹配。")
    options, answer = question["options"], question["answer"]
    if not isinstance(options, list) or any(not isinstance(o, str) or not 1 <= len(o.strip()) <= 520 for o in options):
        raise ValueError("选项格式不正确。")
    if len({normalize(option) for option in options}) != len(options):
        raise ValueError("选项内容重复。")
    if kind == "brief":
        if options or not isinstance(answer, str) or not 2 <= len(answer.strip()) <= 1200:
            raise ValueError("简答题须有文字答案且不含选项。")
    else:
        size = 2 if kind == "judge" else 4
        allowed = {2, 3} if kind == "multiple" else {1}
        if len(options) != size or not isinstance(answer, list) or len(answer) not in allowed:
            raise ValueError("选择题选项或答案数量不符合题型。")
        if any(type(index) is not int or not 0 <= index < size for index in answer) or len(set(answer)) != len(answer):
            raise ValueError("答案索引重复或超出范围。")
        if kind == "judge" and options != ["正确", "错误"]:
            raise ValueError("判断题选项须为正确和错误。")
    sanitized = {key: question[key] for key in required}
    return {**sanitized, "quote": question["quote"].strip(), "stem": question["stem"].strip(),
            "knowledge": point["label"], "chapter_id": point["chapter_id"], "chapter_title": point["chapter_title"],
            "locator": point["locator"]}


def seed_value(*parts):
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


def challenge_question(challenge, kind, point_id, serial):
    scene = challenge["scene"]
    correct, check = challenge["correct"], challenge["verification"]
    distractors = challenge["distractors"]
    variation = serial % 3
    context = ("为缺陷定位制定方案", "准备审查修复方案", "复查边界条件")[variation]
    if kind == "single":
        stem = f"{scene}。{context}时，哪项处理符合上述条件？"
        values = [(correct, True), *((text, False) for text in distractors)]
    elif kind == "multiple":
        stem = f"{scene}。{context}时，哪些处理或验证步骤合理？"
        values = [(correct, True), (check, True),
                  *((distractors[(variation + i) % 3], False) for i in range(2))]
    elif kind == "judge":
        expected = seed_value(point_id, serial) % 2 == 0
        proposed = correct if expected else distractors[variation]
        stem = f"{scene}。{context}时，有人提出「{proposed}」。这一判断或做法符合题设。"
        values = [("正确", expected), ("错误", not expected)]
    else:
        stem = f"{scene}。{context}时，你会如何判断或处理？给出至少一个具体的验证步骤。"
        values = []
    answer = f"{correct}。验证步骤：{check}。"
    return stem, values, answer, challenge["reason"]


def offline_question(slot, point, serial, demo):
    kind, level = slot["type"], slot["difficulty"]
    label, quote = point["label"], point["quote"]
    scenario = SCENARIOS.get(label) if demo else None
    rng = random.Random(seed_value(point["id"], kind, level, serial))
    variation = serial % 3
    challenge = CHALLENGES.get(label) if demo and level == "hard" else None
    if challenge:
        stem, values, correct, reason = challenge_question(challenge, kind, point["id"], serial)
        explain = f"{reason} 教材依据：{quote}"
    elif scenario:
        scene, *choices, correct = scenario
        settings = {
            "easy": ["按照教材原则", "根据对应章节", "结合这一概念"],
            "medium": ["审查处理方案时", "与同事复核处理方案时", "为这次操作定验收标准时"],
            "hard": ["考虑失败边界和证据后", "比较不同策略的失效条件后", "为异常路径设计回归测试时"],
        }[level][variation]
        if kind == "single":
            stem = f"{scene}。{settings}，哪种做法合理？"
            values = [(correct, True), *((choice, False) for choice in choices)]
        elif kind == "multiple":
            stem = f"{scene}。{settings}，哪些做法和解释可以作为处理依据？"
            values = [(correct, True), (quote, True), *((choice, False) for choice in choices[:2])]
        elif kind == "judge":
            expected = (seed_value(point["id"], serial) % 2 == 0)
            stem = f"{scene}。{settings}，有人建议「{correct if expected else choices[variation]}」。这项建议符合教材原则。"
            values = [("正确", expected), ("错误", not expected)]
        else:
            stem = f"{scene}。{settings}，你会怎么处理？请解释理由。"
            values = []
        explain = f"可行做法：{correct}。教材依据：{quote}"
    else:
        correct = quote
        options = [
            "遇到类似情况时，应跳过本段所述前提，默认结论始终适用。",
            "应以名称相似的其他概念替换本段解释，再作决定。",
            "只需记录该知识点名称，实践时无须核对原文条件。",
        ]
        prompts = {
            "easy": ["应用这一内容", "核对学习笔记", "准备课堂练习"],
            "medium": ["比较两个相近概念", "判断一份实现说明", "纠正一份学习记录"],
            "hard": ["审查适用条件", "验证冲突的解释", "判断一个边界案例"],
        }[level]
        lead = f"围绕「{label}」{prompts[variation]}时"
        if kind == "single":
            stem = f"{lead}，哪项判断有原文支持？"
            values = [(correct, True), *((text, False) for text in options)]
        elif kind == "multiple":
            stem = f"{lead}，哪些判断方式或证据有效？"
            values = [(quote, True), ("应逐条核对原文条件，再判断结论是否适用。", True),
                      (options[0], False), (options[1], False)]
        elif kind == "judge":
            expected = seed_value(point["id"], serial) % 2 == 0
            stem = f"{lead}，以下表述受到本段支持：「{quote if expected else options[variation]}」"
            values = [("正确", expected), ("错误", not expected)]
        else:
            stem = f"{lead}，请概括材料的核心判断，并给出需要先核对的条件。"
            values = []
        explain = f"参照原文条件与结论逐项评分。可用证据：{quote}"
    if kind in ("single", "multiple"):
        rng.shuffle(values)
    return {
        **slot, "stem": stem, "options": [text for text, _ in values],
        "answer": [i for i, (_, ok) in enumerate(values) if ok] if values else correct,
        "explanation": explain, "quote": quote, "paragraph_id": point["id"],
    }


def model_questions(slots, points, timeout=24):
    base = os.getenv("QUESTION_MODEL_URL", "").rstrip("/")
    key = os.getenv("QUESTION_MODEL_KEY", "")
    model = os.getenv("QUESTION_MODEL_NAME", "")
    if not (base and model):
        raise ValueError("请在服务端配置 QUESTION_MODEL_URL 和 QUESTION_MODEL_NAME 后启用模型。")
    prompt_file = BASE / "docs/design-and-prompts.md"
    prompt = prompt_file.read_text().split("## Agent 系统提示词", 1)[1].split("## 实施顺序与验证", 1)[0].strip()
    # Constrain all model input to selected evidence. Keep requests small and the batch all-or-nothing.
    output = []
    for start in range(0, len(slots), 10):
        batch = slots[start:start + 10]
        payload = {
            "model": model, "temperature": .1,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": json.dumps({
                             "slots": batch, "evidence": [points[k] for k in dict.fromkeys(s["point_id"] for s in batch)]
                         }, ensure_ascii=False)}],
        }
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        req = Request(f"{base}/chat/completions", data=json.dumps(payload, ensure_ascii=False).encode(), headers=headers)
        try:
            with urlopen(req, timeout=timeout) as response:
                result = json.loads(response.read(2 * 1024 * 1024))
            questions = json.loads(result["choices"][0]["message"]["content"])["questions"]
        except (HTTPError, URLError, TimeoutError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("模型服务请求失败或未返回有效的 JSON。已保留原题库，请检查配置或改用本地出题。") from exc
        if not isinstance(questions, list) or len(questions) != len(batch):
            raise ValueError("模型返回的题量与配置不同，请减小题量或重试。")
        output.extend(questions)
    return output


def _assign_claims(slots, claims, pinned):
    choices = []
    for slot in slots:
        point_id = slot["point_id"]
        possible = [claim for claim in claims[point_id] if point_id not in pinned or claim["id"] == pinned[point_id]]
        choices.append(possible)
    owners = {}

    def move(position, seen):
        slot = slots[position]
        for claim in choices[position]:
            key = claim["canonical_hash"], slot["type"], slot["difficulty"]
            if key in seen:
                continue
            seen.add(key)
            if key not in owners or move(owners[key][0], seen):
                owners[key] = position, claim
                return True
        return False

    for position in sorted(range(len(slots)), key=lambda n: (len(choices[n]), n)):
        move(position, set())
    return {position: claim for position, claim in owners.values()}


def generate(material, request):
    mode = request.get("mode", "local")
    policy = request.get("evidence_policy", "balanced")
    if policy not in POLICIES:
        raise ValueError("请选择有效的证据出题策略。")
    demo = material["id"] == "demo-algorithms"
    if policy == "strict" and (mode != "local" or demo):
        raise ValueError("严格证据策略用于已导入教材的本地出题。")
    pinned = request.get("evidence_claims", {})
    if not isinstance(pinned, dict) or len(pinned) > 50 or any(not isinstance(value, str) for value in pinned.values()):
        raise ValueError("指定的原文证据无效。")
    claims = {}
    if mode == "local" and not demo:
        claims = {key: claims_for(point, material["id"]) for key,point in source_points(material,
                  [chapter["id"] for chapter in material["chapters"]]).items()}
    eligible = None
    if policy == "strict":
        eligible, distinct = set(), set()
        scope = request.get("chapter_ids")
        selected = source_points(material, scope if isinstance(scope, list) else [])
        for key, available in claims.items():
            if key not in selected:
                continue
            fingerprints = {claim["canonical_hash"] for claim in available}
            if fingerprints - distinct:
                eligible.add(key)
                distinct.update(fingerprints)
    slots, points = allocate(material, request, eligible)
    if any(point_id not in {slot["point_id"] for slot in slots} or not any(
            claim["id"] == claim_id for claim in claims.get(point_id, ()))
            for point_id, claim_id in pinned.items()):
        raise ValueError("指定证据不属于本次知识点范围，请回到教材证据台核对。")
    traces = {}
    if mode == "model":
        generated = model_questions(slots, points)
    elif mode == "local":
        occurrences = Counter()
        generated = []
        chosen = _assign_claims(slots, claims, pinned) if claims else {}
        missing = [points[slot["point_id"]]["label"] for i, slot in enumerate(slots) if i not in chosen]
        if missing and (policy == "strict" or any(slot["point_id"] in pinned for i, slot in enumerate(slots) if i not in chosen)):
            labels = "、".join(dict.fromkeys(missing[:5]))
            raise ValueError(f"仍有 {len(missing)} 题缺少独立可推导证据（{labels}）。请增加教材范围、减少重复配额或改用原文题。")
        for i, slot in enumerate(slots):
            key = (slot["point_id"], slot["type"], slot["difficulty"])
            serial = occurrences[key]
            if serial >= 3 and i not in chosen:
                raise ValueError("同知识点的同题型与难度组合过多。请选择更多章节、调整配额或启用模型。")
            occurrences[key] += 1
            point = points[slot["point_id"]]
            if i in chosen:
                question, trace = derived_question(slot, point, chosen[i], serial, random.Random(seed_value(*key, serial)))
                traces[i] = trace
                generated.append(question)
            else:
                question = offline_question(slot, point, serial, demo)
                if not demo:
                    traces[i] = trace_for(point, question["quote"], namespace=material["id"])
                generated.append(question)
    else:
        raise ValueError("不支持的出题方式。")
    result = []
    seen = set()
    for i, (question, slot) in enumerate(zip(generated, slots)):
        item = validate(question, points[slot["point_id"]], slot)
        fingerprint = (item["type"], normalize(item["stem"]))
        if fingerprint in seen:
            raise ValueError("同一批次发现重复题干。请改变配额或增加资料范围。")
        seen.add(fingerprint)
        item = {**item, "mode": mode}
        if i in traces:
            item["evidence"] = traces[i]
        elif mode == "model" and not demo:
            item["evidence"] = trace_for(points[slot["point_id"]], item["quote"], "model-source", material["id"])
        result.append(item)
    return result
