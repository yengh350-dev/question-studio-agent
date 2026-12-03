"""Independent finite-sample oracle for the exam-bench statistics components."""

from collections import Counter
from itertools import combinations
from math import isclose, sqrt
from pathlib import Path
from random import Random
from statistics import NormalDist
import sys


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from quality import analyze


def scatter(values):
    return sum((a-b)**2 for a,b in combinations(values,2))


def corr(left, right):
    cross = sum((a-b)*(x-y) for (a,x),(b,y) in combinations(zip(left,right), 2))
    scale = scatter(left) * scatter(right)
    return cross / sqrt(scale) if scale else None


def alpha(columns):
    total_scatter = scatter([sum(marks) for marks in zip(*columns)])
    return len(columns) * (1 - sum(scatter(col) for col in columns) / total_scatter) / (len(columns)-1) if total_scatter else None


def invert_score(successes, n):
    """Numerically invert the ordinary binomial score test at both bounds."""
    observed = successes / n
    critical = NormalDist().inv_cdf(.975)

    def bisect(lower, upper, target):
        for _ in range(45):
            p = (lower + upper) / 2
            if (observed-p) / sqrt(p*(1-p)/n) > target:
                lower = p
            else:
                upper = p
        return (lower + upper) / 2

    return (bisect(0, observed, critical) if successes else 0,
            bisect(observed, 1, -critical) if successes < n else 1)


def almost(actual, expected, context):
    assert (actual is None if expected is None else actual is not None and isclose(actual,expected,abs_tol=6e-7)), (context,actual,expected)


def standard_items(weights):
    return [{"id": str(i+1), "type": "single" if i % 3 != 2 else "brief", "points": weight,
             "options": ["base", "other", "spare"] if i % 3 != 2 else [],
             "answer": [0] if i % 3 != 2 else "brief rubric", "stem": f"Item {i+1}"}
            for i,weight in enumerate(weights)]


def rows(items, matrix, seed):
    rand = Random(seed)
    result = []
    for row in matrix:
        answers, scores = {}, {}
        for item,mark in zip(items,row):
            idx = item["id"]
            if mark is None:
                assert item["type"] == "brief", ("only teacher grading can be pending", item)
                answers[idx] = "Pending brief answer."
                continue
            if mark or rand.random() < .55:
                if item["type"] == "brief":
                    answers[idx] = "Graded brief answer."
                else:
                    answers[idx] = [0] if mark == item["points"] else [rand.choice([1,2])]
            method = "blank" if idx not in answers else "teacher" if item["type"] == "brief" else "auto"
            scores[idx] = {"points": mark, "method": method}
        result.append({"answers": answers, "scores": scores})
    return result


