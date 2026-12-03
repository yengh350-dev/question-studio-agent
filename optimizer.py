"""Exact, reproducible min-cost maximum flow for a constrained test blueprint."""
from collections import Counter
from heapq import heappop, heappush

from engine import normalize, seed_value

PRESETS = {
    "balanced": {"coverage": 5, "exposure": 3, "fit": 3},
    "coverage": {"coverage": 10, "exposure": 2, "fit": 2},
    "fresh": {"coverage": 3, "exposure": 10, "fit": 2},
    "fit": {"coverage": 2, "exposure": 2, "fit": 10},
}
PRIOR = {"easy": 800, "medium": 600, "hard": 400}
MIN_SAMPLES = 8


class Flow:
    def __init__(self):
        self.edges = []

    def node(self):
        self.edges.append([])
        return len(self.edges) - 1

    def arc(self, a, b, cap, cost=0):
        forward = [b, len(self.edges[b]), cap, cost]
        reverse = [a, len(self.edges[a]), 0, -cost]
        self.edges[a].append(forward)
        self.edges[b].append(reverse)
        return forward

    def solve(self, source, sink, limit):
        """Successive shortest paths with non-negative reduced costs."""
        potentials = [0] * len(self.edges)
        sent = 0
        while sent < limit:
            distances = [None] * len(self.edges)
            paths = [None] * len(self.edges)
            distances[source] = 0
            queue = [(0, source)]
            while queue:
                cost, node = heappop(queue)
                if cost != distances[node]:
                    continue
                for arc in self.edges[node]:
                    dest, _, cap, weight = arc
                    if not cap:
                        continue
                    alt = cost + weight + potentials[node] - potentials[dest]
                    if distances[dest] is None or alt < distances[dest]:
                        distances[dest] = alt
                        paths[dest] = (node, arc)
                        heappush(queue, (alt, dest))
            if paths[sink] is None:
                break
            for node, distance in enumerate(distances):
                if distance is not None:
                    potentials[node] += distance
            node = sink
            while node != source:
                previous, arc = paths[node]
                arc[2] -= 1
                self.edges[node][arc[1]][2] += 1
                node = previous
            sent += 1
        return sent


def fingerprint(question):
    return normalize(question["stem"])


def group_accepts(group, question):
    return all(not group[key] or group[key] == question[key] for key in ("type", "difficulty", "chapter_id"))


