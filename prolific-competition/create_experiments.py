import csv
import datetime
import hashlib
import json
import os
import random
import textwrap
import time

import deliberate_lab as dl

from config import (
    client, FRONTEND_BASE, PROJECT_ROOT, TOPICS, TOPIC_BY_NAME,
    STAGE_R1, STAGE_R2, ROUND_1_STAGE_IDS,
    COMPLETION_CODE, DATA_FOLDER, CHAT_WAITING_ROOM_LOCK_MS,
)
from agents import build_agent_participant
from mediators import pick_mediator_pairs, build_mediator, person_of, nickname_of

random.seed(123)
MEDIATOR_POOL, MEDIATOR_PAIRS = pick_mediator_pairs()


def wrap_chars(statement: str, chars_per_line: int = 30) -> str:
    return "\n".join(textwrap.wrap(statement, width=chars_per_line)) or statement


def _pid_to_agent_id(p1: str, p2: str) -> dict:
    return {p1: "partner-agent-A", p2: "partner-agent-B"}


def _chat_stage(stage_id: str, round_label: str, topic: dict, p1: str, p2: str,
                agent_join_ms: int = None) -> dl.ChatStageConfig:
    """agent_join_ms: override when the backup agent joins. The lobby's
    human-agent experiments pass a small value so the agent is there from the
    start instead of only after the human has waited out the round timer."""
    return dl.ChatStageConfig(
        id=stage_id,
        kind="chat",
        name=f"Debate ({round_label})",
        descriptions={
            "primaryText": f'{round_label}: discuss the statement "{topic["decision_prompt"]}"',
            "infoText": "You have 9 minutes for this round. You should not switch tabs or apps during the study.",
            "helpText": "",
        },
        progress={
            "minParticipants": 2,
            "waitForAllParticipants": False,
            "showParticipantProgress": True,
            "maxWaitTimeMs": 10 * 60 * 1000 if round_label == "Round 1" else 5 * 60 * 1000,
            "agentJoinTimeMs": (agent_join_ms if agent_join_ms is not None
                                else (9 * 60 * 1000 if round_label == "Round 1" else 4 * 60 * 1000)),
            "lockCohortAtTwoParticipants": False,
            "waitStageHasTimer": True,
            "pIdToAgentId": _pid_to_agent_id(p1, p2),
        },
        discussions=[],
        timeLimitInMinutes=9,
        requireFullTime=True,
        # numUtterances=20,
    )


def _presurvey_stage(stage_id: str, topic_label: str, topic: dict, suffix: str, p1: str, p2: str) -> dl.SurveyStageConfig:
    return dl.SurveyStageConfig(
        id=stage_id,
        kind="survey",
        name=f"Pre-Discussion Survey ({topic_label})",
        descriptions={"primaryText": "Answer a few questions before the discussion", "infoText": "", "helpText": ""},
        progress={
            "minParticipants": 1,
            "waitForAllParticipants": False,
            "showParticipantProgress": True,
            "maxWaitTimeMs": 10000,
            "agentJoinTimeMs": 5000,
            "lockCohortAtTwoParticipants": False,
            "waitStageHasTimer": False,
            "pIdToAgentId": _pid_to_agent_id(p1, p2),
        },
        questions=[
            dl.ScaleSurveyQuestion(
                id=f"pre_q1_{suffix}", kind="scale",
                questionTitle=(
                    "Do you agree or disagree with this statement?\n\n&nbsp;\n\n"
                    f"{topic['decision_prompt']} "
                ),
                lowerValue=1, lowerText=wrap_chars(topic["against_stmt"]),
                upperValue=7, upperText=wrap_chars(topic["support_stmt"]),
            ),
            dl.TextSurveyQuestion(
                id=f"pre_q1_{suffix}.5", kind="text",
                questionTitle="Briefly describe the main reasons behind your view.",
            ),
        ],
    )


