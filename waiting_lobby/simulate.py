import argparse
import json
import random
import time
import urllib.request

import config


def post(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between arrivals")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    for i in range(args.n):
        pid = f"sim_{args.seed}_{i:03d}"
        answers = [rng.choice([1, 2, 3, 5, 6, 7]) for _ in config.TOPICS]
        order = list(range(len(config.TOPICS))); rng.shuffle(order)
        st = post(f"{args.url}/api/join", {"pid": pid, "answers": answers, "order": order})
        print(f"{pid}  answers={answers}  -> {st['state']} (pool {st['pool']})")
        time.sleep(args.delay)


if __name__ == "__main__":
    main()