def evidence_features(question, reused, observations, target):
    prior = PRIOR[question["difficulty"]]
    correct, samples = observations.get((question["question_id"], question["question_version"]), (0, 0))
    measured = question["type"] != "brief" and samples >= MIN_SAMPLES
    estimated = (1000 * correct + 8 * prior + (samples + 8) // 2) // (samples + 8) if measured else prior
    return {"exposure": reused, "exposure_penalty": min(100, reused * 10),
            "fit_penalty": (abs(estimated - target) + 5) // 10,
            "expected_ease_pct": estimated / 10, "basis": "smoothed" if measured else "tag",
            "samples": samples if question["type"] != "brief" else 0}


def assess_cost(weights, features):
    return weights["exposure"] * features["exposure_penalty"] + weights["fit"] * features["fit_penalty"]


def evaluate(groups, features, coverage, weights):
    keys = [fingerprint(item) for group in groups for item in group["items"]]
    facts = [features[item["question_id"]] for group in groups for item in group["items"]]
    covered = sorted({coverage[key] for key in keys if coverage[key]})
    duplicate_points = len(keys) - len(covered)
    counts = {"knowledge": len(covered), "reused": sum(row["exposure"] > 0 for row in facts),
              "mean_exposure": round(sum(row["exposure"] for row in facts) / len(facts), 2) if facts else None,
              "mean_fit_gap": round(sum(row["fit_penalty"] for row in facts) / len(facts), 2) if facts else None,
              "history_supported": sum(row["basis"] == "smoothed" for row in facts),
              "item_count": len(facts), "objective": 100 * weights["coverage"] * duplicate_points
              + sum(assess_cost(weights, fact) for fact in facts)}
    return {**counts, "point_ids": covered}


def shortages(groups, candidates):
    """Follow alternating assignments from each incomplete group to prove its deficit."""
    assigned_to = {fingerprint(item): index for index, group in enumerate(groups) for item in group["items"]}
    witnesses = {}
    for start, group in enumerate(groups):
        if not group["shortage"]:
            continue
        reachable = {start}
        keys = set()
        queue = [start]
        for index in queue:
            for _, key, _, _ in candidates[index]:
                keys.add(key)
                owner = assigned_to.get(key)
                if owner is not None and owner not in reachable:
                    reachable.add(owner)
                    queue.append(owner)
        ids = tuple(sorted(reachable))
        demand = sum(groups[i]["count"] for i in ids)
        witnesses[ids] = {"groups": [groups[i]["title"] for i in ids], "demand": demand,
                          "candidates": len(keys), "minimum_missing": demand - len(keys)}
    return list(witnesses.values())


def optimize(blueprint, pool, seed, strategy, history, baseline):
    groups = blueprint["sections"]
    weights = PRESETS[strategy["preset"]]
    target = strategy["target_ease"] * 10
    exposures, observations = history
    demand = sum(group["count"] for group in groups)
    tie_multiplier = demand * 1023 + 1
    network = Flow()
    source, sink = network.node(), network.node()
    group_nodes = [network.node() for _ in groups]
    for group, node in zip(groups, group_nodes):
        network.arc(node, sink, group["count"])
    variants = {}
    reasons = {}
    for question in pool:
        key = fingerprint(question)
        if key:
            variants.setdefault(key, []).append(question)
            reasons[question["question_id"]] = evidence_features(question, exposures[key], observations, target)

    knowledge_groups = {}
    coverage = {}
    pending = [[] for _ in groups]
    for key, items in sorted(variants.items()):
        point_ids = {question["point_id"] for question in items}
        point = next(iter(point_ids)) if len(point_ids) == 1 else ""
        coverage[key] = point
        knot = network.node()
        if point not in knowledge_groups:
            knowledge_groups[point] = network.node()
        network.arc(knowledge_groups[point], knot, 1)
        for index, group in enumerate(groups):
            choices = []
            for item in items:
                if group_accepts(group, item):
                    rank = seed_value("weighted-assembly", seed, index, key, item["question_id"]) % 1024
                    major = assess_cost(weights, reasons[item["question_id"]])
                    choices.append((major * tie_multiplier + rank, item["question_id"], item))
            if choices:
                cost, _, selected = min(choices)
                edge = network.arc(knot, group_nodes[index], 1, cost)
                pending[index].append((cost, key, selected, edge))

    quantities = Counter(coverage.values())
    for point, node in knowledge_groups.items():
        repeat = 100 * weights["coverage"] * tie_multiplier
        if point:
            network.arc(source, node, 1)
        if quantities[point] > bool(point):
            network.arc(source, node, quantities[point] - bool(point), repeat)

    assigned = network.solve(source, sink, demand)
    result_groups = []
    for group, candidates in zip(groups, pending):
        selected = [item for _, _, item, arc in sorted(candidates) if arc[2] == 0]
        result_groups.append({**group, "available": len(candidates), "assigned": len(selected),
                              "shortage": group["count"] - len(selected), "items": selected})
    before = evaluate(baseline["sections"], reasons, coverage, weights)
    after = evaluate(result_groups, reasons, coverage, weights)
    why = {}
    known = set()
    for group in result_groups:
        for item in group["items"]:
            point = coverage[fingerprint(item)]
            why[item["question_id"]] = {**reasons[item["question_id"]],
                                       "coverage": "new" if point and point not in known else "repeated" if point else "ambiguous"}
            if point:
                known.add(point)

    candidate_stems = {key for candidates in pending for _, key, _, _ in candidates}
    return {"sections": result_groups, "ready": assigned == demand, "assigned": assigned,
            "optimization": {"algorithm": "min-cost-flow-v1", "weights": weights, "policy": strategy,
                             "baseline": before, "selected": after, "reasons": why,
                             "known_point_candidates": len({coverage[key] for key in candidate_stems if coverage[key]}),
                             "constraint_witnesses": shortages(result_groups,pending)}}
