import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))



TOPICS = [
    "Synthetic Images of Real People",
    "One-Year Pause on AI Development",
    "No-Laptop Default in Classes",
    "AI-Written Prose from Student Outlines",
    "Data Center Construction Moratorium",
    "Paying Accounts for AI-Generated Content",
]

STATEMENTS = {
    "Synthetic Images of Real People": "I support making it illegal to create synthetic images of any real person.",
    "One-Year Pause on AI Development": "I support a one-year ban on AI companies developing more sophisticated models until we have better guardrails and cybersecurity defenses.",
    "No-Laptop Default in Classes": "I support the default policy across classes at Cornell being no-laptops.",
    "AI-Written Prose from Student Outlines": "I support allowing Cornell students to write an outline and have AI turn it into prose for class assignments.",
    "Data Center Construction Moratorium": "I support a one-year moratorium on data center construction in New York State.",
    "Paying Accounts for AI-Generated Content": "I support social media companies not paying accounts for AI-generated content.",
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
