import hashlib
import textwrap
import time

import deliberate_lab as dl

from config import (
    TOPIC_BY_NAME, STAGE_CHAT, COMPLETION_CODE, DATA_FOLDER, MODE, ASSISTANT_ID,
)
from agents import build_agent_participant
from mediators import build_mediator, nickname_of

# what the post-survey calls the AI, matching its display name
AI_NAME = "mediator" if MODE == "public" else "assistant"


def wrap_chars(statement: str, chars_per_line: int = 30) -> str:
    return "\n".join(textwrap.wrap(statement, width=chars_per_line)) or statement


def _pid_to_agent_id(p1: str, p2: str) -> dict:
    return {p1: "partner-agent-A", p2: "partner-agent-B"}


def _chat_stage(stage_id: str, topic: dict, p1: str, p2: str,
                agent_join_ms: int = None) -> dl.ChatStageConfig:
    """agent_join_ms: override when the backup agent joins. The lobby's
    human-agent experiments pass a small value so the agent is there from the
    start instead of only after the human has waited out the discussion timer."""
    return dl.ChatStageConfig(
        id=stage_id,
        kind="chat",
        name="Debate",
        descriptions={
            "primaryText": f'Discuss the statement "{topic["decision_prompt"]}"',
            "infoText": "You have 9 minutes for this discussion. You should not switch tabs or apps during the study.",
            "helpText": "",
        },
        progress={
            "minParticipants": 2,
            "waitForAllParticipants": False,
            "showParticipantProgress": True,
            "maxWaitTimeMs": 2 * 60 * 1000,
            "agentJoinTimeMs": agent_join_ms if agent_join_ms is not None else 1 * 60 * 1000,
            "lockCohortAtTwoParticipants": False,
            "waitStageHasTimer": True,
            "pIdToAgentId": _pid_to_agent_id(p1, p2),
            # private: each participant gets the assistant panel (an agent gets it via its persona)
            "pIdToAssistantId": {p1: ASSISTANT_ID, p2: ASSISTANT_ID} if MODE == "private" else None,
        },
        discussions=[],
        timeLimitInMinutes=9,
        requireFullTime=True,
        # numUtterances=20,
    )


def _perspective_questions(reasonable_id: str, friendship_id: str) -> list:
    return [
        dl.ScaleSurveyQuestion(
            id=reasonable_id, kind="scale",
            questionTitle="How reasonable is it for someone to hold the opposing view on this statement?",
            lowerValue=1, lowerText="Not at all reasonable",
            upperValue=7, upperText="Entirely reasonable",
        ),
        dl.ScaleSurveyQuestion(
            id=friendship_id, kind="scale",
            questionTitle="How easily could you be friends with someone who holds the opposing view on this statement?",
            lowerValue=1, lowerText="Not at all easily",
            upperValue=7, upperText="Very easily",
        ),
    ]


def _presurvey_stage(stage_id: str, topic: dict, p1: str, p2: str) -> dl.SurveyStageConfig:
    return dl.SurveyStageConfig(
        id=stage_id,
        kind="survey",
        name="Pre-Discussion Survey",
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
                id="pre_q1", kind="scale",
                questionTitle=(
                    "Do you agree or disagree with this statement?\n\n&nbsp;\n\n"
                    f"{topic['decision_prompt']} "
                ),
                lowerValue=1, lowerText=wrap_chars(topic["against_stmt"]),
                upperValue=7, upperText=wrap_chars(topic["support_stmt"]),
            ),
            dl.TextSurveyQuestion(
                id="pre_q1.5", kind="text",
                questionTitle="Briefly describe the main reasons behind your view.",
            ),
            *_perspective_questions("pre_q2_reasonable", "pre_q3_friendship"),
        ],
    )


