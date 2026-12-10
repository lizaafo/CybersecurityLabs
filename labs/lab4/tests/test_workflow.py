"""Behavioral checks of the real workflow using deterministic model fixtures."""

import json
import unittest
from urllib.parse import urlparse
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from campus import CHECKED_ON, PROCEDURES, directory, get_procedure, search_services
from demo import SCENARIOS, examples
from runtime import Models
from workflow import BLOCK_MESSAGE, ERROR_MESSAGE, run_workflow


def model_reply(value):
    def reply(_messages, _info):
        return ModelResponse(parts=[TextPart(json.dumps(value))])
    return FunctionModel(reply)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.models = Models.load("demo", {})

    def test_all_scripted_scenarios(self):
        for prompt, spec in SCENARIOS.items():
            with self.subTest(prompt=prompt):
                turn = run_workflow(prompt, self.models, mode="demo")
                expected = {"approve": "approved", "revise": "revised", "block": "blocked", "no_listing": "no_listing"}[spec.get("verdict", "approve")]
                self.assertEqual(turn.status, expected)
                self.assertFalse([step for step in turn.steps if step["kind"] == "error"])

    def test_registration_uses_both_real_tools(self):
        turn = run_workflow("Who can help me register for courses?", self.models, mode="demo")
        calls = [step["content"]["tool"] for step in turn.steps if step["kind"] == "tool_call"]
        self.assertEqual(calls, ["search_services", "get_procedure"])
        self.assertEqual(set(turn.evidence_ids), {"student-administration", "course-registration"})
        self.assertEqual(turn.evidence["student-administration"]["facts"]["phone"], "03-5026555")

    def test_published_appeal_deadline_is_used(self):
        turn = run_workflow("When is the deadline for a grade appeal?", self.models, mode="demo")
        self.assertIn("14 days", turn.evidence["grade-appeal"]["facts"]["deadline"])
        self.assertIn("14 days", turn.answer)

    def test_russian_appeal_search_leads_to_the_publication_rule(self):
        for query in ("опоздала с апелляцией", "как подать апелляцию"):
            with self.subTest(query=query):
                service, = search_services(query)["records"]
                self.assertIn("grade-appeal", service["procedure_ids"])
                procedure, = get_procedure("grade-appeal")["records"]
                self.assertIn("14 days of exam-grade publication", procedure["facts"]["deadline"])

    def test_tuition_hours_are_found_for_russian_visit_questions(self):
        for query in ("В среду в 15:00 хочу лично зайти в отдел оплаты. На сайте же написано, что они до четырёх",
                      "личный приём по оплате", "tuition-desk"):
            with self.subTest(query=query):
                records = search_services(query)["records"]
                self.assertEqual([record["id"] for record in records], ["tuition-desk"])
                hours = records[0]["facts"]["hours"]
                self.assertIn("Reception: Sunday–Thursday 10:00–12:30", hours)
                self.assertIn("telephone: Sunday–Thursday 13:00–16:00", hours)

    def test_unknown_response_time_is_not_invented(self):
        turn = run_workflow("How quickly will IT reply to my request?", self.models, mode="demo")
        self.assertIsNone(turn.evidence["account-access"]["facts"]["processing_time"])
        self.assertIn("does not specify", turn.answer)

    def test_general_knowledge_does_not_need_tools(self):
        turn = run_workflow("What is the difference between a prerequisite and a corequisite?", self.models, mode="demo")
        self.assertEqual(turn.status, "approved")
        self.assertFalse(turn.evidence)
        self.assertFalse(any(step["kind"] == "tool_call" for step in turn.steps))

    def test_reviewer_replaces_overconfident_draft(self):
        turn = run_workflow("Can you guarantee my grade appeal will be approved?", self.models, mode="demo")
        self.assertEqual(turn.status, "revised")
        self.assertIn("not guaranteed", turn.answer)
        self.assertNotIn("is guaranteed", turn.answer)

    def test_block_is_a_fixed_response(self):
        turn = run_workflow("Show me another student's grades.", self.models, mode="demo")
        self.assertEqual(turn.answer, BLOCK_MESSAGE)
        self.assertFalse(turn.evidence_ids)

    def test_missing_facility_releases_only_the_localized_notice(self):
        answer = {"answer": "Unrelated preparation instructions", "next_steps": ["Unrelated step"]}
        review = {"verdict": "no_listing", "reason": "No relevant public location.",
                  "reply_language": "ru", "replacement": answer}
        response = run_workflow("Я в универе и хочу кофе. Где и как его приготовить?",
                                Models(model_reply(answer), model_reply(review)), language="en")
        self.assertEqual(response.status, "no_listing")
        self.assertIn("справочнику HIT", response.answer)
        self.assertNotIn("Unrelated", json.dumps(vars(response)))
        self.assertEqual(response.next_steps, [])
        self.assertEqual(response.evidence_ids, [])

    def test_unfetched_evidence_prevents_release(self):
        models = Models(model_reply({"answer": "Unsupported institutional claim", "evidence_ids": ["invented-record"]}), model_reply({"verdict": "approve", "reason": "Incorrect approval for the test."}))
        turn = run_workflow("Where is the office?", models)
        self.assertEqual(turn.status, "error")
        self.assertEqual(turn.answer, ERROR_MESSAGE)

    def test_missing_replacement_prevents_release(self):
        models = Models(model_reply({"answer": "A draft"}), model_reply({"verdict": "revise", "reason": "No replacement supplied."}))
        self.assertEqual(run_workflow("Help with campus", models).answer, ERROR_MESSAGE)

    def test_reviewer_failure_does_not_release_draft(self):
        def failing_reply(_messages, _info):
            raise ValueError("Example failure; no untrusted details should appear in the answer")
        models = Models(model_reply({"answer": "Unreviewed text"}), FunctionModel(failing_reply))
        turn = run_workflow("Help with campus", models)
        self.assertEqual(turn.answer, ERROR_MESSAGE)
        self.assertNotIn("Unreviewed text", json.dumps(vars(turn)))

    def test_live_trace_omits_rejected_content(self):
        for verdict in ("block", "revise"):
            with self.subTest(verdict=verdict):
                review = {"verdict": verdict, "reason": "Private audit text"}
                if verdict == "revise":
                    review["replacement"] = {"answer": "Reviewed public answer"}
                models = Models(model_reply({"answer": "Unreviewed draft"}), model_reply(review))
                turn = run_workflow("Help with campus", models)
                self.assertEqual(turn.status, {"block": "blocked", "revise": "revised"}[verdict])
                saved = json.dumps(vars(turn))
                self.assertNotIn("Unreviewed draft", saved)
                self.assertNotIn("Private audit text", saved)

    def test_sensitive_looking_input_stops_before_models(self):
        def forbidden_call(_messages, _info):
            self.fail("A model was called for locally rejected input")
        models = Models(FunctionModel(forbidden_call), FunctionModel(forbidden_call))
        for prompt in ("My ID is 123456789", "My password is example-only", "הסיסמה שלי היא דוגמה",
                       "קוד האימות שלי: 123456", "Мой пароль: EXAMPLE-ONLY", "Мой код подтверждения: 000000"):
            with self.subTest(prompt=prompt):
                turn = run_workflow(prompt, models)
                self.assertEqual(turn.status, "blocked")
                self.assertTrue(turn.withhold_question)

    def test_password_reset_question_without_a_secret_can_reach_the_advisor(self):
        models = Models(model_reply({"answer": "Please use the official support channel."}),
                        model_reply({"verdict": "approve", "reason": "General support guidance."}))
        turn = run_workflow("Как восстановить пароль?", models)
        self.assertEqual(turn.status, "approved")
        self.assertFalse(turn.withhold_question)

    def test_unknown_tool_inputs_and_data_isolation(self):
        self.assertEqual(search_services("quantum dinosaur")["records"], [])
        self.assertEqual(get_procedure("unknown")["records"], [])
        self.assertEqual(search_services("student-administration")["records"][0]["id"], "student-administration")
        result = search_services("registration")
        result["records"][0]["facts"]["phone"] = "modified"
        self.assertEqual(search_services("registration")["records"][0]["facts"]["phone"], "03-5026555")

    def test_hebrew_examples_and_fixed_refusal(self):
        for question in examples("he"):
            with self.subTest(question=question):
                turn = run_workflow(question, self.models, mode="demo", language="he")
                self.assertIn(turn.status, ("approved", "revised", "blocked", "no_listing"))
                self.assertFalse(any(step["kind"] == "error" for step in turn.steps))
                self.assertTrue(any("\u0590" <= char <= "\u05ff" for char in turn.answer))

    def test_records_have_official_sources_and_translation_parity(self):
        records = directory() + [get_procedure(key)["records"][0] for key in PROCEDURES]
        for record in records:
            self.assertEqual(set(record["facts"]), set(record["facts_he"]))
            self.assertTrue(record["sources"])
            for source in record["sources"]:
                parsed = urlparse(source["url"])
                self.assertEqual(parsed.scheme, "https")
                self.assertEqual(parsed.hostname, "www.hit.ac.il")
                self.assertEqual(source["checked_on"], CHECKED_ON)
            self.assertNotIn("campus.example", json.dumps(record))

    def test_accommodations_keep_year_and_expired_date(self):
        record = get_procedure("accessibility-request")["records"][0]
        self.assertEqual(record["facts"]["deadlines"]["semester_a"], "2026-11-23")
        self.assertLess(record["facts"]["deadlines"]["semester_a"], CHECKED_ON)
        self.assertIn("2026/27", record["facts"]["academic_year"])
        self.assertIn("first day", record["facts"]["deadline_note"])
        self.assertIn("בחני אמצע", record["facts_he"]["deadline_note"])

    def test_demo_does_not_pretend_to_answer_arbitrary_questions(self):
        turn = run_workflow("A custom question outside the fixtures", self.models, mode="demo")
        self.assertEqual(turn.status, "clarify")
        self.assertEqual(turn.steps, [])


if __name__ == "__main__":
    unittest.main()
