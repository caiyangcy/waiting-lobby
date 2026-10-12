import copy
import random

import deliberate_lab as dl

from config import AGENT_TEMPLATE_FILE, STAGE_CHAT, MODE, ASSISTANT_ID
from common import (
    load_yaml, yaml_prompt_items, yaml_chat_settings,
    build_generation, build_structured_output,
)


def _load_agent_template() -> dict:
    return load_yaml(AGENT_TEMPLATE_FILE)


def _stance_from_rating(rating: int) -> tuple:
    if rating == 4:
        return random.choice(("support", "counter")), "mildly"
    side = "support" if rating > 4 else "counter"
    distance = abs(rating - 4)
    if distance >= 3:
        strength = "strongly"
    elif distance == 2:
        strength = "moderately"
    else:
        strength = "mildly"
    return side, strength


def _fill_agent_stance(tpl: dict, topic: dict, rating: int) -> tuple:
    tpl = copy.deepcopy(tpl)
    side, strength = _stance_from_rating(rating)
    label, action = ("AGREEMENT", "support") if side == "support" else ("DISAGREEMENT", "oppose")
    tpl["concede_strength"] = rating

    substitutions = {
        "{topic_name}": topic["topic"],
        "{statement}": topic["decision_prompt"],
        "{stance_label}": label,
        "{stance_action}": action,
        "{stance_strength}": strength,
        "{stance_strength_raw}": str(rating),
    }

    def _substitute(text: str) -> str:
        for token, value in substitutions.items():
            text = text.replace(token, value)
        return text

    for item in tpl.get("prompt", []):
        if item.get("type") == "TEXT":
            item["text"] = _substitute(item["text"])
    for key in ("human_style_prompt", "should_concede_prompt", "thought_prompt", "persona_prompt", "character",
                "post_survey_prompt", "pre_survey_prompt", "agent_config"):
        if tpl.get(key):
            tpl[key] = _substitute(tpl[key])

    stance = {"side": label, "strength": strength, "rating": rating}
    return tpl, stance


def _stance_context_items(tpl: dict) -> list:
    # Extra stance text from the yaml's agent_config block, if the template has
    # one (the competition yaml leaves it empty — there the stance lives inside
    # pre/post_survey_prompt, and reaches the chat via survey answers in context).
    if not tpl.get("agent_config"):
        return []
    return [dl.TextPromptItem(type="TEXT", text=tpl["agent_config"])]


def _agent_chat_prompt(tpl: dict, stage_id: str, stage_ids_in_order: list) -> dl.ChatPromptConfig:
    def stage_display():
        return dl.StageContextPromptItem(
            type="STAGE_CONTEXT", stageId=stage_id,
            includePrimaryText=False, includeInfoText=False, includeHelpText=False,
            includeStageDisplay=True, includeParticipantAnswers=False,
        )

    return dl.ChatPromptConfig(
        id=stage_id,
        type=dl.ChatStageType.chat,
        includeScaffoldingInPrompt=tpl["include_scaffolding_in_prompt"],
        thoughtPrompt=[
            dl.TextPromptItem(type="TEXT", text=tpl["thought_prompt"]),
            stage_display(),
        ],
        characterPrompt=[
            dl.TextPromptItem(type="TEXT", text=tpl["persona_prompt"]),
            stage_display(),
        ],
        prompt={
            "concede": [
                dl.TextPromptItem(type="TEXT", text=tpl["should_concede_prompt"]),
                stage_display(),
            ],
            "message": [
                *yaml_prompt_items(tpl, stage_id, stage_ids_in_order),
                *_stance_context_items(tpl),
                dl.TextPromptItem(type="TEXT", text=tpl["human_style_prompt"]),
                dl.PromptOutputPromptItem(type="PROMPT_OUTPUT", promptId="concede"),
                dl.CharacterContextPromptItem(type="CHARACTER_CONTEXT", stageIds=[stage_id]),
                dl.ThoughtHistoryContextPromptItem(type="THOUGHT_HISTORY_CONTEXT", stageIds=[stage_id]),
            ],
        },
        order={"1": ["concede"], "2": ["message"]},
        shouldRespondPrompt=None,
        minParticipantMessagesBeforeResponding=tpl["min_participant_messages_before_responding"],
        structuredOutputConfig=build_structured_output(tpl),
        generationConfig=build_generation(tpl, "chat_generation"),
        chatSettings=yaml_chat_settings(tpl),
        numRetries=tpl["num_retries"],
    )