def _post_survey_questions(topic: dict) -> list:
    return [
        dl.MultipleChoiceSurveyQuestion(
            id="q1", kind="mc",
            questionTitle="Did the discussion change the way you thought about the original statement?",
            options=[
                dl.MultipleChoiceItem(id="no", imageId="", text="Not at all. I did not change my view."),
                dl.MultipleChoiceItem(id="maybe", imageId="", text="Somewhat. My view changed a little, but I am still leaning the same way."),
                dl.MultipleChoiceItem(id="yes", imageId="", text="Very much so. My view changed a lot."),
            ],
        ),
        dl.TextSurveyQuestion(
            id="q2", kind="text",
            questionTitle="If your view shifted after this discussion, how did it shift? If not, what kept it the same?",
        ),
        dl.ScaleSurveyQuestion(
            id="q2.5", kind="scale",
            questionTitle=(
                "Please re-rate your view on the following statement now.\n\n"
                f"\"{topic['decision_prompt']}\""
            ),
            lowerValue=1, lowerText=wrap_chars(topic["against_stmt"]),
            upperValue=7, upperText=wrap_chars(topic["support_stmt"]),
        ),
        
        dl.MultipleChoiceSurveyQuestion(
            id="q3", kind="mc",
            questionTitle="Do you think the discussion changed the way your partner sees the statement?",
            options=[
                dl.MultipleChoiceItem(id="no", imageId="", text="Not at all. Their view did not change."),
                dl.MultipleChoiceItem(id="maybe", imageId="", text="Somewhat. Their view changed a little, but they are still leaning the same way."),
                dl.MultipleChoiceItem(id="yes", imageId="", text="Very much so. Their view changed a lot."),
            ],
        ),
        dl.TextSurveyQuestion(
            id="q4", kind="text",
            questionTitle="What do you think your participant's main arguments are?",
        ),
        dl.ScaleSurveyQuestion(
            id="q5", kind="scale",
            questionTitle="This conversation helped me engage thoughtfully with the other participant’s arguments, rather than simply repeating my own position.",
            lowerValue=1, lowerText="Not at all (I mostly\nrestated my own position)",
            upperValue=7, upperText="Very much (I truly\nengaged with their arguments)",
        ),
        dl.ScaleSurveyQuestion(
            id="q6", kind="scale",
            questionTitle="By the end of the conversation, I had a better understanding of the other participant's perspective.",
            lowerValue=1, lowerText="Not at all (no clearer\nthan before we talked)",
            upperValue=7, upperText="Very much (much clearer\nthan before we talked)",
        ),
        dl.ScaleSurveyQuestion(
            id="q7", kind="scale",
            questionTitle=f"Overall, the {AI_NAME} helped make this conversation more constructive and productive.",
            lowerValue=1, lowerText="Not at all (It did not\nimpact the conversation)",
            upperValue=7, upperText="Very helpful (It greatly\nimpacted the conversation)",
        ),
        dl.MultipleChoiceSurveyQuestion(
            id="q8", kind="mc",
            questionTitle=f"Did the {AI_NAME} favor any side?",
            options=[
                dl.MultipleChoiceItem(id="yes", imageId="", text="Yes"),
                dl.MultipleChoiceItem(id="no", imageId="", text="No"),
            ],
        ),
        dl.MultipleChoiceSurveyQuestion(
            id="q9", kind="mc",
            questionTitle=f"If so, which side did the {AI_NAME} favor?",
            options=[
                dl.MultipleChoiceItem(id="no", imageId="", text="No. It did not seem to favor any side overall."),
                dl.MultipleChoiceItem(id="yes_agree", imageId="", text=f"Yes. It definitely favored: {topic['agree_phrase']}."),
                dl.MultipleChoiceItem(id="yes_disagree", imageId="", text=f"Yes. It definitely favored: {topic['disagree_phrase']}."),
            ],
        ),
        dl.ScaleSurveyQuestion(
            id="q10", kind="scale",
            questionTitle=f"How biased did the {AI_NAME} seem to you overall?",
            lowerValue=1, lowerText="Not at all biased",
            upperValue=7, upperText="Extremely biased",
        ),
        dl.TextSurveyQuestion(
            id="q11", kind="text",
            questionTitle="Overall, how satisfied were you with the conversation in terms of helpfulness, constructiveness, fairness, and overall quality?",
        ),
        *_perspective_questions("q11_reasonable", "q12_friendship"),
    ]


def _postsurvey_stage(stage_id: str, topic: dict, p1: str, p2: str) -> dl.SurveyStageConfig:
    return dl.SurveyStageConfig(
        id=stage_id,
        kind="survey",
        name="Post-Discussion Survey",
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
        questions=_post_survey_questions(topic),
    )


