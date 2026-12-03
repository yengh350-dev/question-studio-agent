"""Compare paired-paper placement with independent exhaustive enumeration."""

from collections import Counter
from itertools import combinations, product
from pathlib import Path
from random import Random
import re
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from assessments import match_blueprint
from parallel import balance, solve_pair

LEVELS = ("easy", "medium", "hard")
KINDS = ("single", "multiple", "judge", "brief")
CHAPTERS = ("c1", "c2")
WEIGHTS = {"balanced": (5, 3, 3), "coverage": (10, 2, 2), "fresh": (3, 10, 2), "fit": (2, 2, 10)}
PRIOR = dict(zip(LEVELS, (800, 600, 400)))


def stem(item):
    return re.sub(r"[\W_]+", "", item["stem"]).casefold()


def accepts(group, item):
    return all(not group[field] or group[field] == item[field] for field in ("type", "difficulty", "chapter_id"))


def blueprint(groups):
    return {"sections": groups, "question_count": sum(g["count"] for g in groups),
            "total_points": sum(g["count"] * g["points"] for g in groups)}


def group(label, count, points, kind="", level="", chapter=""):
    return {"title": label, "count": count, "points": points, "type": kind, "difficulty": level, "chapter_id": chapter}


def item(label, expression, point, kind="single", level="easy", chapter="c1", version=1):
    return {"question_id": label, "question_version": version, "stem": expression, "point_id": point,
            "type": kind, "difficulty": level, "chapter_id": chapter}


def small_fixture(rng):
    groups = [
        group(f"g{index}", rng.randint(1, 2), rng.randrange(1, 5),
              rng.choice(("", "", *KINDS)), rng.choice(("", "", *LEVELS)),
              rng.choice(("", "", *CHAPTERS)))
        for index in range(rng.randint(1, 2))
    ]
    pool = [
        item(f"q{index}", rng.choice(("S-0", "s0", "s1", "s2", "s3", "s4")),
             f"p{rng.randrange(3)}", rng.choice(KINDS), rng.choice(LEVELS), rng.choice(CHAPTERS),
             rng.randrange(1, 5))
        for index in range(rng.randint(1, 7))
    ]
    exposures = Counter({stem(q): rng.randrange(15) for q in pool})
    observations = {}
    for q in pool:
        n = rng.randrange(18)
        observations[(q["question_id"], q["question_version"])] = (rng.randrange(n + 1), n)
    policy = {"preset": rng.choice(tuple(WEIGHTS)), "target_ease": rng.randrange(18, 98)}
    return blueprint(groups), pool, rng.randrange(3), policy, (exposures, observations)


def grouped_assignments(groups, pool):
    choices = []
    for group in groups:
        compatible = [q for q in pool if accepts(group, q)]
        choices.append([variant for n in range(group["count"] + 1) for variant in combinations(compatible, n)])
    for form in product(*choices):
        flat = tuple(q for section in form for q in section)
        stems = set(map(stem, flat))
        if len(stems) == len(flat):
            yield stems, flat


