"""Use the signed-in Codex CLI as the language model for both Campus Compass agents."""

import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import BaseModel
from pydantic_ai.messages import ModelResponse, RetryPromptPart, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from agents import Draft, Review


class Lookup(BaseModel):
    tool: Literal["search_services", "get_procedure"]
    argument: str


class AdvisorStep(BaseModel):
    result: Lookup | Draft


def cli_schema(model):
    """OpenAI structured output requires every object property to be required."""
    def strict(node):
        if isinstance(node, list):
            for item in node:
                strict(item)
        elif isinstance(node, dict):
            node.pop("default", None)
            if "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for item in node.values():
                strict(item)

    schema = model.model_json_schema()
    strict(schema)
    return schema


def invoke_cli(binary, schema, prompt):
    # The CLI manages its own ChatGPT login. Do not pass application API keys.
    env = {key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR", "LANG", "USER", "SYSTEMROOT", "LOCALAPPDATA", "APPDATA") if key in os.environ}
    with TemporaryDirectory(prefix="campus-compass-") as folder:
        schema_path = Path(folder, "schema.json")
        answer_path = Path(folder, "answer.json")
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        command = [
            binary, "--no-daemon", "exec", "--ephemeral", "--ignore-user-config",
            "--sandbox", "read-only", "--skip-git-repo-check",
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "-c", 'forced_login_method="chatgpt"', "-c", 'model_reasoning_effort="low"',
            "-c", "project_doc_max_bytes=0", "-c", "mcp_servers={}",
            "--disable", "shell_tool", "--disable", "apps", "--disable", "plugins",
            "--disable", "multi_agent", "--disable", "computer_use", "--disable", "browser_use",
            "--disable", "hooks", "--disable", "image_generation", "--disable", "memories",
            "--output-schema", str(schema_path), "--output-last-message", str(answer_path), "-",
        ]
        try:
            subprocess.run(command, cwd=folder, env=env, input=prompt, text=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90, check=True)
            return json.loads(answer_path.read_text(encoding="utf-8"))
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            raise ValueError("Codex CLI did not return a valid answer.") from exc


def codex_model(role):
    binary = shutil.which("codex")
    if not binary:
        desktop = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
        if not desktop.is_file():
            raise ValueError("Codex CLI is missing.")
        binary = str(desktop)
    schema = cli_schema(AdvisorStep if role == "advisor" else Review)

    def reply(messages, info):
        conversation = []
        for message in messages:
            for part in message.parts:
                if isinstance(part, UserPromptPart):
                    conversation.append({"request": part.content})
                elif isinstance(part, ToolCallPart):
                    conversation.append({"lookup": part.tool_name, "arguments": part.args_as_dict()})
                elif isinstance(part, ToolReturnPart):
                    conversation.append({"lookup_result": part.content})
                elif isinstance(part, RetryPromptPart):
                    conversation.append({"validation_feedback": part.model_response()})
        protocol = "Return the review decision."
        if role == "advisor":
            protocol = ("Return result as either a local lookup request (tool and argument) or the completed draft. "
                        "The application runs the requested lookup and sends back its result. "
                        "Use those results before requesting another lookup.")
        prompt = (f"{info.instructions}\n\n{protocol} Use the supplied output schema. "
                  "Work exclusively from the conversation data below.\n" +
                  json.dumps({"available_lookups": {
                                  tool.name: {"description": tool.description, "parameters": tool.parameters_json_schema}
                                  for tool in info.function_tools
                              },
                              "conversation": conversation}, ensure_ascii=False))
        value = invoke_cli(binary, schema, prompt)
        if role == "advisor":
            result = AdvisorStep.model_validate(value).result
            if isinstance(result, Lookup):
                argument = "query" if result.tool == "search_services" else "procedure_id"
                return ModelResponse(parts=[ToolCallPart(result.tool, {argument: result.argument})])
        else:
            result = Review.model_validate(value)
        return ModelResponse(parts=[TextPart(result.model_dump_json())])

    return FunctionModel(reply, model_name=f"chatgpt-codex-{role}")
