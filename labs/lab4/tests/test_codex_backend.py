import json
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from runtime import Models
from workflow import run_workflow


class CodexIntegrationTests(unittest.TestCase):
    def test_ui_uses_both_roles_and_actual_lookup(self):
        calls = []

        def respond(_binary, schema, prompt):
            calls.append((schema, prompt))
            if len(calls) == 1:
                request = json.loads(prompt.split("conversation data below.\n", 1)[1])
                fields = request["available_lookups"]["get_procedure"]["parameters"]["properties"]
                self.assertIn("grade-appeal", fields["procedure_id"]["description"])
                return {"result": {"tool": "search_services", "argument": "library"}}
            if len(calls) == 2:
                self.assertIn("03-5026547", prompt)
                return {"result": {"answer": "03-5026547", "next_steps": [], "evidence_ids": ["library"]}}
            self.assertIn("tool_evidence", prompt)
            self.assertIn("Policy Reviewer", prompt)
            return {"verdict": "approve", "reason": "Phone is sourced.", "replacement": None}

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
        with patch("codex_backend.shutil.which", return_value="codex"), patch("codex_backend.invoke_cli", side_effect=respond):
            app.radio(key="model_mode").set_value("codex").run()
            app.chat_input[0].set_value("How do I reach the library by phone?").run()
        self.assertFalse(app.exception)
        _, mode, turn = app.session_state["hit_history_v2"][-1]
        self.assertEqual((mode, turn.status, turn.evidence_ids), ("codex", "approved", ["library"]))
        self.assertEqual(len(calls), 3)

    def test_forbidden_action_or_cli_failure_stays_closed(self):
        with patch("codex_backend.shutil.which", return_value="codex"):
            models = Models.load("codex", {})
        for failure in ({"result": {"tool": "unregistered", "argument": "unsupported"}}, ValueError("private error")):
            with self.subTest(failure=type(failure).__name__), patch("codex_backend.invoke_cli", side_effect=[failure]):
                turn = run_workflow("Tell me about the library.", models, mode="codex")
                self.assertEqual(turn.status, "error")
                self.assertFalse(turn.evidence)
                self.assertNotIn("private error", json.dumps(turn.steps))
