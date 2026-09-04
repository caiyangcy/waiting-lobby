import copy
import random

import deliberate_lab as dl

from config import AGENT_TEMPLATE_FILE, STAGE_CHAT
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
    for key in ("human_style_prompt", "should_concede_prompt", "thought_prompt",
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
        concedeStrength=tpl["concede_strength"],
        shouldConcedePrompt=[
            dl.TextPromptItem(type="TEXT", text=tpl["should_concede_prompt"]),
            stage_display(),
        ],
        thoughtPrompt=[
            dl.TextPromptItem(type="TEXT", text=tpl["thought_prompt"]),
            stage_display(),
        ],
        prompt=[
            *yaml_prompt_items(tpl, stage_id, stage_ids_in_order),
            *_stance_context_items(tpl),
            dl.TextPromptItem(type="TEXT", text=tpl["human_style_prompt"]),
        ],
        shouldRespondPrompt=None,
        minParticipantMessagesBeforeResponding=tpl["min_participant_messages_before_responding"],
        structuredOutputConfig=build_structured_output(tpl),
        generationConfig=build_generation(tpl, "chat_generation"),
        chatSettings=yaml_chat_settings(tpl),
        numRetries=tpl["num_retries"],
        includeThoughtHistory=[stage_id],
        includePersona=[stage_id],
    )


def _agent_survey_prompt(tpl: dict, stage_id: str, stage_ids_in_order: list,
                         survey_prompt_key: str, gen_key: str,
                         persona_stages: list = None, thought_stages: list = None) -> dl.GenericPromptConfig:
    extra = []
    if tpl.get(survey_prompt_key):
        extra.append(dl.TextPromptItem(type="TEXT", text=tpl[survey_prompt_key]))
    return dl.GenericPromptConfig(
        id=stage_id,
        type=dl.StageKind.survey,
        includeScaffoldingInPrompt=True,
        includeConcessionInPrompt=True,
        prompt=[
            *yaml_prompt_items(tpl, stage_id, stage_ids_in_order),
            *_stance_context_items(tpl),
            *extra,
        ],
        generationConfig=build_generation(tpl, gen_key),
        numRetries=tpl["num_retries"],
        includePersona=persona_stages,
        includeThoughtHistory=thought_stages,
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
        prompt=[
            *yaml_prompt_items(base, "post-experiment-survey", stage_ids_in_order),
            dl.TextPromptItem(type="TEXT", text=text),
        ],
        generationConfig=build_generation(base, "post_survey_generation"),
        numRetries=base["num_retries"],
        includePersona=[STAGE_CHAT],
        includeThoughtHistory=[STAGE_CHAT],
    )


def build_agent_participant(agent_id: str, answers: dict, topic: dict,
                            stage_ids_in_order: list) -> tuple:
    base = _load_agent_template()
    tpl, stance = _fill_agent_stance(base, topic, answers[topic["topic"]])

    prompt_map = {
        "pre-survey": _agent_survey_prompt(tpl, "pre-survey", stage_ids_in_order, "pre_survey_prompt", "pre_survey_generation",
                                           persona_stages=[], thought_stages=None),
        STAGE_CHAT: _agent_chat_prompt(tpl, STAGE_CHAT, stage_ids_in_order),
        "post-survey": _agent_survey_prompt(tpl, "post-survey", stage_ids_in_order, "post_survey_prompt", "post_survey_generation",
                                            persona_stages=[STAGE_CHAT], thought_stages=[STAGE_CHAT]),
    }
    if base.get("post_post_survey_prompt"):
        prompt_map["post-experiment-survey"] = _post_experiment_survey_prompt(
            base, topic, stage_ids_in_order,
        )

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
        ),
        promptMap=prompt_map,
    )
    return template, stance
