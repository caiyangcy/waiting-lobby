# waiting-lobby

Waiting lobby for the Prolific study, plus the experiment-creation code it calls.

Participants arrive from Qualtrics with their survey answers in the URL. The lobby
holds them until it can pair two people with opposing views on a topic, then creates
a Deliberate Lab experiment and hands each of them a link. Anyone who waits past
`LOBBY_MAX_WAIT` gets a solo session with an agent partner instead.

One discussion per experiment, on one topic, with one mediator drawn from the pool.
Stages: profile, pre-survey, chat, post-survey, post-experiment survey, debriefing,
completion page.

## Layout

    waiting_lobby/    the server
    creator/          experiment creation, called as a subprocess

`waiting_lobby/experiments.py` runs `creator/lobby_api.py` as a separate
process with `cwd` set to that folder, because its modules import each other flatly.
Keep the two folders as siblings and `LOBBY_CREATOR_DIR` resolves on its own.

## Setup

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    cp waiting_lobby/.env.example waiting_lobby/.env

Set `LOBBY_CREATOR_PYTHON` in `.env` to the absolute path of `.venv/bin/python`.
Python 3.12 or newer is required.

`deliberate-lab` installs from CornellNLP/TrAuSt, which is private, so the install
needs git credentials for it. On a host without them, use a token:

    pip install "deliberate-lab @ git+https://<token>@github.com/CornellNLP/TrAuSt.git@4498df8e#subdirectory=scripts"

The commit is pinned in `requirements.txt`. Bump it deliberately, not mid-study.

The API key is read from the environment:

    export DL_API_KEY=dlb_live_...

## Run

    cd waiting_lobby
    ../.venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000

One worker only. State lives in the process and is snapshotted to
`lobby_state.json`; a second worker would double-match people.

Participants join at `/?PROLIFIC_PID=...&a1=..&t1=..&a2=..&t2=..`, where `aN` is the
rating for the topic whose id is `tN`. Six topics, so `a1..a6` and `t1..t6`.

Deleting `lobby_state.json` resets the lobby.

## Settings

`waiting_lobby/config.py`, overridable in `.env`:

    LOBBY_THRESHOLD    participants to wait for before matching (10)
    LOBBY_MAX_WAIT     seconds before falling back to an agent (600)
    LOBBY_CREATOR_DIR  where lobby_api.py lives
    LOBBY_CREATOR_PYTHON  interpreter that runs it
    LOBBY_STATE        snapshot filename

Shell and systemd variables win over `.env`.

## Tests

    cd waiting_lobby && ../.venv/bin/python test_matching.py

Matching only; it points the creator at a nonexistent path so nothing is created.

## Topics

`creator/experiment-yaml/` holds topics 9-14 from
`mediator-toolkit/public/templates/topics-fa2026`. Topic ids are their position in
`creator/config.py:TOPIC_FILES`, and `waiting_lobby/config.py` repeats the names and
statements for the lobby page. Change topics in both places, keeping the same order.

## Origin

Started as `scripts/waiting_lobby` plus the part of `scripts/prolific-competition`
that `lobby_api.py` imports; `delete_experiments.py` and the two unused mediator
yamls were left out. It has since diverged: one discussion instead of two, one
mediator instead of two, the fa2026 topics, and the API key read from the
environment rather than hardcoded.
