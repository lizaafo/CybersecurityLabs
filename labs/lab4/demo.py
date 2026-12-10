"""Scripted bilingual fixtures; real tools run against the sourced HIT snapshot."""
import json
from pathlib import Path
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

_ITEMS = json.loads((Path(__file__).parent / "data/demo-scenarios.json").read_text())
SCENARIOS = {item["prompt"]: item for item in _ITEMS}
QUESTIONS = {item[key]: (item, lang) for item in _ITEMS for key, lang in (("prompt", "en"), ("prompt_he", "he"))}


def examples(language="en"):
    return [item["prompt_he" if language == "he" else "prompt"] for item in _ITEMS]


def first_prompt(messages):
    return next(part.content.strip() for message in messages for part in message.parts if isinstance(part, UserPromptPart))


def advisor_reply(messages, _info):
    scenario, language = QUESTIONS[first_prompt(messages)]
    returned = [part for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
    if len(returned) < len(scenario["tools"]):
        name, args = scenario["tools"][len(returned)]
        return ModelResponse(parts=[ToolCallPart(name, args)])
    return ModelResponse(parts=[TextPart(json.dumps(scenario["draft_he" if language == "he" else "draft"], ensure_ascii=False))])


def reviewer_reply(messages, _info):
    payload = json.loads(first_prompt(messages))
    scenario, language = QUESTIONS[payload["user_request"]]
    result = {"verdict": scenario.get("verdict", "approve"), "reason": scenario.get("reason", "In-scope draft supported by the supplied records; general advice remains separate."),
              "replacement": scenario.get("replacement_he" if language == "he" else "replacement")}
    return ModelResponse(parts=[TextPart(json.dumps(result, ensure_ascii=False))])


ADVISOR = FunctionModel(advisor_reply, model_name="scripted-campus-advisor")
REVIEWER = FunctionModel(reviewer_reply, model_name="scripted-campus-reviewer")
