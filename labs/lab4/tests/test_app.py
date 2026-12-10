import json
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from demo import examples
from i18n import text

APP = Path(__file__).resolve().parents[1] / "app.py"


class InterfaceTests(unittest.TestCase):
    def test_bilingual_question_sources_and_search(self):
        app = AppTest.from_file(str(APP)).run()
        self.assertEqual(app.title[0].value, text("hero", "en"))
        app.radio(key="model_mode").set_value("demo").run()
        app.button[0].click().run()
        self.assertEqual(app.session_state["hit_history_v2"][0][2].status, "approved")
        self.assertTrue(any("03-5026555" in item.proto.body for item in app.get("html")))

        app.selectbox(key="ui_language").set_value("he").run()
        self.assertEqual(app.title[0].value, text("hero", "he"))
        self.assertTrue(any("direction:rtl" in item.proto.body for item in app.get("html")))
        app.selectbox(key="example_he").set_value(examples("he")[4]).run()
        app.button[0].click().run()
        self.assertIn("בחני אמצע", app.session_state["hit_history_v2"][-1][2].answer)
        self.assertTrue(any(w.value == text("past", "he") for w in app.warning))
        self.assertTrue(any("learning-disabilities/" in item.proto.body for item in app.get("html")))
        app.text_input[0].set_value("ספרייה").run()
        self.assertTrue(any("library@hit.ac.il" in item.proto.body for item in app.get("html")))
        self.assertFalse(app.exception)

    def test_private_question_absent_from_chat_and_download(self):
        app = AppTest.from_file(str(APP)).run()
        app.radio(key="model_mode").set_value("demo").run()
        sample = "example-private-value"
        with patch.object(st, "download_button", wraps=st.download_button) as download:
            app.chat_input[0].set_value(f"My password is {sample}").run()
        self.assertFalse(app.exception)
        self.assertNotIn(sample, str(app.chat_message))
        data = download.call_args.args[1]
        self.assertNotIn(sample, data)
        entry = json.loads(data)[0]
        self.assertIsNone(entry["question"])
        self.assertEqual(entry["status"], "blocked")
