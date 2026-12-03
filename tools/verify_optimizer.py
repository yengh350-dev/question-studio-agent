"""Compare current weighted assembly against an independent exhaustive search on tiny pools."""
from collections import Counter
from itertools import combinations, product
from pathlib import Path
from random import Random
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from assessments import match_blueprint
from optimizer import optimize

LEVELS = ("easy", "medium", "hard")
KINDS = ("single", "multiple", "judge", "brief")
CHAPTERS = ("c1", "c2")
PRIOR = {"easy": 800, "medium": 600, "hard": 400}
WEIGHTS = {"balanced": (5, 3, 3), "coverage": (10, 2, 2), "fresh": (3, 10, 2), "fit": (2, 2, 10)}


def cost(assignments, pool, policy, uses, samples):
    covered = set()
    coverage, exposure, fit = WEIGHTS[policy["preset"]]
    cost = 0
    selected = tuple(q for choice in assignments for q in choice)
    for q in selected:
        alternatives = {item["point_id"] for item in pool if item["stem"] == q["stem"]}
        if len(alternatives) == 1:
            covered.add(q["point_id"])
        scored, n = samples.get((q["question_id"], q["question_version"]), (0, 0))
        prior = PRIOR[q["difficulty"]]
        estimated = prior if n < 8 or q["type"] == "brief" else (1000 * scored + 8 * prior + (n + 8) // 2) // (n + 8)
        difference = (abs(estimated - 10 * policy["target_ease"]) + 5) // 10
        cost += exposure * min(100, uses.get(q["stem"], 0) * 10) + fit * difference
    return (-len(selected), cost + coverage * 100 * (len(selected) - len(covered)))


def brute(groups, pool, policy, uses, samples):
    possible = []
    for group in groups:
        subset = [q for q in pool if all(not group[key] or group[key] == q[key] for key in ("type", "difficulty", "chapter_id"))]
        possible.append([choice for size in range(group["count"] + 1) for choice in combinations(subset, size)])
    best = (0, 0)
    for assignments in product(*possible):
        stems = [q["stem"] for choice in assignments for q in choice]
        if len(stems) == len(set(stems)):
            best = min(best, cost(assignments, pool, policy, uses, samples))
    return best


def fixture(rng):
    groups = [{"count": rng.randint(1, 3), "title": f"g{i}", "points": 2,
               "chapter_id": rng.choice(("", "", *CHAPTERS)),
               "type": rng.choice(("", "", "", *KINDS)), "difficulty": rng.choice(("", "", *LEVELS))}
              for i in range(rng.randint(1, 3))]
    pool = [{"stem": "s" + str(rng.randrange(5)), "point_id": "p" + str(rng.randrange(3)),
             "question_id": f"q{i}", "question_version": rng.randrange(1, 4),
             "type": rng.choice(KINDS), "difficulty": rng.choice(LEVELS), "chapter_id": rng.choice(CHAPTERS)}
            for i in range(rng.randint(1, 7))]
    uses = Counter({f"s{i}": rng.randrange(15) for i in range(5)})
    samples = {}
    for item in pool:
        n = rng.randrange(20)
        samples[(item["question_id"], item["question_version"])] = (rng.randrange(n + 1), n)
    policy = {"preset": rng.choice(tuple(WEIGHTS)), "target_ease": rng.randrange(20, 96)}
    return {"sections": groups}, pool, policy, uses, samples


def main():
    rng = Random(26011217)
    improved = infeasible = 0
    for trial in range(400):
        blueprint, pool, policy, uses, samples = fixture(rng)
        baseline = match_blueprint(blueprint, pool, trial)
        result = optimize(blueprint, pool, trial, policy, (uses, samples), baseline)
        stats = result["optimization"]
        expected = brute(blueprint["sections"], pool, policy, uses, samples)
        observed = (-result["assigned"], stats["selected"]["objective"])
        assert expected == observed, (trial, expected, observed, blueprint, pool, policy, uses, samples)
        assert stats["selected"]["objective"] <= stats["baseline"]["objective"]
        assert result["assigned"] == baseline["assigned"]
        assert result == optimize(blueprint, list(reversed(pool)), trial, policy, (uses, samples), baseline)
        improved += stats["selected"]["objective"] < stats["baseline"]["objective"]
        infeasible += not result["ready"]
    print(f"400 exact exhaustive-oracle cases, {improved} strict weight/objective improvements over same-pool max matching, {infeasible} infeasible quotas retained.")


if __name__ == "__main__":
    main()
