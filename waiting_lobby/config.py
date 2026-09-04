import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))



TOPICS = [
    "Unilateralism",
    "Veteran Services Funding",
    "Occupational Licensing Reciprocity",
    "Data Center Expansion",
]

STATEMENTS = {
    "Unilateralism": "I support the United States using a unilateralism approach to foreign issues - a foreign-policy approach where the United States acts independently rather than waiting for agreement from international partners.",
    "Veteran Services Funding": "I support increasing government funding for veteran services - public programs supporting military veterans, including healthcare, housing, mental-health care, job placement, and disability services.",
    "Occupational Licensing Reciprocity": "I support occupational licensing reciprocity for workers who are already licensed in one state, so they can work in another state without obtaining a new local license - a policy allowing workers licensed in one state to work in another state without completing a new licensing process.",
    "Data Center Expansion": "I support local governments approving the construction of new large-scale data centers - facilities that house large amounts of computing and data-storage infrastructure.",
}

SCALE_MIN, SCALE_MAX, NEUTRAL_VALUE = 1, 7, 4

TOPICS_PER_PAIR = 2
MIN_DIFF = 0


START_THRESHOLD = int(os.environ.get("LOBBY_THRESHOLD", 10))
MAX_WAIT_SECONDS = int(os.environ.get("LOBBY_MAX_WAIT", 600))
TICK_SECONDS = 3

CREATOR_DIR = os.environ.get(
    "LOBBY_CREATOR_DIR",
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prolific-competition")),
)
CREATOR_PYTHON = os.environ.get("LOBBY_CREATOR_PYTHON", "python3")


STATE_FILE = os.environ.get("LOBBY_STATE", "lobby_state.json")