def _agent_survey_prompt(tpl: dict, stage_id: str, stage_ids_in_order: list,
                         survey_prompt_key: str, gen_key: str,
                         persona_stages: list = [], thought_stages: list = []) -> dl.GenericPromptConfig:
    extra = []
    if tpl.get(survey_prompt_key):
        extra.append(dl.TextPromptItem(type="TEXT", text=tpl[survey_prompt_key]))
    return dl.GenericPromptConfig(
        id=stage_id,
        type=dl.StageKind.survey,
        includeScaffoldingInPrompt=True,
        includeConcessionInPrompt=True,
        prompt={"default": [
            *yaml_prompt_items(tpl, stage_id, stage_ids_in_order),
            *_stance_context_items(tpl),
            *extra,
            dl.CharacterContextPromptItem(type="CHARACTER_CONTEXT", stageIds=persona_stages),
            dl.ThoughtHistoryContextPromptItem(type="THOUGHT_HISTORY_CONTEXT", stageIds=thought_stages),
        ]},
        order={"1": ["default"]},
        generationConfig=build_generation(tpl, gen_key),
        numRetries=tpl["num_retries"],
    )


def _post_experiment_survey_prompt(base: dict, topic: dict,
                                   stage_ids_in_order: list) -> dl.GenericPromptConfig:
    text = base["post_post_survey_prompt"]
    text = text.replace("{topic_name}", topic["topic"])
    text = text.replace("{statement}", topic["decision_prompt"])
    return dl.GenericPromptConfig(
        id="post-experiment-survey",
        type=dl.StageKind.survey,
        includeScaffoldingInPrompt=True,
        includeConcessionInPrompt=True,
        prompt={"default": [
            *yaml_prompt_items(base, "post-experiment-survey", stage_ids_in_order),
            dl.TextPromptItem(type="TEXT", text=text),
            dl.CharacterContextPromptItem(type="CHARACTER_CONTEXT", stageIds=[STAGE_CHAT]),
            dl.ThoughtHistoryContextPromptItem(type="THOUGHT_HISTORY_CONTEXT", stageIds=[STAGE_CHAT]),
        ]},
        order={"1": ["default"]},
        generationConfig=build_generation(base, "post_survey_generation"),
        numRetries=base["num_retries"],
    )


def build_agent_participant(agent_id: str, answers: dict, topic: dict,
                            stage_ids_in_order: list) -> tuple:
    base = _load_agent_template()
    tpl, stance = _fill_agent_stance(base, topic, answers[topic["topic"]])

    prompt_map = {
        "pre-survey": _agent_survey_prompt(tpl, "pre-survey", stage_ids_in_order, "pre_survey_prompt", "pre_survey_generation",
                                           persona_stages=[], thought_stages=[]),
        STAGE_CHAT: _agent_chat_prompt(tpl, STAGE_CHAT, stage_ids_in_order),
        "post-survey": _agent_survey_prompt(tpl, "post-survey", stage_ids_in_order, "post_survey_prompt", "post_survey_generation",
                                            persona_stages=[STAGE_CHAT], thought_stages=[STAGE_CHAT]),
    }

    persona_yaml = base["persona"]
    model_yaml = base["model"]
    template = dl.AgentParticipantTemplate(
        persona=dl.ParticipantPersona(
            id=agent_id,
            name=persona_yaml["name"],
            defaultProfile=dl.ParticipantProfileBase(
                name=persona_yaml["name"],
                avatar=persona_yaml["avatar"],
                pronouns=persona_yaml["pronouns"],
            ),
            defaultModelSettings=dl.AgentModelSettings(
                apiType=getattr(dl.ApiKeyType, model_yaml["apiType"]),
                modelName=model_yaml["modelName"],
            ),
            # starting persona; a backup agent joins via pIdToAgentId, which reads it from here,
            # and lobby_api.agent_config passes it on for the solo-session agent
            character={STAGE_CHAT: tpl["character"]},
            # private: the agent gets the same assistant as the human it stands in for
            assistantId=ASSISTANT_ID if MODE == "private" else None,
        ),
        promptMap=prompt_map,
    )
    return template, stance
