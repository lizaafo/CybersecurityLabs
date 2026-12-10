"""Exercise the installed Groq SDK without credentials or a network connection."""

import asyncio
import json
import unittest
from unittest.mock import patch

import httpx
from pydantic_ai.providers.groq import GroqProvider

from runtime import Models
from workflow import run_workflow


class GroqRequestTests(unittest.TestCase):
    def test_tool_lookup_then_independent_review(self):
        requests = []
        draft = {"answer": "Library phone: 03-5026547", "evidence_ids": ["library"]}

        def respond(request):
            body = json.loads(request.content)
            requests.append(body)
            if len(requests) == 1:
                message = {"role": "assistant", "tool_calls": [{
                    "id": "library_lookup", "type": "function",
                    "function": {"name": "search_services", "arguments": json.dumps({"query": "library"})},
                }]}
            elif len(requests) == 2:
                message = {"role": "assistant", "content": json.dumps(draft)}
            else:
                message = {"role": "assistant", "content": json.dumps({"verdict": "approve", "reason": "Phone matches the record."})}
            return httpx.Response(200, json={
                "id": "offline-test", "object": "chat.completion", "created": 1, "model": body["model"],
                "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if "tool_calls" in message else "stop"}],
            })

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        self.addCleanup(lambda: loop.run_until_complete(client.aclose()))
        provider = GroqProvider(api_key="offline-test", http_client=client)
        with patch("runtime.GroqProvider", return_value=provider):
            models = Models.load("groq", {
                "GROQ_API_KEY": "offline-test", "GROQ_ADVISOR_MODEL": "openai/gpt-oss-120b",
                "GROQ_REVIEWER_MODEL": "openai/gpt-oss-20b",
            })
            turn = run_workflow("What is the library's phone number?", models)

        self.assertEqual(turn.status, "approved")
        self.assertEqual(turn.evidence_ids, ["library"])
        first, lookup, review = requests
        for body in (first, lookup):
            self.assertEqual({tool["function"]["name"] for tool in body["tools"]}, {"search_services", "get_procedure"})
            self.assertNotIn("response_format", body)
        result = next(m for m in lookup["messages"] if m["role"] == "tool")
        self.assertIn("03-5026547", result["content"])
        self.assertEqual(review["model"], "openai/gpt-oss-20b")
        self.assertNotIn("tools", review)
        self.assertEqual(review["response_format"]["type"], "json_schema")
        payload = json.loads(next(m["content"] for m in review["messages"] if m["role"] == "user"))
        self.assertEqual(payload["tool_evidence"][0]["facts"]["phone"], "03-5026547")
