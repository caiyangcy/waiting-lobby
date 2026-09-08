import math
import random
from collections import Counter
from itertools import combinations

import networkx as nx

import config

random.seed(42)


def non_neutral_topics(responses):
    return [t for t in config.TOPICS
            if responses.get(t) is not None and responses[t] != config.NEUTRAL_VALUE]


def qualifying_topics(a_resp, b_resp, min_diff=None):
    min_diff = config.MIN_DIFF if min_diff is None else min_diff

    out = []
    n = config.NEUTRAL_VALUE
    for topic in config.TOPICS:
        a, b = a_resp.get(topic), b_resp.get(topic)
        if a is None or b is None:
            continue
        if a == n or b == n:
            continue
        if (a > n and b > n) or (a < n and b < n):
            continue
        diff = abs(a - b)
        if diff < min_diff:
            continue
        out.append({"topic": topic, "diff": diff})
    return out


def build_candidates(pool):
    candidates = []
    for a, b in combinations(pool, 2):
        valid = qualifying_topics(a["responses"], b["responses"])
        if len(valid) < config.TOPICS_PER_PAIR:
            continue
        for combo in combinations(valid, config.TOPICS_PER_PAIR):
            candidates.append({
                "p1": a["id"],
                "p2": b["id"],
                "topics": [t["topic"] for t in combo],
                "topic_diffs": {t["topic"]: t["diff"] for t in combo},
                "total_diff": sum(t["diff"] for t in combo),
                "min_topic_diff": min(t["diff"] for t in combo),
                "p1_answers": {t["topic"]: a["responses"][t["topic"]] for t in combo},
                "p2_answers": {t["topic"]: b["responses"][t["topic"]] for t in combo},
            })
    return candidates


def match_pool(pool, topic_counts=None, waits=None):
    topic_counts = Counter(topic_counts or {})
    waits = waits or {}

    candidates = build_candidates(pool)
    if not candidates:
        return [], [p["id"] for p in pool]

    by_pair = {}
    for c in candidates:
        by_pair.setdefault(frozenset((c["p1"], c["p2"])), []).append(c)

    graph = nx.Graph()
    graph.add_nodes_from(p["id"] for p in pool)
    for pair in by_pair:
        p1, p2 = tuple(pair)
        graph.add_edge(p1, p2, weight=(waits.get(p1, 0) + waits.get(p2, 0)) / 60.0)

    matching = nx.max_weight_matching(graph, maxcardinality=True)

    n_pairs = max(len(pool) // 2, 1)
    target_per_topic = math.ceil((n_pairs * config.TOPICS_PER_PAIR) / len(config.TOPICS))

    def score(c):
        return (
            sum(topic_counts[t] < target_per_topic for t in c["topics"]),
            c["total_diff"],
            c["min_topic_diff"],
            -sum(topic_counts[t] for t in c["topics"]),
        )

    matches = []
    for pair in sorted(matching, key=lambda p: sorted(p)):
        cands = by_pair[frozenset(pair)]
        random.shuffle(cands)
        cands.sort(key=score, reverse=True)
        selected = cands[0]
        matches.append(selected)
        for topic in selected["topics"]:
            topic_counts[topic] += 1

    assigned = {p for pair in matching for p in pair}
    unmatched = [p["id"] for p in pool if p["id"] not in assigned]
    return matches, unmatched


def agent_topics(responses, topic_counts=None):
    topic_counts = Counter(topic_counts or {})
    usable = non_neutral_topics(responses)
    if len(usable) < config.TOPICS_PER_PAIR:
        # neutral on everything, so no side to put them on. Give them the
        # least-used topics instead and let the agent take a random stance.
        fewest = min(topic_counts[t] for t in config.TOPICS)
        spare = [t for t in config.TOPICS if topic_counts[t] == fewest]
        random.shuffle(spare)
        usable = usable + [t for t in spare if t not in usable]
    usable.sort(key=lambda t: (topic_counts[t], -abs(responses[t] - config.NEUTRAL_VALUE)))
    return usable[:config.TOPICS_PER_PAIR]
