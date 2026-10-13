import json
import os
import secrets
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import config
import experiments
import matching

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), config.STATE_FILE)
LOBBY_TOPICS = {t.lower(): t for t in config.TOPICS}


class Lobby:
    def __init__(self):
        self.lock = threading.RLock()
        self.participants = {}
        self.topic_counts = Counter()
        self.has_started = False
        self.workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="provision")
        self.load()

    def load(self):
        if not os.path.exists(STATE_PATH):
            return

        with open(STATE_PATH) as f:
            blob = json.load(f)
        self.participants = blob.get("participants", {})
        self.topic_counts = Counter(blob.get("topic_counts", {}))
        self.has_started = blob.get("has_started", False)

    def save(self):
        tmp = f"{STATE_PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w") as f:
            json.dump({
                "has_started": self.has_started,
                "topic_counts": dict(self.topic_counts),
                "participants": self.participants,
            }, f, indent=2)
        os.replace(tmp, STATE_PATH)

    def reset_if_file_gone(self):
        if os.path.exists(STATE_PATH):
            return False

        self.participants = {}
        self.topic_counts = Counter()
        self.has_started = False
        print("[lobby] state file removed, lobby reset")
        self.save()
        return True


    def new_id(self):
        # random rather than sequential: deleting the state file restarts the
        # lobby, and a fresh id must never collide with one a browser is still
        # holding from before. Called under the lock, so the check is safe.
        while True:
            pid = secrets.token_hex(4)
            if pid not in self.participants:
                return pid

    def join(self, pid, answers, order=None, reasons=None, meta=None, topic_ids=None):
        responses = self.canonicalize(answers, order, topic_ids)
        with self.lock:
            self.reset_if_file_gone()
            if not pid:
                pid = self.new_id()
            existing = self.participants.get(pid)
            if existing:
                existing["responses"] = responses or existing["responses"]
                self.save()
                return existing
            # Neutral on everything means no human can be an opposing partner,
            # but an agent still can, so they join like anyone else.
            usable = matching.non_neutral_topics(responses)
            rec = {
                "id": pid,
                "responses": responses,
                "reasons": reasons or {},
                "meta": meta or {},
                "state": "waiting",
                "reason": None,
                "joined_at": time.time(),
                "match": None,
            }
            self.participants[pid] = rec
            note = "" if usable else " (neutral on every topic, agent only)"
            print(f"[lobby] {pid} joined ({self.n_waiting()} waiting){note}")
            self.save()
            return rec

    @staticmethod
    def canonicalize(answers, order=None, topic_ids=None):
        answers = [int(a) for a in answers]

        if topic_ids and len(topic_ids) == len(answers):
            return {config.TOPICS[int(tid) - 1]: answers[i]
                    for i, tid in enumerate(topic_ids)}

        if order and len(order) == len(answers):
            idx = sorted(range(len(order)), key=lambda i: order[i])
            answers = [answers[i] for i in idx]

        return dict(zip(config.TOPICS, answers))

    def waiting_pool(self):
        return [p for p in self.participants.values() if p["state"] == "waiting"]

    def n_waiting(self):
        return len(self.waiting_pool())

    def status(self, pid):
        with self.lock:
            p = self.participants.get(pid)
            if not p:
                return None
            waited = int(time.time() - p["joined_at"])
            out = {
                "pid": pid,
                "state": p["state"],
                "waited": waited,
                "pool": self.n_waiting(),
                "threshold": config.START_THRESHOLD,
                "started": self.started(),
                "max_wait": config.MAX_WAIT_SECONDS,
                "reason": p.get("reason"),
                "responses": p["responses"],
            }
            if p["match"]:
                m = dict(p["match"])
                m.pop("partner", None)
                m.setdefault("status", "ready")
                m["statements"] = {t: config.STATEMENTS.get(t, "") for t in m["topics"]}
                out["match"] = m
            return out

    def overview(self):
        # what /admin shows: one entry per experiment rather than per participant
        with self.lock:
            now = time.time()
            waiting, unmatchable, experiments = [], [], {}
            for p in self.participants.values():
                m = p["match"]
                if p["state"] == "waiting":
                    waiting.append({"id": p["id"], "waited": int(now - p["joined_at"])})
                elif p["state"] == "unmatchable":
                    unmatchable.append({"id": p["id"], "reason": p.get("reason")})
                elif m:
                    # both people in a pair hold the same match, so key it by both ids
                    ids = sorted({p["id"], m.get("partner", p["id"])})
                    experiments[tuple(ids)] = {
                        "ids": ids,
                        "kind": m["kind"],
                        "at": m["at"],
                        "status": m.get("status", "ready"),
                        "error": m.get("error"),
                        "topics": m["topics"],
                        "mediators": m.get("mediators", []),
                        "mode": m.get("mode"),
                        # the experimenter view, not a participant link, so opening it takes no one's seat
                        "dashboard": m["link"].split("#")[0] + "#/e/" + m["experiment_id"] if m.get("link") else None,
                    }
            return {
                "started": self.has_started,
                "waiting": sorted(waiting, key=lambda w: -w["waited"]),
                "unmatchable": unmatchable,
                "experiments": sorted(experiments.values(), key=lambda e: -e["at"]),
                "topic_counts": dict(self.topic_counts),
            }

    def started(self):
        # a starting gun, not a running condition: once the lobby has filled up
        # once, keep matching whoever is waiting, down to the last pair
        return self.has_started

    def tick(self):
        with self.lock:
            self.reset_if_file_gone()
            now = time.time()
            paired, timed_out = [], []

            if not self.has_started and self.n_waiting() >= config.START_THRESHOLD:
                self.has_started = True
                print(f"[lobby] {config.START_THRESHOLD} waiting, matching from now on")

            if self.has_started:
                pool = self.waiting_pool()
                waits = {p["id"]: now - p["joined_at"] for p in pool}
                matches, _ = matching.match_pool(pool, self.topic_counts, waits)
                for m in matches:
                    topics = m["topics"]
                    for me, other in ((m["p1"], m["p2"]), (m["p2"], m["p1"])):
                        rec = self.participants[me]
                        rec["state"] = "matched"
                        rec["match"] = {
                            "kind": "pair",
                            "partner": other,
                            "topics": topics,
                            "diffs": m["topic_diffs"],
                            "status": "creating",
                            "at": now,
                        }
                    for t in topics:
                        self.topic_counts[t] += 1
                    paired.append((m["p1"], m["p2"], topics))
                    print(f"[lobby] matched {m['p1']} + {m['p2']} on {topics}")
                    self.workers.submit(self.provision_pair, m["p1"], m["p2"], topics)

            for p in self.waiting_pool():
                # No non-neutral topic means no human partner is ever possible,
                # so there is nothing to gain by making them wait it out.
                never_pairable = not matching.non_neutral_topics(p["responses"])
                if not never_pairable and now - p["joined_at"] < config.MAX_WAIT_SECONDS:
                    continue
                topics = matching.agent_topics(p["responses"], self.topic_counts)
                if not topics:
                    p["state"] = "unmatchable"
                    p["reason"] = "timed out, then too few non-neutral topics for an agent"
                    print(f"[lobby] {p['id']} unplaceable: {p['reason']}")
                    timed_out.append(p["id"])
                    continue
                p["state"] = "solo"
                p["match"] = {
                    "kind": "solo",
                    "topics": topics,
                    "status": "creating",
                    "at": now,
                }
                for t in topics:
                    self.topic_counts[t] += 1
                timed_out.append(p["id"])
                why = "neutral on every topic" if never_pairable else f"waited {config.MAX_WAIT_SECONDS}s"
                print(f"[lobby] {p['id']} {why} -> agent on {topics}")
                self.workers.submit(self.provision_agent, p["id"], topics)

            if paired or timed_out:
                self.save()
            return paired, timed_out

    def finish(self, pids, result=None, error=None):
        with self.lock:
            for pid in pids:
                match = (self.participants.get(pid) or {}).get("match")
                if not match:
                    continue
                if error:
                    match["status"], match["error"] = "failed", error
                else:
                    match.update({
                        "status": "ready",
                        "link": result["urls"][pid],
                        "experiment_id": result["experiment_id"],
                        "cohort_id": result["cohort_id"],
                        "topics": [LOBBY_TOPICS.get(t.lower(), t) for t in result["topics"]],
                        "mediators": result["mediators"],
                        "mode": result["mode"],
                    })
            self.save()

    def provision_pair(self, p1, p2, topics):
        with self.lock:
            r1 = self.participants[p1]["responses"]
            r2 = self.participants[p2]["responses"]

        result = experiments.create_pair(p1, p2, r1, r2, topics)
        if not result["ok"]:
            self.finish([p1, p2], error=result["error"])
            print(f"[lobby] experiment creation FAILED for {p1} + {p2}: {result['error']}")
            return

        self.finish([p1, p2], result=result)
        print(f"[lobby] experiment {result['experiment_id']} for {p1} + {p2}")

    def provision_agent(self, pid, topics):
        with self.lock:
            responses = self.participants[pid]["responses"]

        result = experiments.create_agent(pid, responses, topics)
        if not result["ok"]:
            self.finish([pid], error=result["error"])
            print(f"[lobby] agent experiment FAILED for {pid}: {result['error']}")
            return

        self.finish([pid], result=result)
        print(f"[lobby] agent experiment {result['experiment_id']} for {pid}")