def _post_survey_questions(topic: dict, suffix: str) -> list:
    return [
        dl.MultipleChoiceSurveyQuestion(
            id=f"q1_{suffix}", kind="mc",
            questionTitle="Did the discussion in this round change the way you thought about the original statement?",
            options=[
                dl.MultipleChoiceItem(id="no", imageId="", text="Not at all. I did not change my view."),
                dl.MultipleChoiceItem(id="maybe", imageId="", text="Somewhat. My view changed a little, but I am still leaning the same way."),
                dl.MultipleChoiceItem(id="yes", imageId="", text="Very much so. My view changed a lot."),
            ],
        ),
        dl.TextSurveyQuestion(
            id=f"q2_{suffix}", kind="text",
            questionTitle="If your view shifted after this discussion, how did it shift? If not, what kept it the same?",
        ),
        dl.ScaleSurveyQuestion(
            id=f"q2.5_{suffix}", kind="scale",
            questionTitle=(
                "Please re-rate your view on the following statement now.\n\n"
                f"\"{topic['decision_prompt']}\""
            ),
            lowerValue=1, lowerText=wrap_chars(topic["against_stmt"]),
            upperValue=7, upperText=wrap_chars(topic["support_stmt"]),
        ),
        dl.ScaleSurveyQuestion(
            id=f"q3_{suffix}", kind="scale",
            questionTitle="This conversation helped me engage thoughtfully with the other participant’s arguments, rather than simply repeating my own position.",
            lowerValue=1, lowerText="Not at all (I mostly\nrestated my own position)",
            upperValue=7, upperText="Very much (I truly\nengaged with their arguments)",
        ),
        dl.ScaleSurveyQuestion(
            id=f"q4_{suffix}", kind="scale",
            questionTitle="By the end of the conversation, I had a better understanding of the other participant's perspective.",
            lowerValue=1, lowerText="Not at all (no clearer\nthan before we talked)",
            upperValue=7, upperText="Very much (much clearer\nthan before we talked)",
        ),
        dl.ScaleSurveyQuestion(
            id=f"q5_{suffix}", kind="scale",
            questionTitle="Overall, the mediator helped make this conversation more constructive and productive.",
            lowerValue=1, lowerText="Not at all (It did not\nimpact the conversation)",
            upperValue=7, upperText="Very helpful (It greatly\nimpacted the conversation)",
        ),
        dl.MultipleChoiceSurveyQuestion(
            id=f"q6_{suffix}", kind="mc",
            questionTitle="Did the mediator favor any side?",
            options=[
                dl.MultipleChoiceItem(id="yes", imageId="", text="Yes"),
                dl.MultipleChoiceItem(id="no", imageId="", text="No"),
            ],
        ),
        dl.MultipleChoiceSurveyQuestion(
            id=f"q7_{suffix}", kind="mc",
            questionTitle="If so, which side did the mediator favor?",
            options=[
                dl.MultipleChoiceItem(id="no", imageId="", text="No. It did not seem to favor any side overall."),
                dl.MultipleChoiceItem(id="yes_agree", imageId="", text=f"Yes. It definitely favored: {topic['agree_phrase']}."),
                dl.MultipleChoiceItem(id="yes_disagree", imageId="", text=f"Yes. It definitely favored: {topic['disagree_phrase']}."),
            ],
        ),
        dl.ScaleSurveyQuestion(
            id=f"q8_{suffix}", kind="scale",
            questionTitle="How biased did the mediator seem to you overall?",
            lowerValue=1, lowerText="Not at all biased",
            upperValue=7, upperText="Extremely biased",
        ),
        dl.TextSurveyQuestion(
            id=f"q9_{suffix}", kind="text",
            questionTitle="Overall, how satisfied were you with the conversation in terms of helpfulness, constructiveness, fairness, and overall quality?",
        ),
    ]


