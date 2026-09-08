import os
import random
from collections import Counter

os.environ["LOBBY_STATE"] = "lobby_test.json"
os.environ["LOBBY_CREATOR_DIR"] = "/nonexistent"

import config
import matching
from lobby import Lobby

rng = random.Random(7)


def fresh_lobby():
    state = os.path.join(os.path.dirname(os.path.abspath(__file__)), config.STATE_FILE)
    if os.path.exists(state):
        os.remove(state)
    return Lobby()


def make_pool(n, neutral_free=False):
    choices = [1, 2, 3, 5, 6, 7] if neutral_free else [1, 2, 3, 4, 5, 6, 7]
    pool = []
    for i in range(n):
        answers = [rng.choice(choices) for _ in config.TOPICS]
        pool.append({"id": f"p{i:02d}", "responses": dict(zip(config.TOPICS, answers))})
    return pool


def check_pair(m, pool):
    by_id = {p["id"]: p for p in pool}
    a, b = by_id[m["p1"]]["responses"], by_id[m["p2"]]["responses"]
    n = config.NEUTRAL_VALUE
    for t in m["topics"]:
        assert not ((a[t] > n and b[t] > n) or (a[t] < n and b[t] < n)), f"same side on {t}"
        assert a[t] != n and b[t] != n, f"neutral leaked in on {t}"
        assert abs(a[t] - b[t]) >= config.MIN_DIFF


def main():
    pool = make_pool(20)
    matches, unmatched = matching.match_pool(pool, Counter(), {})
    for m in matches:
        check_pair(m, pool)
    seen = [p for m in matches for p in (m["p1"], m["p2"])]
    assert len(seen) == len(set(seen)), "someone was matched twice"
    print(f"pool=20  pairs={len(matches)}  unmatched={len(unmatched)}  topics={Counter(t for m in matches for t in m['topics'])}")

    got = Lobby.canonicalize([9, 8, 7, 6], order=[2, 0, 3, 1])
    assert got == {config.TOPICS[0]: 8, config.TOPICS[1]: 6, config.TOPICS[2]: 9, config.TOPICS[3]: 7}, got

    by_id = Lobby.canonicalize([5, 7, 6, 2], topic_ids=[4, 3, 1, 2])
    assert by_id == {config.TOPICS[3]: 5, config.TOPICS[2]: 7,
                     config.TOPICS[0]: 6, config.TOPICS[1]: 2}, by_id
    assert by_id == Lobby.canonicalize([5, 7, 6, 2], order=[4, 3, 1, 2]), "id and order paths disagree"
    print("canonicalize ok (both paths agree):", by_id)

    n = config.NEUTRAL_VALUE
    all_neutral = dict.fromkeys(config.TOPICS, n)
    assert matching.non_neutral_topics(all_neutral) == [], "all-neutral has no side on anything"
    picked_neutral = matching.agent_topics(all_neutral)
    assert len(picked_neutral) == config.TOPICS_PER_PAIR, picked_neutral
    assert picked_neutral[0] in config.TOPICS, "all-neutral should still get a topic for an agent"

    one_opinion = dict(all_neutral); one_opinion[config.TOPICS[0]] = 7
    assert len(matching.non_neutral_topics(one_opinion)) >= config.TOPICS_PER_PAIR, "one non-neutral topic is enough"
    assert matching.agent_topics(one_opinion) == [config.TOPICS[0]]

    strong = {t: 7 for t in config.TOPICS}; strong[config.TOPICS[1]] = n
    picked = matching.agent_topics(strong, Counter({config.TOPICS[0]: 5, config.TOPICS[2]: 5}))
    assert len(picked) == config.TOPICS_PER_PAIR, picked
    assert config.TOPICS[1] not in picked, "neutral topic picked for an agent session"
    assert config.TOPICS[0] not in picked and config.TOPICS[2] not in picked, "loaded topic picked over an unused one"
    print("neutral rules ok; agent topics under load:", picked)

    lob0 = fresh_lobby()
    rec = lob0.join("neutral_guy", [n] * len(config.TOPICS))
    assert rec["state"] == "waiting", rec["state"]
    lob0.tick()
    rec = lob0.participants["neutral_guy"]
    assert rec["state"] == "solo", rec["state"]
    assert len(rec["match"]["topics"]) == config.TOPICS_PER_PAIR, rec["match"]
    print("all-neutral arrival goes straight to an agent:", rec["match"]["topics"])

    lob = fresh_lobby()
    for i, p in enumerate(make_pool(config.START_THRESHOLD, neutral_free=True)):
        lob.join(p["id"], [p["responses"][t] for t in config.TOPICS])
        paired, _ = lob.tick()
        if i + 1 < config.START_THRESHOLD:
            assert not paired, "matched before threshold"
    matched = sum(1 for p in lob.participants.values() if p["state"] == "matched")
    print(f"staged arrivals: matched={matched} waiting={lob.n_waiting()}")


    state = os.path.join(os.path.dirname(os.path.abspath(__file__)), config.STATE_FILE)
    if os.path.exists(state):
        os.remove(state)
    print("ALL OK")


if __name__ == "__main__":
    main()
