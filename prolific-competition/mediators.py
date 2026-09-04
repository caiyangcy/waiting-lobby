from pathlib import Path

import deliberate_lab as dl

from config import MEDIATOR_DEFAULT_FILE, MEDIATOR_POOL_DIR, STAGE_R1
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


# fixed (r1, r2) mediator pairings for the prolific run — no random pick
# MEDIATOR_PAIRS_FIXED = [
#     ("Constructive_Mediator - Yanwei Liu.yaml", "mediator - Do Won Kim.yaml"),
#     ("mediator - rolly.yaml", "t4rsk1 - Blake Vente.yaml"),
# ]

MEDIATOR_PAIRS_FIXED = [
    ("Constructive_Mediator - Yanwei Liu.yaml", "t4rsk1 - Blake Vente.yaml"),
]

def pick_mediator_pairs() -> tuple:
    pairs = []
    for name_a, name_b in MEDIATOR_PAIRS_FIXED:
        a, b = Path(MEDIATOR_POOL_DIR) / name_a, Path(MEDIATOR_POOL_DIR) / name_b
        for p in (a, b):
            if not p.exists():
                raise FileNotFoundError(p)
        pairs.append((a, b))
    pool = sorted({m for pair in pairs for m in pair})
    return pool, pairs


def build_mediator(round_stage_id: str, yaml_path, topic: dict, stage_ids_in_order: list) -> dl.AgentMediatorTemplate:
    round_label = "1" if round_stage_id == STAGE_R1 else "2"
    tpl = replace_defaults(load_yaml(yaml_path), load_yaml(MEDIATOR_DEFAULT_FILE))
    tpl = substitute_tokens(tpl, {
        "{topic_name}": f"Debate Topic: {topic['topic']}",
        "{topic_statement}": f"Debate Statement: {topic['decision_prompt']}",
    })

    init_prompt = tpl.get("initialization_context_prompt")
    chat_prompt = dl.ChatPromptConfig(
        id=round_stage_id,
        type=dl.ChatStageType.chat,
        includeScaffoldingInPrompt=tpl["include_scaffolding_in_prompt"],
        prompt=yaml_prompt_items(tpl, round_stage_id, stage_ids_in_order),
        initializationContextPrompt=(
            yaml_prompt_items({**tpl, "prompt": init_prompt}, round_stage_id, stage_ids_in_order)
            if init_prompt else None
        ),
        shouldRespondPrompt=yaml_prompt_items(
            {**tpl, "prompt": tpl.get("should_respond_prompt"), "context": tpl.get("should_respond_context")},
            round_stage_id, stage_ids_in_order,
        ),
        minParticipantMessagesBeforeResponding=tpl["min_participant_messages_before_responding"],
        concedeStrength=None,
        structuredOutputConfig=build_structured_output(tpl),
        generationConfig=build_generation(tpl, "generation"),
        chatSettings=yaml_chat_settings(tpl),
        numRetries=tpl["num_retries"],
    )

    # Participants see a uniform per-round name; the submitter is traceable via
    # the persona id and the run's CSV/log, never the chat display.
    person = person_of(yaml_path)
    display_name = f"Mediator (Round {round_label})"
    persona_yaml = tpl["persona"]
    model_yaml = tpl["model"]
    return dl.AgentMediatorTemplate(
        persona=dl.MediatorPersona(
            id=f"mediator-r{round_label}-{person.replace(' ', '-')}",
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
        promptMap={round_stage_id: chat_prompt},
    )