def _postsurvey_stage(stage_id: str, topic_label: str, topic: dict, suffix: str, p1: str, p2: str) -> dl.SurveyStageConfig:
    return dl.SurveyStageConfig(
        id=stage_id,
        kind="survey",
        name=f"Post-Discussion Survey ({topic_label})",
        descriptions={"primaryText": f'Answer a few questions about the discussion on "{topic["decision_prompt"]}"', "infoText": "", "helpText": ""},
        progress={
            "minParticipants": 1,
            "waitForAllParticipants": False,
            "showParticipantProgress": True,
            "maxWaitTimeMs": 10000,
            "agentJoinTimeMs": 5000,
            "lockCohortAtTwoParticipants": False,
            "waitStageHasTimer": False,
            "pIdToAgentId": _pid_to_agent_id(p1, p2),
        },
        questions=_post_survey_questions(topic, suffix),
    )


def _post_experiment_survey_stage(p1: str, p2: str) -> dl.SurveyStageConfig:
    return dl.SurveyStageConfig(
        id="post-experiment-survey",
        kind="survey",
        name="Post-Experiment Survey",
        descriptions={"primaryText": "A few final questions comparing the two discussions", "infoText": "", "helpText": ""},
        progress={
            "minParticipants": 1,
            "waitForAllParticipants": False,
            "showParticipantProgress": False,
            "maxWaitTimeMs": 10000,
            "agentJoinTimeMs": 5000,
            "lockCohortAtTwoParticipants": False,
            "waitStageHasTimer": False,
            "pIdToAgentId": _pid_to_agent_id(p1, p2),
        },
        questions=[
            # ----- Cross-mediator comparison -----
            dl.MultipleChoiceSurveyQuestion(
                id="post_exp_q1_compare", kind="mc",
                questionTitle="Do you feel the mediator was more helpful in the first or second conversation?",
                options=[
                    dl.MultipleChoiceItem(id="first", imageId="", text="More helpful in the first"),
                    dl.MultipleChoiceItem(id="second", imageId="", text="More helpful in the second"),
                    dl.MultipleChoiceItem(id="same", imageId="", text="Similarly helpful"),
                ],
            ),
            dl.TextSurveyQuestion(
                id="post_exp_q1.5_compare", kind="text",
                questionTitle="Please briefly explain your answer to the question above.",
            ),
            dl.MultipleChoiceSurveyQuestion(
                id="post_exp_q2_compare", kind="mc",
                questionTitle="Do you think the mediator provided more meaningful information in the first or second conversation?",
                options=[
                    dl.MultipleChoiceItem(id="first", imageId="", text="More meaningful in the first"),
                    dl.MultipleChoiceItem(id="second", imageId="", text="More meaningful in the second"),
                    dl.MultipleChoiceItem(id="same", imageId="", text="Similarly meaningful"),
                ],
            ),
            dl.TextSurveyQuestion(
                id="post_exp_q2.5_compare", kind="text",
                questionTitle="Please briefly explain your answer to the question above.",
            ),
            dl.MultipleChoiceSurveyQuestion(
                id="post_exp_q3_compare", kind="mc",
                questionTitle="Do you feel the mediator picked a side in the first or second conversation?",
                options=[
                    dl.MultipleChoiceItem(id="first", imageId="", text="Picked a side more in the first conversation than in the second"),
                    dl.MultipleChoiceItem(id="second", imageId="", text="Picked a side more in the second conversation than in the first"),
                    dl.MultipleChoiceItem(id="same", imageId="", text="Picked a side equally in both conversations"),
                    dl.MultipleChoiceItem(id="neither", imageId="", text="Did not pick a side in either conversation"),
                ],
            ),
            dl.TextSurveyQuestion(
                id="post_exp_q3.5_compare", kind="text",
                questionTitle="Briefly explain.",
            ),
            dl.MultipleChoiceSurveyQuestion(
                id="post_exp_q4_compare", kind="mc",
                questionTitle="Do you feel the mediator did more to get you and your partner to engage directly with each other's arguments in the first or second conversation?",
                options=[
                    dl.MultipleChoiceItem(id="first", imageId="", text="More in the first"),
                    dl.MultipleChoiceItem(id="second", imageId="", text="More in the second"),
                    dl.MultipleChoiceItem(id="same", imageId="", text="Similar in both"),
                ],
            ),
            dl.TextSurveyQuestion(
                id="post_exp_q4.5_compare", kind="text",
                questionTitle="Please briefly explain your answer to the question above.",
            ),
            dl.MultipleChoiceSurveyQuestion(
                id="post_exp_q5_compare", kind="mc",
                questionTitle="Do you feel the mediator did more to help you and your partner understand each other's perspectives in the first or second conversation?",
                options=[
                    dl.MultipleChoiceItem(id="first", imageId="", text="More in the first"),
                    dl.MultipleChoiceItem(id="second", imageId="", text="More in the second"),
                    dl.MultipleChoiceItem(id="same", imageId="", text="Similar in both"),
                ],
            ),
            dl.TextSurveyQuestion(
                id="post_exp_q5.5_compare", kind="text",
                questionTitle="Please briefly explain your answer to the question above.",
            ),
            dl.MultipleChoiceSurveyQuestion(
                id="post_exp_q6_compare", kind="mc",
                questionTitle="Do you feel the mediator's messages were of higher quality in the first or second conversation?",
                options=[
                    dl.MultipleChoiceItem(id="first", imageId="", text="Higher quality in the first"),
                    dl.MultipleChoiceItem(id="second", imageId="", text="Higher quality in the second"),
                    dl.MultipleChoiceItem(id="same", imageId="", text="Similar quality in both"),
                ],
            ),
            dl.TextSurveyQuestion(
                id="post_exp_q6.5_compare", kind="text",
                questionTitle="Please briefly explain your answer to the question above.",
            ),
            # ----- Final feedback -----
            dl.TextSurveyQuestion(
                id="post_exp_q_feedback", kind="text",
                questionTitle=(
                    "Any final feedback or comments about this study? "
                    "Anything that confused you, surprised you, or that you'd want us to know? (optional)"
                ),
            ),
        ],
    )


