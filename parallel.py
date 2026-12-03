"""Joint allocation for two fixed forms and reproducible orientation balancing."""
from collections import Counter, defaultdict

from engine import seed_value
from optimizer import Flow, PRESETS, assess_cost, evidence_features, fingerprint, group_accepts

ALGORITHM = "parallel-flow-orientation-v1"


def groups_for(blueprint, eligible, assignments):
    return [{**group, "available": len(keys), "assigned": len(items),
             "shortage": group["count"] - len(items), "items": items}
            for group, keys, items in zip(blueprint["sections"], eligible, assignments)]


def sequential_fill(blueprint, variants, eligible, first, budget):
    """Exact maximum second form after the existing one-form baseline is fixed."""
    network = Flow()
    source, sink, extension = network.node(), network.node(), network.node()
    group_nodes = [network.node() for _ in blueprint["sections"]]
    previous = {fingerprint(item) for group in first["sections"] for item in group["items"]}
    if budget:
        network.arc(source, extension, budget)
    for node, group in zip(group_nodes, blueprint["sections"]):
        network.arc(node, sink, group["count"])
    for key in variants:
        if not budget and key in previous:
            continue
        stem = network.node()
        network.arc(extension if key in previous else source, stem, 1)
        for keys, node in zip(eligible, group_nodes):
            if key in keys:
                network.arc(stem, node, 1)
    return {"first": first["assigned"], "second": network.solve(source, sink, blueprint["question_count"])}


def form_report(groups, features):
    selected = [(question, group["points"]) for group in groups for question in group["items"]]
    count = len(selected)
    points = sum(points for _, points in selected)
    ease = sum(round(features[q["question_id"]]["expected_ease_pct"] * 10) * marks for q, marks in selected)
    return {
        "items": count, "points": points, "coverage": len({question["point_id"] for question, _ in selected}),
        "mean_ease": round(ease / (10 * points), 2) if points else None,
        "mean_exposure": round(sum(features[q["question_id"]]["exposure"] for q,_ in selected) / count, 2) if count else None,
        "observed_items": sum(features[q["question_id"]]["basis"] == "smoothed" for q,_ in selected),
    }


