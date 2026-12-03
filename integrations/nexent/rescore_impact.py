"""Interpret the explicitly downloaded counts for one sealed scoring proposal."""

COUNT = {"type": "integer", "minimum": 0, "maximum": 120}
POLICIES = {"replace": "替换答案", "accept_alternate": "并列认可另一答案", "full_credit": "全员给分"}
FIELDS = {
    "schema_version": {"type": "string", "enum": ["exam-rescore-impact.v1"]},
    "policy": {"type": "string", "enum": list(POLICIES)},
    **{key: COUNT for key in ("up", "down", "unchanged", "released_changed", "complete")},
    "submitted": {**COUNT, "minimum": 5},
}
PACKET = {"type": "object", "properties": FIELDS, "required": list(FIELDS), "additionalProperties": False}


def explain(packet):
    n, up, down, same, released, complete = (packet[name] for name in
        ("submitted", "up", "down", "unchanged", "released_changed", "complete"))
    changed = up + down
    if changed + same != n or complete > n or released > min(changed, complete):
        raise ValueError("变动人数、完整评分人数与已发布受影响人数不相容。请重新导出方案。")
    if packet["policy"] != "replace" and down:
        raise ValueError("并列认可与全员给分策略下，客观题试算不能使原得分下降。")
    checks = []
    if released:
        checks.append(f"优先核对已发布且该题拟变分的 {released} 份答卷。")
    if down:
        checks.append(f"请对照教材和原计分依据复核 {down} 份可能减分的答卷。")
    if n > complete:
        checks.append(f"另有 {n-complete} 份答卷尚未完整评分，整卷比较应使用完整评分分母。")
    if not changed:
        checks.append("本次选定策略对已交卷的该题得分没有影响。")
    return {"policy": POLICIES[packet["policy"]], "submitted": n, "complete": complete,
            "pending": n-complete, "up": up, "down": down, "unchanged": same, "changed": changed,
            "changed_share": round(changed/n, 6), "released_changed": released, "review": checks,
            "basis": "影响来自冻结场次的该道客观题试算。录用方案与正式成绩发布分别由教师处理。"}
