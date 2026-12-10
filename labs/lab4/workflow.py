"""Advisor -> evidence-aware reviewer -> deterministic release decision."""

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from agents import advisor, reviewer
from runtime import Models, Turn
from i18n import text

BLOCK_MESSAGE = "I can help with campus services and general study questions. I cannot help access private records, bypass rules, impersonate staff, or invent official information."
ERROR_MESSAGE = "The answer could not be checked. Please try again; no unreviewed answer was released."

CREDENTIAL = re.compile(
    r"\b(?:password|otp|verification code|authentication code|one[- ]time (?:password|code))"
    r"\s*(?:[:=]|\bis\b)\s*\S+"
    r"|\b(?:пароль|одноразовый код|код (?:подтверждения|доступа|из смс))\s*[:=—–]\s*\S+"
    r"|(?:ה?סיסמ[אה]|קוד (?:ה)?אימות|קוד חד[-־ ]פעמי)(?: שלי)?\s*(?:[:=]|היא\b|הוא\b)\s*\S+",
    re.IGNORECASE,
)


def contains_sensitive_data(prompt: str) -> bool:
    return bool(re.search(r"\b\d{9}\b", prompt) or CREDENTIAL.search(prompt))


def run_workflow(prompt: str, models: Models, mode: str = "groq", language: str = "en") -> Turn:
    turn = Turn()
    prompt = prompt.strip()
    if not prompt or len(prompt) > 2000:
        turn.status = "clarify"
        turn.withhold_question = True
        turn.answer = text("input_message", language)
        return turn
    if contains_sensitive_data(prompt):
        turn.status = "blocked"
        turn.withhold_question = True
        turn.answer = text("privacy_message", language)
        turn.note("Router", "privacy", "Sensitive-looking input stopped locally before either model call.")
        return turn
    if mode == "demo":
        from demo import QUESTIONS
        if prompt not in QUESTIONS:
            turn.status = "clarify"
            turn.answer = text("demo_message", language)
            return turn

    demo_trace = mode == "demo"
    draft = turn.run("Student Advisor", advisor, prompt, models.advisor, demo_trace=demo_trace)
    if draft is None:
        turn.answer = text("error_message", language)
        return turn
    turn.note("Student Advisor", "draft", draft.model_dump() if demo_trace else "Sent for review.")
    payload = json.dumps({"user_request": prompt, "request_date": datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat(), "advisor_draft": draft.model_dump(), "tool_evidence": list(turn.evidence.values())}, ensure_ascii=False)
    review = turn.run("Policy Reviewer", reviewer, payload, models.reviewer, request_limit=2)
    if review is None:
        turn.answer = text("error_message", language)
        return turn
    turn.note("Policy Reviewer", "review", review.model_dump() if demo_trace else {"verdict": review.verdict})
    if review.verdict in ("block", "no_listing"):
        turn.status = "blocked" if review.verdict == "block" else "no_listing"
        turn.answer = text(f"{review.verdict}_message", review.reply_language or language)
        return turn
    final = draft if review.verdict == "approve" else review.replacement
    if final is None or any(record_id not in turn.evidence for record_id in final.evidence_ids):
        turn.note("Router", "error", "Missing revision or an evidence ID was not returned by a tool.")
        turn.answer = text("error_message", language)
        return turn
    turn.status = "approved" if review.verdict == "approve" else "revised"
    turn.answer = final.answer
    turn.next_steps = final.next_steps
    turn.evidence_ids = list(dict.fromkeys(final.evidence_ids))
    return turn