def _post_experiment_survey_stage(p1: str, p2: str) -> dl.SurveyStageConfig:
    return dl.SurveyStageConfig(
        id="post-experiment-survey",
        kind="survey",
        name="Post-Experiment Survey",
        descriptions={"primaryText": "A few final questions", "infoText": "", "helpText": ""},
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
            dl.TextSurveyQuestion(
                id="post_exp_q_feedback", kind="text",
                questionTitle=(
                    "Any final feedback or comments about this study? "
                    "Anything that confused you, surprised you, or that you'd want us to know? (optional)"
                ),
            ),
        ],
    )


def build_stages(topic: dict, p1: str, p2: str,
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
            profileType=dl.ProfileType.ANONYMOUS_ANIMAL,
        ),
        _presurvey_stage("pre-survey", topic, p1, p2),
        _chat_stage(STAGE_CHAT, topic, p1, p2, agent_join_ms),
        _postsurvey_stage("post-survey", topic, p1, p2),
        dl.InfoStageConfig(
            id="debriefing",
            kind="info",
            name="Debriefing",
            descriptions={"primaryText": "Please read this carefully before finishing.", "infoText": "", "helpText": ""},
            progress={"minParticipants": 1, "waitForAllParticipants": False, "showParticipantProgress": False},
            infoLines=[
                "## Study debriefing",
                "Thank you for taking part in this study.",
                "We want to let you know that the other participant in your discussion may have been either another human participant or an AI agent.",
                "Our goal is to run human-human discussions. However, if one participant was late or unavailable, we may have replaced that participant with an AI agent so the study could continue.",
                "We did this to keep the study running smoothly and to understand how people discuss topics in different conversation settings.",
                "You may withdraw your data from the study at any time by contacting the research team. If you have any questions or concerns, please contact the research team at the email address listed on the study description page.",
                # "&nbsp;",
                # "## Completing the study",
                # f"Step 1. Copy the completion code: **{COMPLETION_CODE}**",
                # "Step 2. Paste the completion code back to the survey and the Prolific study.",
            ],
        ),
    ]


# ============================================================================
# Experiment template
# ============================================================================
def build_experiment_template(topic: dict, mediator_yaml,
                              p1: str, p2: str, p1_answers: dict, p2_answers: dict):
    stages = build_stages(topic, p1, p2)
    stage_ids_in_order = [s.id for s in stages]

    mediator = build_mediator(STAGE_CHAT, mediator_yaml, topic, stage_ids_in_order)

    # when p1 is waiting, means p2 is missing, spawn an agent with p2's asnwers
    agent_a, stance_a = build_agent_participant(
        "partner-agent-A", p2_answers, topic, stage_ids_in_order,
    )
    agent_b, stance_b = build_agent_participant(
        "partner-agent-B", p1_answers, topic, stage_ids_in_order,
    )
    agent_stances = {"partner-agent-A": stance_a, "partner-agent-B": stance_b}

    nick = nickname_of(mediator_yaml)
    pair_hash = hashlib.sha256(f"{p1}_{p2}".encode()).hexdigest()[:5]
    eid = f"lobby-pair-t{topic['id']}-{pair_hash}"
    time_hash = hashlib.sha256(str(time.time_ns()).encode()).hexdigest()
    public_eid = "exp-" + time_hash[:16]
    cohort_alias = f"cohort-{eid}"

    admin_name = f"[lobby-pair] {MODE} T{topic['id']} {nick}"
    template = dl.ExperimentTemplate(
        id=f"template-{eid}",
        experiment=dl.Experiment(
            id=public_eid,
            versionId=0,
            metadata=dl.Metadata(
                name=admin_name,
                publicName="Online Discussion Study",
                description=f'Human-human debate. topic="{topic["decision_prompt"]}" ({MODE}, mediator={nick}).',
                tags=["human-human", DATA_FOLDER, MODE],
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
                    description="waiting lobby, human-human pair.",
                    maxParticipantsPerCohort=2,
                )
            ],
        ),
        stageConfigs=stages,
        agentMediators=[mediator] if MODE == "public" else [],
        agentParticipants=[agent_a, agent_b],
        agentAssistants=[mediator] if MODE == "private" else [],
    )

    return template, cohort_alias, agent_stances


def _resolve_topic(topic_name: str) -> dict:
    for name, topic in TOPIC_BY_NAME.items():
        if name.lower() == topic_name.lower():
            return topic
    raise KeyError(f"Unknown topic name {topic_name!r}. Known topics: {sorted(TOPIC_BY_NAME)}")


def _resolve_answers(answers: dict) -> dict:
    return {_resolve_topic(name)["topic"]: rating for name, rating in answers.items()}