def score_form(items, reuse_weight, fit_weight, history, target_ease):
    exposures, observations = history
    result = 0
    for q in items:
        prior = PRIOR[q["difficulty"]]
        right, sample = observations.get((q["question_id"], q["question_version"]), (0, 0))
        ease = prior
        if sample >= 8 and q["type"] != "brief":
            ease = (1000 * right + 8 * prior + (sample + 8) // 2) // (sample + 8)
        result += reuse_weight * min(100, 10 * exposures.get(stem(q), 0))
        result += fit_weight * ((abs(ease - 10 * target_ease) + 5) // 10)
    return result


def exhaustive_pair(groups, pool, max_overlap, policy, history):
    cover_weight, reuse_weight, fit_weight = WEIGHTS[policy["preset"]]
    label_map = {}
    for q in pool:
        label_map.setdefault(stem(q), set()).add(q["point_id"])
    candidates = []
    for names, picked in grouped_assignments(groups, pool):
        points = {next(iter(label_map[key])) for key in names if len(label_map[key]) == 1}
        cost = score_form(picked, reuse_weight, fit_weight, history, policy["target_ease"])
        candidates.append((names, points, cost))
    best = (0, 0, 0)
    for (stems_a, points_a, cost_a), (stems_b, points_b, cost_b) in product(candidates, repeat=2):
        overlap = len(stems_a & stems_b)
        if overlap > max_overlap:
            continue
        filled = len(stems_a) + len(stems_b)
        coverage = len(points_a | points_b)
        best = min(best, (-filled, overlap, (filled - coverage) * 100 * cover_weight + cost_a + cost_b))
    return best


def verify_pair(spec, pool, seed, cap, policy, history, first=None):
    first = match_blueprint(spec, pool, seed) if first is None else first
    result = solve_pair(spec, pool, seed, cap, policy, history, first)
    groups = spec["sections"]
    selected = []
    for form in result["forms"]:
        keys = []
        assert len(form) == len(groups)
        for desired, actual in zip(groups, form):
            assert actual["assigned"] == len(actual["items"]) <= desired["count"]
            assert actual["shortage"] == desired["count"] - actual["assigned"]
            assert all(accepts(desired, q) for q in actual["items"])
            keys.extend(stem(q) for q in actual["items"])
        assert len(keys) == len(set(keys))
        selected.append(set(keys))
    assert len(selected[0] & selected[1]) == result["overlap"] <= cap
    expected = exhaustive_pair(groups, pool, cap, policy, history)
    measured = (-result["filled"], result["overlap"], result["combined_cost"])
    assert measured == expected, (seed, measured, expected, spec, pool, policy)
    assert result == solve_pair(spec, list(reversed(pool)), seed, cap, policy, history, first)
    if result["ready"]:
        oriented = result["balance"]
        assert oriented["after_gap"] <= oriented["before_gap"]
        assert result["stats"][0]["points"] == result["stats"][1]["points"] == spec["total_points"]
    return result


def orientation_oracle():
    spec = blueprint([group("a", 2, 1), group("b", 2, 2)])
    items = [item(f"q{i}", f"s{i}", f"p{i}") for i in range(7)]
    shared = item("r-alt", "s1", "p1")
    fixed = [
        [[items[0], items[1]], [items[2], items[3]]],
        [[items[4], items[5]], [shared, items[6]]],
    ]
    ease = {"q0":80,"q1":70,"q2":12,"q3":95,"q4":20,"q5":30,"r-alt":53,"q6":62}
    features = {name:{"expected_ease_pct":value,"exposure":0} for name,value in ease.items()}
    pairs = []
    for index, desired in enumerate(spec["sections"]):
        a, b = [sorted(fixed[form][index], key=lambda q: (ease[q["question_id"]], stem(q), q["question_id"]))
                for form in (0, 1)]
        pairs.extend((left, right, desired["points"]) for left,right in zip(a,b))
    best = float("inf")
    for switches in product((False, True), repeat=len(pairs)):
        left, right, mark_left, mark_right = [], [], 0, 0
        for choice, (a, b, points) in zip(switches, pairs):
            if choice:
                a, b = b, a
            left.append(stem(a))
            right.append(stem(b))
            mark_left += points * ease[a["question_id"]]
            mark_right += points * ease[b["question_id"]]
        if len(left) == len(set(left)) and len(right) == len(set(right)):
            best = min(best, abs(mark_left - mark_right))
    oriented, measures = balance(spec, fixed, features)
    assert measures["after_gap"] == round(best / spec["total_points"], 2)
    assert sorted(q["question_id"] for f in fixed for g in f for q in g) == sorted(
        q["question_id"] for f in oriented for g in f for q in g
    )
    return measures


def sequential_trap():
    groups = [group("必选单选", 1, 2, kind="single"), group("不限题型", 1, 2)]
    spec = blueprint(groups)
    pool = [item("x1","X1","p1"),item("x2","X2","p2"),
            item("y1","Y1","p3",kind="judge"),item("y2","Y2","p4",kind="judge")]
    for seed in range(100):
        first = match_blueprint(spec,pool,seed)
        if all(q["type"]=="single" for sec in first["sections"] for q in sec["items"]):
            break
    else:
        raise AssertionError("The baseline trap should occur for a stable seed")
    result = verify_pair(spec,pool,seed,0,{"preset":"balanced","target_ease":70},(Counter(),{}),first)
    assert result["filled"] == 4 and result["baseline"] == {"first":2,"second":1}
    return seed


if __name__ == "__main__":
    random = Random(161227)
    filled = strictly_better = 0
    for seed in range(400):
        spec, pool, max_overlap, policy, history = small_fixture(random)
        result = verify_pair(spec, pool, seed, max_overlap, policy, history)
        filled += result["ready"]
        strictly_better += result["filled"] > sum(result["baseline"].values())
    print(f"400 exact paired cardinality/overlap/cost oracle cases, {filled} complete, {strictly_better} joint-fill improvements.")
    print(f"Sequential trap seed {sequential_trap()}, visited one independently enumerated orientation case: {orientation_oracle()}.")
