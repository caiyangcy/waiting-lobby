import os

import deliberate_lab as dl
import yaml

# --- Endpoints ---------------------------------------------------------------
BASE_URL = "https://us-central1-traust-491612.cloudfunctions.net/api/v1"
# BASE_URL = "http://127.0.0.1:5001/your-project-id/us-central1/api/v1"

FRONTEND_BASE = "https://convoarena.infosci.cornell.edu"
# FRONTEND_BASE = "https://localhost:4201"

API_KEY = os.environ["DL_API_KEY"]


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
DATA_FOLDER = "prolific_competition"


# Topics
TOPIC_FILES = [
    "9_synthetic_images",
    "10_ai_development_pause",
    "11_no_laptop_default",
    "12_ai_outline_to_prose",
    "13_data_center_moratorium",
    "14_ai_content_monetization",
]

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
