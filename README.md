# waiting-lobby

Waiting lobby for the Prolific study, plus the experiment-creation code it calls.

Participants arrive from Qualtrics with their survey answers in the URL. The lobby
holds them until it can pair two people with opposing views on a topic, then creates
a Deliberate Lab experiment and hands each of them a link. Anyone who waits past
`LOBBY_MAX_WAIT` gets a solo session with an agent partner instead.

One discussion per experiment, on one topic, with one mediator. Stages: profile,
pre-survey, chat, post-survey, debriefing. The debriefing carries the completion
code. The post-experiment survey is disabled — `_post_experiment_survey_stage` and
`_post_experiment_survey_prompt` are still defined, just not wired in.

Each experiment is randomly public or private (`MODE` in `creator/config.py`,
drawn once per experiment). Public puts the mediator in the shared chat. Private
runs the same mediator prompt as a private assistant: each participant gets their
own assistant panel that the other never sees, and an agent partner consults the
same assistant. The post-survey says "mediator" or "assistant" to match. The draw
is saved as `mode` on each participant's match in `lobby_state.json`.

In private mode the assistant gets no initialization summary (TrAuSt builds it
only for mediators and agents), and both mediator yamls give it only the current
chat, so it never sees the pre-survey answers.

## Layout

    waiting_lobby/    the server
    creator/          experiment creation, called as a subprocess

`waiting_lobby/experiments.py` runs `creator/lobby_api.py` as a separate
process with `cwd` set to that folder, because its modules import each other flatly.
Keep the two folders as siblings and `LOBBY_CREATOR_DIR` resolves on its own.

## Setup

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    cp .env.example .env

Set `LOBBY_CREATOR_PYTHON` in `.env` to the absolute path of `.venv/bin/python`.
One `.env` at the repo root serves both folders.
Python 3.12 or newer is required.

`deliberate-lab` installs from CornellNLP/TrAuSt, which is private, so the install
needs git credentials for it. On a host without them, use a token:

    pip install "deliberate-lab @ git+https://<token>@github.com/CornellNLP/TrAuSt.git@4174524d#subdirectory=scripts"

The commit is pinned in `requirements.txt`. Bump it deliberately, not mid-study.

API keys go in the same `.env`. Rate limits are per key, so list every key you
have and each experiment will use a different one:

    DL_API_KEY=dlb_live_...
    DL_BACKUP_KEY_1=dlb_live_...
    DL_BACKUP_KEY_2=dlb_live_...

Only `DL_API_KEY` is required. `.env` is gitignored, so it does not travel with
the repo — copy it to the server by hand.

## Run

    cd waiting_lobby
    ../.venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000

One worker only. State lives in the process and is snapshotted to
`lobby_state.json`; a second worker would double-match people.

Participants join at `/?PROLIFIC_PID=...&a1=..&t1=..&a2=..&t2=..`, where `aN` is the
rating for the topic whose id is `tN`. Six topics, so `a1..a6` and `t1..t6`.

Deleting `lobby_state.json` resets the lobby.

## Dashboard

`/admin` shows who is waiting, every experiment with its mode, topic, mediator and
status, and how many matches each topic has had. It refreshes on its own. Log in
with any username and `LOBBY_ADMIN_PASSWORD`; while that is unset, `/admin` stays
locked. Its links open each experiment's experimenter view, never a participant
link, so opening one takes no one's seat.

## Settings

`waiting_lobby/config.py`, overridable in the root `.env`:

    LOBBY_THRESHOLD    participants to wait for before matching (10)
    LOBBY_MAX_WAIT     seconds before falling back to an agent (600)
    LOBBY_CREATOR_DIR  where lobby_api.py lives
    LOBBY_CREATOR_PYTHON  interpreter that runs it
    LOBBY_STATE        snapshot filename
    LOBBY_ADMIN_PASSWORD  password for /admin

Shell and systemd variables win over `.env`.

## Tests

    cd waiting_lobby && ../.venv/bin/python test_matching.py

Matching only; it points the creator at a nonexistent path so nothing is created.

## Topics and mediators

Every yaml in `creator/experiment-yaml/` is a topic, ordered by its numeric prefix;
topic ids are that position. They came from
`mediator-toolkit/public/templates/topics-fa2026` (9-14). One is sampled per
experiment. `waiting_lobby/config.py` repeats the names and statements for the lobby
page, so add or remove topics in both places and keep the order.

Every yaml in `creator/mediator-yaml/` is a mediator, and one is sampled per
experiment. Drop a file in to add one.

## Origin

Started as `scripts/waiting_lobby` plus the part of `scripts/prolific-competition`
that `lobby_api.py` imports; `delete_experiments.py` and the two unused mediator
yamls were left out. It has since diverged: one discussion instead of two, one
mediator instead of two, the fa2026 topics, and the API key read from the
environment rather than hardcoded.
