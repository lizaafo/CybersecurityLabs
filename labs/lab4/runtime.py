"""Bounded model calls, configuration, and an educational trace without hidden reasoning."""

from dataclasses import dataclass, field
from pathlib import Path
import json
import os

from dotenv import dotenv_values
from groq import APIError
from httpx import HTTPError
from pydantic_ai import capture_run_messages
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.messages import ToolCallPart, ToolReturnPart
from pydantic_ai.models.groq import GroqModel, GroqModelSettings
from pydantic_ai.providers.groq import GroqProvider
from pydantic_ai.usage import UsageLimits

ROOT = Path(__file__).resolve().parent


def settings():
    config = {**dotenv_values(ROOT / ".env"), **dotenv_values(ROOT / ".env.local")}
    for name in ("LAB_MODE", "GROQ_API_KEY", "GROQ_ADVISOR_API_KEY", "GROQ_REVIEWER_API_KEY", "GROQ_ADVISOR_MODEL", "GROQ_REVIEWER_MODEL"):
        if name in os.environ:
            config[name] = os.environ[name]
    return config


@dataclass(frozen=True)
class Models:
    advisor: object
    reviewer: object

    @classmethod
    def load(cls, mode, config):
        if mode == "demo":
            from demo import ADVISOR, REVIEWER
            return cls(ADVISOR, REVIEWER)
        if mode == "codex":
            from codex_backend import codex_model
            return cls(codex_model("advisor"), codex_model("reviewer"))
        if mode != "groq":
            raise ValueError("Choose Demo, ChatGPT / Codex or Groq.")
        return cls(groq_model(config, "ADVISOR"), groq_model(config, "REVIEWER"))


def groq_model(config, role):
    key = config.get(f"GROQ_{role}_API_KEY") or config.get("GROQ_API_KEY")
    if not key or key in ("xxx-xxx", "YOUR_KEY_HERE"):
        raise ValueError("Add your Groq key to .env.local, then choose Groq again.")
    name = config.get(f"GROQ_{role}_MODEL")
    if not name:
        raise ValueError(f"Set GROQ_{role}_MODEL in .env.local.")
    return GroqModel(name, provider=GroqProvider(api_key=key), settings=GroqModelSettings(
        timeout=30, max_tokens=1800,
        extra_body={"include_reasoning": False, "reasoning_effort": "low"} if name.startswith("openai/gpt-oss-") else {},
    ))


@dataclass
class Turn:
    steps: list[dict] = field(default_factory=list)
    evidence: dict[str, dict] = field(default_factory=dict)
    answer: str = ""
    next_steps: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    status: str = "error"
    withhold_question: bool = False

    def note(self, actor, kind, content):
        self.steps.append({"actor": actor, "kind": kind, "content": content})

    def run(self, actor, agent, prompt, model, request_limit=4, *, demo_trace=False):
        output = None
        with capture_run_messages() as messages:
            try:
                output = agent.run_sync(prompt, model=model, usage_limits=UsageLimits(request_limit=request_limit)).output
            except (AgentRunError, APIError, HTTPError, TimeoutError, ValueError) as exc:
                self.note(actor, "error", f"Model request failed ({type(exc).__name__}).")
        for message in messages:
            for part in message.parts:
                if not isinstance(part, (ToolCallPart, ToolReturnPart)) or part.tool_name not in {"search_services", "get_procedure"}:
                    continue
                if isinstance(part, ToolCallPart):
                    details = {"tool": part.tool_name}
                    if demo_trace:
                        details["arguments"] = part.args_as_dict(raise_if_invalid=False)
                    self.note(actor, "tool_call", details)
                else:
                    content = part.content
                    self.note(actor, "tool_result", {"tool": part.tool_name, "result": content})
                    if isinstance(content, str):
                        try:
                            content = json.loads(content)
                        except (ValueError, TypeError):
                            content = {}
                    if isinstance(content, dict):
                        for record in content.get("records", []):
                            if isinstance(record, dict) and isinstance(record.get("id"), str):
                                self.evidence[record["id"]] = record
        return output
