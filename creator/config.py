import os
import random

import deliberate_lab as dl
import yaml
from dotenv import load_dotenv

# one .env at the repo root, so the creator works whether it is launched by the
# lobby or run on its own
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

# --- Condition ---------------------------------------------------------------
# "public":  the mediator posts in the shared chat, seen by both participants.
# "private": the same mediator prompt runs as a private assistant, one per
#            participant, seen only by that participant.
# The lobby runs lobby_api.py once per experiment, so each experiment gets its
# own draw; lobby_api.py returns it and the lobby saves it to lobby_state.json.
MODE = "public" #random.choice(["public", "private"])
ASSISTANT_ID = "assistant"

# --- Endpoints ---------------------------------------------------------------
BASE_URL = "https://us-central1-traust-491612.cloudfunctions.net/api/v1"
# BASE_URL = "http://127.0.0.1:5001/your-project-id/us-central1/api/v1"

FRONTEND_BASE = "https://convoarena.infosci.cornell.edu"
# FRONTEND_BASE = "https://localhost:4201"

# Rate limits are per key, so spread the load across every key we have rather
# than retrying on 429. The lobby runs one of these per experiment and passes a
# different DL_KEY_INDEX each time, so consecutive experiments use different
# keys. Same layout as TrAuSt-util/toolkit/config.py.
API_KEYS = list(dict.fromkeys(k for k in (
    os.environ.get("DL_API_KEY"),
    os.environ.get("DL_PRIMARY_KEY"),
    *(os.environ.get(f"DL_BACKUP_KEY_{i}") for i in range(1, 16)),
) if k))

if not API_KEYS:
    raise RuntimeError("no API key: set DL_API_KEY (and optionally DL_BACKUP_KEY_1..15)")

API_KEY = API_KEYS[int(os.environ.get("DL_KEY_INDEX", 0)) % len(API_KEYS)]


client = dl.Client(base_url=BASE_URL, api_key=API_KEY)


# --- Paths -------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


AGENT_TEMPLATE_FILE = os.path.join(SCRIPT_DIR, "default-yaml", "agent-1.yaml")
MEDIATOR_DEFAULT_FILE = os.path.join(SCRIPT_DIR, "default-yaml", "mediator_default.yaml")
MEDIATOR_POOL_DIR = os.path.join(SCRIPT_DIR, "mediator-yaml")
EXPERIMENT_YAML_DIR = os.path.join(SCRIPT_DIR, "experiment-yaml")

# --- Experiment constants ----------------------------------------------------
STAGE_CHAT = "chat"


COMPLETION_CODE = "C114KI20"
DATA_FOLDER = "fa2026"


# Topics — every yaml in the folder, ordered by its numeric prefix
def _topic_sort_key(name: str) -> tuple:
    head = name.split("_")[0]
    return (0, int(head)) if head.isdigit() else (1, 0), name


TOPIC_FILES = sorted(
    (f[:-5] for f in os.listdir(EXPERIMENT_YAML_DIR) if f.endswith(".yaml")),
    key=_topic_sort_key,
)

TOPICS = {}
for _i, _name in enumerate(TOPIC_FILES, start=1):
    _t = yaml.safe_load(open(os.path.join(EXPERIMENT_YAML_DIR, f"{_name}.yaml")))["topic"]
    TOPICS[_i] = {
        "id": _i,
        "topic": _t["name"],
        "decision_prompt": _t["statement"],
        "against_stmt": _t["scale_low"],
        "support_stmt": _t["scale_high"],
        "disagree_phrase": _t["favor_disagree"],
        "agree_phrase": _t["favor_agree"],
    }

# Lookup helper used to resolve pairing `topics` (by topic name).
TOPIC_BY_NAME = {t["topic"]: t for t in TOPICS.values()}