def assert_computed(items, cases):
    stats = analyze(items,cases)
    mids = [item["id"] for item in items]
    complete = [row for row in cases if set(mids).issubset(row["scores"])]
    expected_alpha = None
    if len(complete) >= 20 and len(items) >= 3:
        expected_alpha = alpha([[row["scores"][key]["points"] for row in complete] for key in mids])
    assert stats["finished_n"] == len(cases) and stats["complete_n"] == len(complete)
    assert stats["alpha"]["n"] == len(complete)
    almost(stats["alpha"]["value"], expected_alpha, "cohort raw alpha")
    by_id = {row["id"]: row for row in stats["items"]}
    assert set(by_id) == set(mids)
    for item in items:
        item_id, maximum = item["id"], item["points"]
        actual = by_id[item_id]
        samples = [row["scores"][item_id]["points"] for row in cases if item_id in row["scores"]]
        responses = [row["answers"][item_id] for row in cases if row["answers"].get(item_id)]
        assert (actual["n_graded"],actual["n_answered"],actual["n_blank"],actual["n_pending"]) == (
            len(samples),len(responses),len(cases)-len(responses),len(cases)-len(samples))
        ratio = sum(samples) / len(samples) if samples else None
        if len(samples) >= 5:
            almost(actual["mean_score"], ratio, (item_id, "mean mark"))
            almost(actual["score_rate"], ratio/maximum, (item_id, "mean fraction"))
        full = actual["full_credit"]
        wins = sum(mark == maximum for mark in samples)
        assert full["n"]==len(samples)
        if item["type"]=="brief":
            assert full["successes"] is None and full["rate"] is None and full["interval"] is None
            assert full["reason"]=="partial_credit"
        elif len(samples) >= 5:
            assert full["successes"]==wins
            almost(full["rate"],wins/len(samples),(item_id,"full-credit fraction"))
        else:
            assert full["successes"] is None and full["rate"] is None
        if item["type"]!="brief" and len(samples) >= 10:
            expected = invert_score(wins,len(samples))
            almost(full["interval"]["lower"], expected[0], (item_id,"Wilson lower"))
            almost(full["interval"]["upper"], expected[1], (item_id,"Wilson upper"))
        else:
            assert full["interval"] is None, (item_id, len(samples), full)
        indicator = actual["item_rest"]
        assert indicator["n"] == len(complete)
        reference = None
        if len(complete) >= 15:
            reference = corr([case["scores"][item_id]["points"] for case in complete],
                             [sum(case["scores"][key]["points"] for key in mids if key != item_id) for case in complete])
        almost(indicator["value"],reference,(item_id,"corrected-item correlation"))
        options = actual["options"]
        assert len(options) == len(item["options"])
        if options:
            hits = Counter(index for response in responses for index in response)
            for option in options:
                n_responding = len(responses)
                assert option["n"] == n_responding
                assert option["selected"] == (hits[option["index"]] if n_responding>=5 else None)
                almost(option["rate"],hits[option["index"]]/n_responding if n_responding>=5 else None,(item_id,"option selection fraction"))
    return stats


def examples():
    items=standard_items([3,5,9,2,6,8])
    for n in (0,4,5,9,10,14,15,19,20,47):
        generated = []
        for i in range(n):
            generated.append([pct if i%max(2,j+1) else (min(2,pct) if j%3==2 else 0)
                              for j,pct in enumerate([3,5,9,2,6,8])])
        assert_computed(items,rows(items,generated,n))
    items=standard_items([4,3,8])
    anti = [[4,0,2] if n%2 else [0,3,2] for n in range(24)]
    stats = assert_computed(items,rows(items,anti,11))
    assert stats["alpha"]["value"] < 0 and stats["items"][2]["item_rest"]["value"] is None
    equal_items = standard_items([4,4,3])
    invariant = [[4,0,1] if n%2 else [0,4,1] for n in range(24)]
    stats=assert_computed(equal_items,rows(equal_items,invariant,11))
    assert stats["alpha"]["value"] is None
    all_limits = [[4,0,8] for _ in range(20)]
    limits=assert_computed(items,rows(items,all_limits,31))
    assert limits["items"][0]["full_credit"]["interval"]["upper"] == 1
    assert limits["items"][1]["full_credit"]["interval"]["lower"] == 0


def randomized():
    random = Random(18547)
    count = 0
    for repeat in range(100):
        maxima = [random.randrange(2,12) for _ in range(random.randrange(3,10))]
        items = standard_items(maxima)
        raw = []
        for j in range(random.randrange(21,65)):
            aptitude = random.random()
            raw.append([None if item["type"] == "brief" and (repeat%3==0 and j%5==0)
                        else random.randrange(0,score+1) if item["type"] == "brief"
                        else score if random.random() <= aptitude else 0
                        for item,score in zip(items,maxima)])
        cases = rows(items,raw,repeat)
        first = assert_computed(items,cases)
        assert first == analyze(items,list(reversed(cases))), "metric or flags depend on response order"
        count += len(items)
    return count


if __name__ == "__main__":
    examples()
    total = randomized()
    print(f"Verified {total} item statistics across 100 synthetic randomly weighted cohorts, plus small-sample thresholds, all-correct/all-zero Wilson, pending/blank distinctions, negative alpha, and zero-variance suppression.")
