import datetime
import hashlib
import json
import random
import sys
import time

import deliberate_lab as dl
import requests

from config import (
    client, FRONTEND_BASE, COMPLETION_CODE, DATA_FOLDER,
    STAGE_R1, STAGE_R2, ROUND_1_STAGE_IDS,
)
from agents import build_agent_participant
from mediators import pick_mediator_pairs, build_mediator, person_of, nickname_of
import create_experiments as ce

random.seed()

MEDIATOR_POOL, MEDIATOR_PAIRS = pick_mediator_pairs()

UNLOCK_DELAY_MINUTES = 0
UNLOCK_WINDOW_MINUTES = 10

AGENT_JOIN_IMMEDIATE_MS = 3 * 1000

NEUTRAL = 4
AGENT_ID = "partner-agent-A"
CREATE_PARTICIPANT_URL = "https://us-central1-traust-491612.cloudfunctions.net/createParticipant"


def agent_config(template) -> dict:
    model = template.persona.defaultModelSettings
    return {
        "agentId": template.persona.id,
        "promptContext": "",
        "modelSettings": {"apiType": model.apiType, "modelName": model.modelName},
    }


def create_participant(experiment_id: str, cohort_id: str, config: dict) -> dict:
    payload = {
        "experimentId": experiment_id,
        "cohortId": cohort_id,
        "isAnonymous": True,
        "agentConfig": config,
    }
    resp = requests.post(CREATE_PARTICIPANT_URL, json={"data": payload}, timeout=60)
    if not resp.ok:
        raise RuntimeError(f"createParticipant failed: {resp.status_code} {resp.text}")

    body = resp.json()
    if "error" in body:
        raise RuntimeError(f"createParticipant error: {body['error']}")

    return body.get("result", body)


def sample_opposite_rating(human_rating: int) -> int:
    if human_rating > NEUTRAL:
        return random.randint(1, NEUTRAL - 1)
    if human_rating < NEUTRAL:
        return random.randint(NEUTRAL + 1, 7)
    raise ValueError(f"neutral rating {human_rating} has no opposite side")


def _shuffled_topics(names: list) -> tuple:
    names = list(names)
    random.shuffle(names)
    return ce._resolve_topic(names[0]), ce._resolve_topic(names[1])


def _shuffled_mediators() -> tuple:
    mediators = list(random.choice(MEDIATOR_PAIRS))
    random.shuffle(mediators)
    return mediators[0], mediators[1]


def _unlock_window() -> tuple:
    start = datetime.datetime.now() + datetime.timedelta(minutes=UNLOCK_DELAY_MINUTES)
    return start, int(start.timestamp() * 1000), int(UNLOCK_WINDOW_MINUTES * 60 * 1000)


def build_agent_template(pid: str, answers: dict, topic_r1: dict, topic_r2: dict,
                         mediator_yaml_r1, mediator_yaml_r2):
    agent_answers = {
        topic_r1["topic"]: sample_opposite_rating(answers[topic_r1["topic"]]),
        topic_r2["topic"]: sample_opposite_rating(answers[topic_r2["topic"]]),
    }

    stages = ce.build_stages(topic_r1, topic_r2, pid, AGENT_ID,
                             agent_join_ms=AGENT_JOIN_IMMEDIATE_MS)
    for stage in stages:
        progress = getattr(stage, "progress", None)
        if progress is None:
            continue
        progress.pIdToAgentId = {pid: AGENT_ID}
        if stage.id.startswith("chat"):
            progress.minParticipants = 1
            progress.waitStageHasTimer = False
            progress.maxWaitTimeMs = 0
    stage_ids_in_order = [s.id for s in stages]
    stage_ids_round_2 = [sid for sid in stage_ids_in_order if sid not in ROUND_1_STAGE_IDS]

    mediator_r1 = build_mediator(STAGE_R1, mediator_yaml_r1, topic_r1, stage_ids_in_order)
    mediator_r2 = build_mediator(STAGE_R2, mediator_yaml_r2, topic_r2, stage_ids_round_2)

    agent, stances = build_agent_participant(
        AGENT_ID, agent_answers, topic_r1, topic_r2, stage_ids_in_order,
    )

    nick_r1, nick_r2 = nickname_of(mediator_yaml_r1), nickname_of(mediator_yaml_r2)
    eid = f"lobby-agent-t{topic_r1['id']}_{topic_r2['id']}-" \
          f"{hashlib.sha256(pid.encode()).hexdigest()[:5]}"
    public_eid = "exp-" + hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:16]
    cohort_alias = f"cohort-{eid}"
    admin_name = f"[lobby-agent] T{topic_r1['id']}>{topic_r2['id']} {nick_r1}>{nick_r2}"

    template = dl.ExperimentTemplate(
        id=f"template-{eid}",
        experiment=dl.Experiment(
            id=public_eid,
            versionId=0,
            metadata=dl.Metadata(
                name=admin_name,
                publicName="Online Discussion Study",
                description=(
                    f"Human-agent debate. "
                    f"R1 topic=\"{topic_r1['decision_prompt']}\" (mediator={nick_r1}); "
                    f"R2 topic=\"{topic_r2['decision_prompt']}\" (mediator={nick_r2})."
                ),
                tags=["human-agent", DATA_FOLDER],
            ),
            permissions=dl.Permissions(visibility=dl.Visibility.public, readers=[]),
            defaultCohortConfig=dl.CohortParticipantConfig(
                minParticipantsPerCohort=2,
                maxParticipantsPerCohort=2,
                includeAllParticipantsInCohortCount=True,
                botProtection=True,
            ),
            prolificConfig=dl.ProlificConfig(
                enableProlificIntegration=True,
                defaultRedirectCode=f"{COMPLETION_CODE}",
                attentionFailRedirectCode="",
                bootedRedirectCode="",
            ),
            stageIds=stage_ids_in_order,
            cohortLockMap={cohort_alias: False},
            cohortDefinitions=[
                dl.CohortDefinition(
                    id=cohort_alias, alias=cohort_alias, name=admin_name,
                    description="waiting lobby, human-agent fallback.",
                    maxParticipantsPerCohort=2,
                )
            ],
        ),
        stageConfigs=stages,
        agentMediators=[mediator_r1, mediator_r2],
        agentParticipants=[agent],
        agentAssistants=[],
    )
    return template, cohort_alias, agent_answers, stances