def balance(blueprint, assigned, features):
    """Optimize point-weighted ease exactly over the exchange components we can flip."""
    graph, locations, reuse = defaultdict(list), {}, {}
    weights = {}
    order = lambda q: (features[q["question_id"]]["expected_ease_pct"],
                       features[q["question_id"]]["exposure"], fingerprint(q), q["question_id"])

    def connect(a, b):
        graph[a].append(b)
        graph[b].append(a)

    for index, group in enumerate(blueprint["sections"]):
        for position, items in enumerate(zip(*(sorted(form[index], key=order) for form in assigned))):
            pair = [(form, index, position) for form in range(2)]
            connect(*pair)
            for node, question in zip(pair, items):
                locations[node] = question
                mark = round(features[question["question_id"]]["expected_ease_pct"] * 10) * group["points"]
                weights[node] = mark if node[0] == 0 else -mark
                key = fingerprint(question)
                if key in reuse:
                    connect(reuse[key], node)
                else:
                    reuse[key] = node
    unvisited = set(locations)
    components = []
    for start in sorted(unvisited):
        if start not in unvisited:
            continue
        queue = [start]
        unvisited.remove(start)
        for node in queue:
            for other in graph[node]:
                if other in unvisited:
                    unvisited.remove(other)
                    queue.append(other)
        components.append((queue, sum(weights[node] for node in queue)))

    layers = [1]
    for _, value in components:
        layers.append(layers[-1] | (layers[-1] << abs(value)))
    total = sum(abs(value) for _, value in components)
    possible = layers[-1] & ((1 << (total // 2 + 1)) - 1)
    target = possible.bit_length() - 1
    best = total - 2 * target
    result = [[[] for _ in form] for form in assigned]
    flips = 0
    for index in reversed(range(len(components))):
        nodes, value = components[index]
        size = abs(value)
        positive = ((layers[index] >> target) & 1) == 0
        if positive:
            target -= size
        swap = bool(size) and positive != (value > 0)
        flips += swap
        for node in sorted(nodes):
            result[node[0] ^ swap][node[1]].append(locations[node])
    points = blueprint["total_points"]
    return result, {"components": len(components), "flipped": flips,
                    "before_gap": round(abs(sum(weights.values())) / (10 * points), 2),
                    "after_gap": round(best / (10 * points), 2)}


def solve_pair(blueprint, pool, seed, max_overlap, strategy, history, first):
    variants = {}
    exposures, observations = history
    weights = PRESETS[strategy["preset"]]
    features = {}
    target = strategy["target_ease"] * 10
    for question in pool:
        key = fingerprint(question)
        if key:
            variants.setdefault(key, []).append(question)
            features[question["question_id"]] = evidence_features(question, exposures.get(key, 0), observations, target)
    groups = blueprint["sections"]
    eligible = [set() for _ in groups]
    capacity = 2 * blueprint["question_count"]
    tiebreak = 1023 * capacity + 1
    coverage_cost = 100 * weights["coverage"]
    overlap_priority = capacity * 100 * sum(weights.values()) + 1
    net = Flow()
    source, sink, extra = (net.node() for _ in range(3))
    if max_overlap:
        net.arc(source, extra, max_overlap)
    nodes = [[net.node() for _ in groups] for _ in range(2)]
    entries = [[[] for _ in groups] for _ in range(2)]
    canonical_point = {}
    geography = {}
    for key, items in sorted(variants.items()):
        eligible_variants = [[question for question in items if group_accepts(group, question)] for group in groups]
        if not any(eligible_variants):
            continue
        points = {question["point_id"] for question in items}
        point = next(iter(points)) if len(points) == 1 else ""
        canonical_point[key] = point
        if point not in geography:
            geography[point] = net.node()
        stem = net.node()
        net.arc(geography[point], stem, 1)
        if max_overlap:
            net.arc(extra, stem, 1, (overlap_priority + coverage_cost) * tiebreak)
        for form in range(2):
            form_stem = net.node()
            net.arc(stem, form_stem, 1)
            for index, options in enumerate(eligible_variants):
                if not options:
                    continue
                eligible[index].add(key)

                def pick(question):
                    cost = assess_cost(weights, features[question["question_id"]])
                    tie = seed_value("parallel", seed, form, index, key, question["question_id"]) % 1024
                    return cost * tiebreak + tie, question["question_id"]

                chosen = min(options, key=pick)
                cost, _ = pick(chosen)
                arc = net.arc(form_stem, nodes[form][index], 1, cost)
                entries[form][index].append((cost, key, chosen, arc))

    quantity = Counter(canonical_point.values())
    for point, node in geography.items():
        if point:
            net.arc(source, node, 1)
        if quantity[point] > bool(point):
            net.arc(source, node, quantity[point] - int(bool(point)), coverage_cost * tiebreak)
    for form in nodes:
        for group, node in zip(groups, form):
            net.arc(node, sink, group["count"])
    filled = net.solve(source, sink, capacity)
    assigned = [[[q for _, _, q, arc in sorted(row) if arc[2] == 0] for row in form] for form in entries]
    ready = filled == capacity
    diagnostics = None
    if ready:
        assigned, diagnostics = balance(blueprint, assigned, features)
    forms = [groups_for(blueprint, eligible, form) for form in assigned]
    stats = [form_report(form, features) for form in forms]
    unique_stems = [{fingerprint(question) for group in form for question in group["items"]} for form in forms]
    covered = {canonical_point[key] for key in (unique_stems[0] | unique_stems[1]) if canonical_point[key]}
    combined = ((filled - len(covered)) * coverage_cost + sum(
        assess_cost(weights,features[question["question_id"]])
        for form in forms for group in form for question in group["items"]))
    return {"algorithm":ALGORITHM,"forms":forms,"ready":ready,"filled":filled,"requested":capacity,
            "overlap":len(unique_stems[0] & unique_stems[1]),"max_overlap":max_overlap,
            "combined_cost":combined,"unique_coverage":len(covered),"balance":diagnostics,"stats":stats,
            "baseline":sequential_fill(blueprint,variants,eligible,first,max_overlap),
            "weights":weights,"features":{q["question_id"]:features[q["question_id"]]
                for form in forms for group in form for q in group["items"]}}