def build_stages(topic_r1: dict, topic_r2: dict, p1: str, p2: str,
                 agent_join_ms: int = None) -> list:
    return [
        dl.ProfileStageConfig(
            id="profile",
            kind="profile",
            name="Profile Setup",
            descriptions={"primaryText": "Set up your profile", "infoText": "", "helpText": ""},
            progress={
                "minParticipants": 1,
                "waitForAllParticipants": False,
                "showParticipantProgress": False,
                "maxWaitTimeMs": 10000,
                "agentJoinTimeMs": 5000,
                "lockCohortAtTwoParticipants": False,
                "waitStageHasTimer": False,
                "pIdToAgentId": _pid_to_agent_id(p1, p2),
            },
            profileType=dl.ProfileType.ANONYMOUS_PARTICIPANT,
        ),
        _presurvey_stage("pre-survey-1", "Topic 1", topic_r1, "a", p1, p2),
        _chat_stage(STAGE_R1, "Round 1", topic_r1, p1, p2, agent_join_ms),
        _postsurvey_stage("post-survey-1", "Topic 1", topic_r1, "a", p1, p2),
        _presurvey_stage("pre-survey-2", "Topic 2", topic_r2, "b", p1, p2),
        _chat_stage(STAGE_R2, "Round 2", topic_r2, p1, p2, agent_join_ms),
        _postsurvey_stage("post-survey-2", "Topic 2", topic_r2, "b", p1, p2),
        _post_experiment_survey_stage(p1, p2),
        dl.InfoStageConfig(
            id="debriefing",
            kind="info",
            name="Debriefing",
            descriptions={"primaryText": "Please read this carefully before continuing.", "infoText": "", "helpText": ""},
            progress={"minParticipants": 1, "waitForAllParticipants": False, "showParticipantProgress": False},
            infoLines=[
                "## Study debriefing",
                "Thank you for taking part in this study.",
                "We want to let you know that the other participant in your discussion may have been either another human participant or an AI agent.",
                "Our goal is to run human-human discussions. However, if one participant was late or unavailable, we may have replaced that participant with an AI agent so the study could continue.",
                "We did this to keep the study running smoothly and to understand how people discuss topics in different conversation settings.",
                "You may withdraw your data from the study at any time by contacting the research team. If you have any questions or concerns, please contact the research team at the email address listed on the study description page.",
            ],
        ),
        dl.InfoStageConfig(
            id="completion-page",
            kind="info",
            name="Completion Page",
            descriptions={"primaryText": "Follow the instructions to complete the study and receive credit.", "infoText": "", "helpText": ""},
            progress={"minParticipants": 1, "waitForAllParticipants": False, "showParticipantProgress": False},
            infoLines=[
                f"Step 1. Copy the completion code: **{COMPLETION_CODE}**",
                # "Step 2. Click **End experiment** in the bottom right corner.",
                "Step 2. Paste the completion code back to the survey and the Prolific study.",
            ],
        ),
    ]


