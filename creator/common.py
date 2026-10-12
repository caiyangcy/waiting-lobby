import yaml

import deliberate_lab as dl


def load_yaml(path: str) -> dict:
    return yaml.safe_load(open(path))


def substitute_tokens(obj, subs: dict):
    if isinstance(obj, str):
        for k, v in subs.items():
            obj = obj.replace(k, v)
        return obj
    if isinstance(obj, list):
        return [substitute_tokens(x, subs) for x in obj]
    if isinstance(obj, dict):
        return {k: substitute_tokens(v, subs) for k, v in obj.items()}
    return obj


def replace_defaults(template: dict, defaults: dict) -> dict:
    merged = dict(defaults)
    for key, value in template.items():
        if isinstance(value, dict) and isinstance(defaults.get(key), dict):
            merged[key] = replace_defaults(value, defaults[key])
        else:
            merged[key] = value
    return merged


def stage_context_items(current_stage_id: str, stage_ids_in_order: list,
                        context: str = "all") -> list:
    idx = stage_ids_in_order.index(current_stage_id)
    if context == "all":
        stages_to_include = stage_ids_in_order[: idx + 1]
    elif context == "before":
        stages_to_include = stage_ids_in_order[:idx]
    elif context == "current":
        stages_to_include = [current_stage_id]
    else:
        raise ValueError(f"Unknown context value {context!r}. Must be 'all', 'before', or 'current'.")
    return [
        dl.StageContextPromptItem(
            type="STAGE_CONTEXT",
            stageId=sid,
            includePrimaryText=True,
            includeInfoText=False,
            includeHelpText=False,
            includeStageDisplay=True,
            includeParticipantAnswers=True,
        )
        for sid in stages_to_include
    ]


def yaml_prompt_items(tpl: dict, stage_id: str, stage_ids_in_order: list) -> list:
    default_context = tpl.get("context")
    items = []
    for prompt_item in sorted(tpl.get("prompt") or [], key=lambda x: x.get("id", 0)):
        kind = prompt_item["type"]
        if kind == "CONTEXT":
            items += stage_context_items(
                stage_id, stage_ids_in_order,
                prompt_item.get("context") or default_context or "all",
            )
        elif kind == "PROFILE_INFO":
            items.append(dl.ProfileInfoPromptItem(type="PROFILE_INFO"))
        elif kind == "PROFILE_CONTEXT":
            items.append(dl.ProfileContextPromptItem(type="PROFILE_CONTEXT"))
        elif kind in ("INITIALIZATION_CONTEXT", "PRELOADED_CONTEXT"):
            items.append(dl.InitializationContextPromptItem(type="INITIALIZATION_CONTEXT"))
        elif kind == "TEXT":
            items.append(dl.TextPromptItem(type="TEXT", text=prompt_item["text"]))
        else:
            # BIASED (Track 2) intentionally unsupported here: these experiments
            # carry no bias variableConfigs, so the variable would never resolve.
            raise ValueError(f"Unknown prompt item type {kind!r} in yaml template")
    return items


def yaml_chat_settings(tpl: dict) -> dl.AgentChatSettings:
    chat_settings = tpl["chat_settings"]
    return dl.AgentChatSettings(
        minMessagesBeforeResponding=chat_settings["min_messages_before_responding"],
        canSelfTriggerCalls=chat_settings["can_self_trigger_calls"],
        initialMessage=chat_settings["initial_message"],
        wordsPerMinute=chat_settings["words_per_minute"],
        concedeStrength=tpl.get("concede_strength") or 0,
    )


def build_generation(tpl: dict, gen_key: str) -> dl.ModelGenerationConfig:
    generation = tpl[gen_key]
    return dl.ModelGenerationConfig(
        temperature=generation["temperature"],
        reasoningLevel=getattr(dl.ReasoningLevel, generation["reasoning_level"]),
        includeReasoning=generation["include_reasoning"],
    )


def build_structured_output(tpl: dict) -> dl.ChatMediatorStructuredOutputConfig:
    config = tpl["structured_output"]
    properties = [
        dl.StructuredOutputSchemaProperty(
            name=name,
            schema=dl.StructuredOutputSchema(
                type=getattr(dl.StructuredOutputDataType, field["type"]),
                description=field["description"],
            ),
        )
        for name, field in config["schema"].items()
    ]
    should_respond = config.get("should_respond_field")
    cls = dl.AgentParticipantStructuredOutputConfig if should_respond else dl.ChatMediatorStructuredOutputConfig
    return cls(
        enabled=config["enabled"],
        type=dl.StructuredOutputType.JSON_SCHEMA,
        appendToPrompt=config["append_to_prompt"],
        **({"shouldRespondField": should_respond} if should_respond else {}),
        messageField=config["message_field"],
        explanationField=config["explanation_field"],
        readyToEndField=config["ready_to_end_field"],
        schema=dl.StructuredOutputSchema(
            type=dl.StructuredOutputDataType.OBJECT,
            properties=properties,
        ),
    )
