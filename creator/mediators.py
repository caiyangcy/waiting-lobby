from pathlib import Path

import deliberate_lab as dl

from config import MEDIATOR_DEFAULT_FILE, MEDIATOR_POOL_DIR, MODE, ASSISTANT_ID
from common import (
    load_yaml, substitute_tokens, replace_defaults, yaml_prompt_items,
    yaml_chat_settings, build_generation, build_structured_output,
)


def person_of(path) -> str:
    return Path(str(path)).stem.split(" - ")[-1].strip()


def nickname_of(path) -> str:
    # submitted mediator name, e.g. 'MeDee8 - Donovan Gleeson.yaml' -> 'MeDee8';
    # generic 'mediator' gets the person's initials appended to stay distinguishable
    nick = Path(str(path)).stem.split(" - ")[0].strip()
    if nick.lower() == "mediator":
        initials = "".join(w[0] for w in person_of(path).split())
        nick = f"{nick}-{initials}"
    return nick


# one mediator per experiment, sampled from every yaml in the folder
def mediator_pool() -> list:
    pool = sorted(Path(MEDIATOR_POOL_DIR).glob("*.yaml"))
    if not pool:
        raise FileNotFoundError(MEDIATOR_POOL_DIR)
    return pool


def build_mediator(chat_stage_id: str, yaml_path, topic: dict, stage_ids_in_order: list):
    """MODE "public": an AgentMediatorTemplate in the shared chat.
    MODE "private": the same prompt as an AgentAssistantTemplate, addressed to the one
    participant it helps and given their unsent draft (as TrAuSt's default assistant prompt)."""
    tpl = replace_defaults(load_yaml(yaml_path), load_yaml(MEDIATOR_DEFAULT_FILE))
    tpl = substitute_tokens(tpl, {
        "{topic_name}": f"Debate Topic: {topic['topic']}",
        "{topic_statement}": f"Debate Statement: {topic['decision_prompt']}",
    })

    prompt = yaml_prompt_items(tpl, chat_stage_id, stage_ids_in_order)
    if MODE == "private":
        prompt = [
            dl.TextPromptItem(type="TEXT", text="You are a private assistant helping one participant (not the whole group); only they see your messages. You are assisting:"),
            dl.ParticipantInfoPromptItem(type="PARTICIPANT_INFO"),
            *prompt,
            dl.TextPromptItem(type="TEXT", text="The participant is currently drafting the following message (not yet sent):"),
            dl.ParticipantChatInputPromptItem(type="PARTICIPANT_CHAT_INPUT"),
        ]

    init_prompt = tpl.get("initialization_context_prompt")
    chat_prompt = dl.ChatPromptConfig(
        id=chat_stage_id,
        type=dl.ChatStageType.chat,
        includeScaffoldingInPrompt=tpl["include_scaffolding_in_prompt"],
        prompt={"default": prompt},
        initializationContextPrompt=(
            yaml_prompt_items({**tpl, "prompt": init_prompt}, chat_stage_id, stage_ids_in_order)
            if init_prompt else None
        ),
        shouldRespondPrompt=yaml_prompt_items(
            {**tpl, "prompt": tpl.get("should_respond_prompt"), "context": tpl.get("should_respond_context")},
            chat_stage_id, stage_ids_in_order,
        ),
        minParticipantMessagesBeforeResponding=tpl["min_participant_messages_before_responding"],
        concedeStrength=None,
        structuredOutputConfig=build_structured_output(tpl),
        generationConfig=build_generation(tpl, "generation"),
        chatSettings=yaml_chat_settings(tpl),
        numRetries=tpl["num_retries"],
    )

    # Participants see a uniform name; the mediator is traceable by its nickname via
    # the persona id (public) or the experiment name (private), never by the
    # submitter's real name.
    if MODE == "public":
        persona_cls, template_cls = dl.MediatorPersona, dl.AgentMediatorTemplate
        persona_id, display_name = f"mediator-{nickname_of(yaml_path).replace(' ', '-')}", "Mediator"
    else:
        persona_cls, template_cls = dl.AssistantPersona, dl.AgentAssistantTemplate
        persona_id, display_name = ASSISTANT_ID, "Assistant"
    persona_yaml = tpl["persona"]
    model_yaml = tpl["model"]
    return template_cls(
        persona=persona_cls(
            id=persona_id,
            name=display_name,
            defaultProfile=dl.ParticipantProfileBase(
                name=display_name,
                avatar=persona_yaml["avatar"],
                pronouns=persona_yaml["pronouns"],
            ),
            defaultModelSettings=dl.AgentModelSettings(
                apiType=getattr(dl.ApiKeyType, model_yaml["apiType"]),
                modelName=model_yaml["modelName"],
            ),
        ),
        promptMap={chat_stage_id: chat_prompt},
    )