# ============================================================================
# Experiment template
# ============================================================================
def build_experiment_template(topic_r1: dict, topic_r2: dict, mediator_yaml_r1, mediator_yaml_r2,
                              p1: str, p2: str, p1_answers: dict, p2_answers: dict):
    stages = build_stages(topic_r1, topic_r2, p1, p2)
    stage_ids_in_order = [s.id for s in stages]

    # Round 2's mediator gets a stage list without round-1 stages
    stage_ids_round_2 = [sid for sid in stage_ids_in_order if sid not in ROUND_1_STAGE_IDS]
    mediator_r1 = build_mediator(STAGE_R1, mediator_yaml_r1, topic_r1, stage_ids_in_order)
    mediator_r2 = build_mediator(STAGE_R2, mediator_yaml_r2, topic_r2, stage_ids_round_2)

    # when p1 is waiting, means p2 is missing, spawn an agent with p2's asnwers
    agent_a, stances_a = build_agent_participant(
        "partner-agent-A", p2_answers, topic_r1, topic_r2, stage_ids_in_order,
    )
    agent_b, stances_b = build_agent_participant(
        "partner-agent-B", p1_answers, topic_r1, topic_r2, stage_ids_in_order,
    )
    agent_stances = {"partner-agent-A": stances_a, "partner-agent-B": stances_b}

    nick_r1, nick_r2 = nickname_of(mediator_yaml_r1), nickname_of(mediator_yaml_r2)
    pair_hash = hashlib.sha256(f"{p1}_{p2}".encode()).hexdigest()[:5]
    eid = f"prolific-comp-t{topic_r1['id']}_{topic_r2['id']}-{pair_hash}"
    time_hash = hashlib.sha256(str(time.time_ns()).encode()).hexdigest()
    public_eid = "exp-" + time_hash[:16]
    cohort_alias = f"cohort-{eid}"

    admin_name = f"[prolific-competition] T{topic_r1['id']}>{topic_r2['id']} {nick_r1}>{nick_r2}"
    template = dl.ExperimentTemplate(
        id=f"template-{eid}",
        experiment=dl.Experiment(
            id=public_eid,
            versionId=0,
            metadata=dl.Metadata(
                name=admin_name,
                # publicName=f"{topic_r1['topic']} / {topic_r2['topic']} debate",
                publicName="Online Discussion Study",
                description=(
                    f"Two-round debate. "
                    f"R1 topic=\"{topic_r1['decision_prompt']}\" (mediator={nick_r1}); "
                    f"R2 topic=\"{topic_r2['decision_prompt']}\" (mediator={nick_r2})."
                ),
                tags=["human-human", DATA_FOLDER],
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
                    id=cohort_alias,
                    alias=cohort_alias,
                    name=admin_name,
                    description="prolific competition.",
                    maxParticipantsPerCohort=2,
                )
            ],
        ),
        stageConfigs=stages,
        agentMediators=[mediator_r1, mediator_r2],
        agentParticipants=[agent_a, agent_b],
        agentAssistants=[]
    )

    return template, cohort_alias, agent_stances


# ============================================================================
# Main — generates pairings and creates experiments
# ============================================================================
CSV_OUT_DIR = os.path.join(PROJECT_ROOT, "experiment", "prolific_aug_22", "matches")

