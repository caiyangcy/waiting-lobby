import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))



TOPICS = [
    "Risk of AI Wiping Out Humanity",
    "Data Center Construction Moratorium",
    "Required Humanities Core",
    "No-Laptop Default in Classes",
    "Nuclear Power Expansion",
    "University Neutrality on Political Issues",
]

STATEMENTS = {
    "Risk of AI Wiping Out Humanity": "There is a meaningful risk of AI wiping out humanity in the near future.",
    "Data Center Construction Moratorium": "There should be a one-year moratorium on the construction of data centers in New York state.",
    "Required Humanities Core": "All Cornell students should be required to complete a substantial humanities core.",
    "No-Laptop Default in Classes": "Cornell should make no-laptops the default policy in classes.",
    "Nuclear Power Expansion": "Nuclear power should be greatly expanded to address climate change.",
    "University Neutrality on Political Issues": "Universities should not take official public positions on political issues, even ones they consider morally important.",
}

SCALE_MIN, SCALE_MAX, NEUTRAL_VALUE = 1, 7, 4

TOPICS_PER_PAIR = 1
MIN_DIFF = 0


START_THRESHOLD = int(os.environ.get("LOBBY_THRESHOLD", 10))
MAX_WAIT_SECONDS = int(os.environ.get("LOBBY_MAX_WAIT", 600))
TICK_SECONDS = 3

CREATOR_DIR = os.environ.get(
    "LOBBY_CREATOR_DIR",
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "creator")),
)
CREATOR_PYTHON = os.environ.get("LOBBY_CREATOR_PYTHON", "python3")


STATE_FILE = os.environ.get("LOBBY_STATE", "lobby_state.json")

ADMIN_PASSWORD = os.environ.get("LOBBY_ADMIN_PASSWORD", "")
