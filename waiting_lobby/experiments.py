import itertools
import json
import os
import shutil
import subprocess

import config

CREATOR_SCRIPT = "lobby_api.py"

# Hand each experiment a different API key, so a burst of matches is spread over
# the whole key list instead of hammering one. next() on a count() is atomic.
_key_index = itertools.count()


def call_creator(request, timeout=120):
    script = os.path.join(config.CREATOR_DIR, CREATOR_SCRIPT)
    if not (os.path.exists(config.CREATOR_PYTHON) or shutil.which(config.CREATOR_PYTHON)):
        return {"ok": False, "error": f"creator python not found: {config.CREATOR_PYTHON}"}
    if not os.path.exists(script):
        return {"ok": False, "error": f"creator script not found: {script}"}

    proc = subprocess.run(
        [config.CREATOR_PYTHON, CREATOR_SCRIPT],
        cwd=config.CREATOR_DIR,
        env={**os.environ, "DL_KEY_INDEX": str(next(_key_index))},
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if not proc.stdout.strip():
        return {"ok": False, "error": f"creator produced no output: {proc.stderr.strip()[-500:]}"}

    return json.loads(proc.stdout)


def create_pair(p1, p2, p1_responses, p2_responses, topics):
    p1_answers = {topic: p1_responses[topic] for topic in topics}
    p2_answers = {topic: p2_responses[topic] for topic in topics}

    return call_creator({
        "kind": "pair",
        "p1": p1,
        "p2": p2,
        "topics": list(topics),
        "p1_answers": p1_answers,
        "p2_answers": p2_answers,
    })


def create_agent(pid, responses, topics):
    answers = {topic: responses[topic] for topic in topics}

    return call_creator({
        "kind": "agent",
        "pid": pid,
        "topics": list(topics),
        "answers": answers,
    })