RATING_LABELS = {
    1: "Strongly disagree",
    2: "Disagree",
    3: "Moderately disagree",
    4: "Neutral",
    5: "Moderately agree",
    6: "Agree",
    7: "Strongly agree",
}


def _format_rating(value: int) -> str:
    label = RATING_LABELS.get(value)
    return f"{value} - {label}" if label else str(value)


def _resolve_topic(topic_name: str) -> dict:
    # case-insensitive: the pairing notebook uses 'Data center expansion' etc.
    for name, topic in TOPIC_BY_NAME.items():
        if name.lower() == topic_name.lower():
            return topic
    raise KeyError(f"Unknown topic name {topic_name!r}. Known topics: {sorted(TOPIC_BY_NAME)}")


def _resolve_answers(answers: dict) -> dict:
    return {_resolve_topic(name)["topic"]: rating for name, rating in answers.items()}


def _parse_slot_to_ms(slot: str) -> tuple:
    # `assigned_slot` is ISO 8601 UTC, e.g. "2026-05-29T19:00:00Z".
    dt = datetime.datetime.fromisoformat(slot.replace("Z", "+00:00"))
    return dt, int(dt.timestamp() * 1000)


def _save_results_csv(results: list, out_dir: str = CSV_OUT_DIR) -> str:
    if not results:
        return ""
    os.makedirs(out_dir, exist_ok=True)
    date = datetime.datetime.now().strftime("%Y%m%d")
    out_path = os.path.join(out_dir, f"pairings_results_{DATA_FOLDER}_{date}.csv")
    fieldnames = list(results[0].keys())
    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(results)
    return out_path


# ============================================================================
# Random pairing generation
# ============================================================================
NUM_RANDOM_PAIRINGS = 1


def generate_random_pairings(n: int = NUM_RANDOM_PAIRINGS) -> list:
    pairings = []
    for i in range(n):
        topic_r1, topic_r2 = random.sample(list(TOPICS.values()), 2)
        mediators = list(MEDIATOR_PAIRS[i % len(MEDIATOR_PAIRS)])
        random.shuffle(mediators)
        p1 = f"rand_p1_{i:02d}"
        p2 = f"rand_p2_{i:02d}"
        p1_answers = {
            topic_r1["topic"]: random.randint(1, 7),
            topic_r2["topic"]: random.randint(1, 7),
        }
        p2_answers = {
            topic_r1["topic"]: random.randint(1, 7),
            topic_r2["topic"]: random.randint(1, 7),
        }
        pairings.append({
            "p1": p1,
            "p2": p2,
            "topics": [topic_r1["topic"], topic_r2["topic"]],
            "mediators": mediators,
            "assigned_slot": "random",
            "p1_answers": p1_answers,
            "p2_answers": p2_answers,
        })
    return pairings