def _publish(template, cohort_alias: str, pids: list) -> dict:
    start, unlock_ms, window_ms = _unlock_window()
    template.experiment.unlockTimeMs = unlock_ms
    template.experiment.unlockDurationMs = window_ms

    result = client.create_experiment(template=template)
    exp_id = result["experiment"]["id"]
    exp_data = client.export_experiment(experiment_id=exp_id)
    generated = {c["alias"]: c["generatedCohortId"]
                 for c in exp_data["experiment"]["cohortDefinitions"]}
    cohort_id = generated[cohort_alias]

    base_url = f"{FRONTEND_BASE}/#/e/{exp_id}/c/{cohort_id}"
    return {
        "experiment_id": exp_id,
        "cohort_id": cohort_id,
        "url": base_url,
        "urls": {pid: f"{base_url}?PROLIFIC_PID={pid}" for pid in pids},
        "unlock_time": start.isoformat(),
        "unlock_window_minutes": UNLOCK_WINDOW_MINUTES,
    }


def create_pair(req: dict) -> dict:
    p1, p2 = req["p1"], req["p2"]
    topic_r1, topic_r2 = _shuffled_topics(req["topics"])
    mediator_yaml_r1, mediator_yaml_r2 = _shuffled_mediators()
    p1_answers = ce._resolve_answers(req["p1_answers"])
    p2_answers = ce._resolve_answers(req["p2_answers"])

    template, cohort_alias, agent_stances = ce.build_experiment_template(
        topic_r1, topic_r2, mediator_yaml_r1, mediator_yaml_r2,
        p1, p2, p1_answers, p2_answers,
    )
    out = _publish(template, cohort_alias, [p1, p2])
    out.update({
        "kind": "pair",
        "topics": [topic_r1["topic"], topic_r2["topic"]],
        "mediators": [person_of(mediator_yaml_r1), person_of(mediator_yaml_r2)],
        "backup_agent_stances": {
            name: {r: st[r]["rating"] for r in ("r1", "r2")}
            for name, st in agent_stances.items()
        },
    })
    return out


def create_agent(req: dict) -> dict:
    pid = req["pid"]
    topic_r1, topic_r2 = _shuffled_topics(req["topics"])
    mediator_yaml_r1, mediator_yaml_r2 = _shuffled_mediators()
    answers = ce._resolve_answers(req["answers"])

    template, cohort_alias, agent_answers, stances = build_agent_template(
        pid, answers, topic_r1, topic_r2, mediator_yaml_r1, mediator_yaml_r2,
    )
    out = _publish(template, cohort_alias, [pid])
    create_participant(out["experiment_id"], out["cohort_id"],
                       agent_config(template.agentParticipants[0]))
    out.update({
        "kind": "agent",
        "topics": [topic_r1["topic"], topic_r2["topic"]],
        "mediators": [person_of(mediator_yaml_r1), person_of(mediator_yaml_r2)],
        "human_ratings": {t: answers[t] for t in (topic_r1["topic"], topic_r2["topic"])},
        "agent_ratings": agent_answers,
        "agent_stances": {r: f"{stances[r]['side']}/{stances[r]['strength']}" for r in ("r1", "r2")},
    })
    return out


if __name__ == "__main__":
    request = json.load(sys.stdin)
    try:
        handler = {"pair": create_pair, "agent": create_agent}[request["kind"]]
        json.dump({"ok": True, **handler(request)}, sys.stdout)
    except Exception as e:
        json.dump({"ok": False, "error": f"{type(e).__name__}: {e}"}, sys.stdout)
        sys.exit(1)