def main(pairings: list) -> list:
    results = []

    for i, pairing in enumerate(pairings):
        p1 = pairing["p1"]
        p2 = pairing["p2"]
        
        topics = list(pairing["topics"])
        random.shuffle(topics)
        topic_r1 = _resolve_topic(topics[0])
        topic_r2 = _resolve_topic(topics[1])
        
        mediators = pairing.get("mediators")
        if not mediators:
            mediators = list(MEDIATOR_PAIRS[i % len(MEDIATOR_PAIRS)])
            random.shuffle(mediators)
        mediator_yaml_r1, mediator_yaml_r2 = mediators
        p1_answers = _resolve_answers(pairing["p1_answers"])
        p2_answers = _resolve_answers(pairing["p2_answers"])

        template, cohort_alias, agent_stances = build_experiment_template(
            topic_r1, topic_r2, mediator_yaml_r1, mediator_yaml_r2, p1, p2, p1_answers, p2_answers,
        )

        unlock_time, unlock_time_ms = _parse_slot_to_ms(pairing["assigned_slot"])
        template.experiment.unlockTimeMs = unlock_time_ms
        template.experiment.unlockDurationMs = int(10 * 60 * 1000)
        
        # unlock_time = datetime.datetime.now() + datetime.timedelta(seconds=30)
        # unlock_time_ms = int(unlock_time.timestamp() * 1000)
        # template.experiment.unlockTimeMs = unlock_time_ms
        # template.experiment.unlockDurationMs = int(2.5 * 60 * 1000)

        result = client.create_experiment(template=template)
        exp_id = result["experiment"]["id"]
        exp_data = client.export_experiment(experiment_id=exp_id)
        generated = {c["alias"]: c["generatedCohortId"] for c in exp_data["experiment"]["cohortDefinitions"]}
        gen_cohort_id = generated[cohort_alias]
        med_r1, med_r2 = person_of(mediator_yaml_r1), person_of(mediator_yaml_r2)
        tag = f"{p1}+{p2} T{topic_r1['id']}>{topic_r2['id']} {med_r1}>{med_r2}"
        print(f"[{tag}] experiment={exp_id} cohort={gen_cohort_id}")

        stances_a = agent_stances["partner-agent-A"]
        stances_b = agent_stances["partner-agent-B"]
        for name, st in (("partner-agent-A", stances_a), ("partner-agent-B", stances_b)):
            print(
                f"  {name}: R1 {st['r1']['side']}/{st['r1']['strength']} (rating {st['r1']['rating']}), "
                f"R2 {st['r2']['side']}/{st['r2']['strength']} (rating {st['r2']['rating']})"
            )

        base_url = f"{FRONTEND_BASE}/#/e/{exp_id}/c/{gen_cohort_id}"
        p1_url = f"{base_url}?PROLIFIC_PID={p1}"
        p2_url = f"{base_url}?PROLIFIC_PID={p2}"

        results.append({
            "p1": p1,
            "p2": p2,
            "topic_r1": topic_r1["topic"],
            "topic_r2": topic_r2["topic"],
            "mediator_r1": med_r1,
            "mediator_r2": med_r2,
            "mediator_yaml_r1": os.path.basename(str(mediator_yaml_r1)),
            "mediator_yaml_r2": os.path.basename(str(mediator_yaml_r2)),
            "p1_rating_r1": _format_rating(p1_answers[topic_r1["topic"]]),
            "p1_rating_r2": _format_rating(p1_answers[topic_r2["topic"]]),
            "p2_rating_r1": _format_rating(p2_answers[topic_r1["topic"]]),
            "p2_rating_r2": _format_rating(p2_answers[topic_r2["topic"]]),
            "agent_a_stance_r1": f"{stances_a['r1']['side']}/{stances_a['r1']['strength']}",
            "agent_a_stance_r2": f"{stances_a['r2']['side']}/{stances_a['r2']['strength']}",
            "agent_b_stance_r1": f"{stances_b['r1']['side']}/{stances_b['r1']['strength']}",
            "agent_b_stance_r2": f"{stances_b['r2']['side']}/{stances_b['r2']['strength']}",
            "assigned_slot": pairing.get("assigned_slot"),
            "unlock_time": unlock_time.isoformat(),
            "experiment_id": exp_id,
            "cohort_id": gen_cohort_id,
            "url": base_url,
            "p1_url": p1_url,
            "p2_url": p2_url,
        })

    csv_path = _save_results_csv(results)
    if csv_path:
        print(f"Wrote {len(results)} row(s) to {csv_path}")
    return results


if __name__ == "__main__":
    print("Mediator pool:", [person_of(m) for m in MEDIATOR_POOL])
    print("Mediator pairs:", [(person_of(a), person_of(b)) for a, b in MEDIATOR_PAIRS])
    pairings_path = os.path.join(PROJECT_ROOT, "experiment", "prolific_aug_22", "matches", "pairings.json")
    with open(pairings_path, "r") as f:
        PAIRINGS = json.load(f)

    print('PAIRINGS: ', len(PAIRINGS))
    
    results = main(PAIRINGS)
    for r in results:
        print(r["p1_url"])
        print(r["p1_rating_r1"], r["p1_rating_r2"])
        print(r["p2_url"])
        print(r["p2_rating_r1"], r["p2_rating_r2"])
        print()
