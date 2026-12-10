"""Bilingual university support with HIT-inspired typography and sourced records."""

from datetime import date, datetime
from html import escape
import json
from zoneinfo import ZoneInfo
import streamlit as st

from campus import CHECKED_ON, SOURCES, SERVICES, directory, localized, search_services
from demo import examples
from i18n import field_label, text
from runtime import Models, settings
from workflow import contains_sensitive_data, run_workflow

st.set_page_config(page_title="Campus Compass · HIT student information", page_icon="🧭", layout="wide")

STYLE = """
<style>
:root {--hit-ink:#032f32;--hit-teal:#00857e;--hit-turquoise:#00b3aa;--hit-gold:#f2a900;}
html,body,.stApp {font-family:Arial,'Noto Sans Hebrew',sans-serif;color:var(--hit-ink);}
.stApp {background:#fff;}
[data-testid="stHeader"] {background:rgba(255,255,255,.96);}
[data-testid="stSidebar"] {background:#f2f7f6;border-inline-end:1px solid #dce7e5;}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {gap:.75rem;}
[data-testid="stSidebar"] hr {margin:.6rem 0;}
.block-container {max-width:1240px;padding-top:4.5rem;}
h1,h2,h3 {font-family:Arial,'Noto Sans Hebrew',sans-serif!important;color:var(--hit-ink)!important;letter-spacing:-.035em;}
h1 {font-size:3.5rem!important;font-weight:800!important;line-height:1.08!important;max-width:820px;margin:.6rem 0 1rem!important;}
h2,h3 {font-weight:700!important;}
.wordmark {font-size:1.8rem;font-weight:800;line-height:1.05;color:var(--hit-teal);margin:8px 0 12px;}
.brand-description {font-size:.95rem;color:#426265;line-height:1.45;}
.eyebrow {font-size:.875rem;letter-spacing:.11em;color:var(--hit-teal);font-weight:700;border-inline-start:4px solid var(--hit-gold);padding-inline-start:12px;}
.hero-copy {font-size:1.15rem;line-height:1.6;color:#486467;max-width:730px;margin:8px 0 20px;}
.notice {background:#eef8f7;border-inline-start:4px solid var(--hit-teal);padding:12px 16px;font-size:.875rem;line-height:1.6;}
.service-card {border:1px solid #dce7e5;border-top:4px solid var(--hit-teal);background:#fff;padding:22px;margin-bottom:18px;}
.service-card h3 {font-size:1.3rem!important;letter-spacing:-.02em;margin:8px 0 15px;}
.card-tag {font-size:.875rem;color:#42676a;}
.fact-row {margin:10px 0;font-size:1rem;line-height:1.55;}
.fact-row strong {font-size:.875rem;color:#526b6d;display:block;margin-bottom:2px;}
.fact-row a,.source-link {color:#006a65!important;text-decoration:underline;text-underline-offset:3px;}
.fact-row,.source-line {overflow-wrap:anywhere;}
.source-line {border-top:1px solid #e1ece9;margin-top:18px;padding-top:12px;font-size:.875rem;line-height:1.7;}
.source-line a {display:block;color:#006a65!important;}
.stButton button {border-radius:999px;background:var(--hit-gold);color:#213337;border:0;font-weight:700;min-height:44px;}
.stButton button p {color:#213337;}
.stButton button:hover {background:#df9c00;color:#213337;}
[data-testid="stChatMessage"] {background:#f6f9f8;border:1px solid #e0eae8;border-radius:0;}
[data-testid="stCaptionContainer"] {font-size:.875rem;}
pre,code,[data-testid="stJson"] {direction:ltr;text-align:left;}
[data-testid="stMarkdownContainer"] p {unicode-bidi:plaintext;}
.chat-text {white-space:pre-wrap;overflow-wrap:anywhere;text-align:start;}
.trace-path {display:flex;flex-wrap:wrap;gap:.45rem .25rem;align-items:center;list-style:none;padding:0!important;margin:.35rem 0 1rem;}
.trace-path li {display:inline-flex;align-items:center;margin:0;padding:0;}
.trace-path li+li::before {content:"";width:.45rem;height:.45rem;border-block-start:1.5px solid #63827e;border-inline-end:1.5px solid #63827e;transform:rotate(45deg);margin-inline:.2rem .6rem;}
.trace-path[dir="rtl"] li+li::before {transform:rotate(-45deg);}
.trace-path span {padding:.28rem .65rem;border:1px solid #cbdedb;border-radius:.4rem;background:white;color:#204844;font-size:.875rem;}
.trace-path li:last-child span {background:#e4f4ee;border-color:#8cc4b2;font-weight:700;}
.trace-path[data-outcome="blocked"] li:last-child span,.trace-path[data-outcome="error"] li:last-child span {background:#faebe7;border-color:#ce9f92;color:#702f22;}
.trace-path[data-outcome="no_listing"] li:last-child span,.trace-path[data-outcome="clarify"] li:last-child span {background:#fff5d8;border-color:#d4b366;color:#614900;}
@media(max-width:700px) {h1 {font-size:2.3rem!important;}.block-container {padding-top:4rem;}.service-card {padding:16px;}}
</style>
"""


def source_html(record, language):
    parts = []
    for source in record.get("sources", []):
        title = source["title_he"] if language == "he" else source["title"]
        parts.append(f'<a href="{escape(source["url"], quote=True)}" target="_blank" rel="noopener noreferrer">{escape(title)}</a>')
    return f'<div class="source-line">{escape(text("source", language))} · {escape(text("checked", language))}: <bdi>{CHECKED_ON}</bdi>{"".join(parts)}</div>'


def value_html(value, language):
    if value is None:
        return f'<span style="color:#63787a">{escape(text("unknown", language))}</span>'
    if isinstance(value, list):
        return "<br>".join(f"<bdi>{escape(str(item))}</bdi>" for item in value)
    if isinstance(value, str) and value.startswith("https://"):
        return f'<a href="{escape(value, quote=True)}" target="_blank" rel="noopener noreferrer"><bdi>{escape(value)}</bdi></a>'
    return f'<bdi>{escape(str(value))}</bdi>'


def service_card(record, language):
    row = localized(record, language)
    facts = "".join(f'<div class="fact-row"><strong>{escape(field_label(key, language))}</strong>{value_html(value, language)}</div>' for key, value in row["facts"].items() if key != "handles")
    st.html(f'<article class="service-card"><span class="card-tag">{escape(text("source", language))}</span><h3>{escape(row["name"])}</h3><p>{escape(row["facts"]["handles"])}</p>{facts}{source_html(row, language)}</article>')


def show_procedure(record, language):
    row = localized(record, language)
    st.markdown(f'**{row["name"]}**')
    today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
    for key, value in row["facts"].items():
        if key == "owner" and value in SERVICES:
            value = localized(SERVICES[value], language)["name"]
        st.markdown(f'**{field_label(key, language)}**')
        if isinstance(value, dict):
            for semester, deadline in value.items():
                st.write(f'{field_label(semester, language)}: {deadline}')
                if date.fromisoformat(deadline) < today:
                    st.warning(text("past", language))
        elif isinstance(value, list):
            for step in value:
                st.write(step)
        else:
            st.write(text("unknown", language) if value is None else value)
    guidance = row.get("guidance", {}).get("prepare", [])
    if guidance:
        st.caption(text("general_advice", language))
        for item in guidance:
            st.write(item)
    st.html(source_html(row, language))


def show_trace_map(turn, language):
    labels = ["map_question"]
    actors = {step["actor"] for step in turn.steps}
    if "Student Advisor" in actors:
        labels.append("map_advisor")
    # Older live sessions retained lookup results but omitted the call events.
    lookup_event = "tool_call" if any(step["kind"] == "tool_call" for step in turn.steps) else "tool_result"
    tool_labels = {"search_services": "map_search", "get_procedure": "map_procedure"}
    for step in turn.steps:
        if step["kind"] == lookup_event and isinstance(step["content"], dict):
            tool = step["content"].get("tool")
            if tool in tool_labels:
                labels.append(tool_labels[tool])
    if "Policy Reviewer" in actors:
        labels.append("map_reviewer")
    for step in turn.steps:
        if step["actor"] == "Router" and step["kind"] in ("privacy", "error"):
            labels.append("map_privacy" if step["kind"] == "privacy" else "map_release")

    labels.append({"approved": "map_approved", "blocked": "map_blocked"}.get(turn.status, turn.status))
    items = "".join(f"<li><span>{escape(text(label, language))}</span></li>" for label in labels)
    title = escape(text("map_title", language))
    direction = "rtl" if language == "he" else "ltr"
    st.html(f'<strong>{title}</strong><ol class="trace-path" dir="{direction}" aria-label="{title}" '
            f'data-outcome="{escape(turn.status, quote=True)}">{items}</ol>')


def show_turn(question, mode, turn, language):
    with st.chat_message("user"):
        st.html(f'<div class="chat-text" dir="auto">{escape(question or text("withheld", language))}</div>')
    with st.chat_message("assistant", avatar="🧭"):
        st.caption(f'{text(turn.status, language)} · {text("scripted" if mode == "demo" else mode, language)}')
        st.html(f'<div class="chat-text" dir="auto">{escape(turn.answer)}</div>')
        if turn.next_steps:
            st.markdown(f'**{text("next_steps", language)}**')
            for index, step in enumerate(turn.next_steps, 1):
                st.html(f'<div class="chat-text" dir="auto">{index}. {escape(step)}</div>')
        if turn.evidence_ids:
            with st.expander(text("evidence", language)):
                st.caption(text("evidence_note", language))
                for record_id in turn.evidence_ids:
                    record = turn.evidence[record_id]
                    if record["kind"] == "service":
                        service_card(record, language)
                    else:
                        show_procedure(record, language)
        with st.expander(text("trace", language)):
            show_trace_map(turn, language)
            st.caption(text("trace_note" if mode == "demo" else "live_trace_note", language))
            for step in turn.steps:
                st.markdown(f'**{step["actor"]}** · {step["kind"].replace("_", " ")}')
                if isinstance(step["content"], dict):
                    st.json(step["content"], expanded=False)
                else:
                    st.write(step["content"])


def main():
    config = settings()
    language = st.session_state.get("ui_language", "en")
    st.html(STYLE)
    with st.sidebar:
        st.html('<div class="wordmark">Campus<br>Compass</div>')
        st.caption(text("tagline", language))
        language = st.selectbox("Language / שפה", ["en", "he"], format_func={"en": "English", "he": "עברית"}.__getitem__, key="ui_language")
        st.divider()
        modes = ["demo", "codex", "groq"]
        default_mode = config.get("LAB_MODE")
        mode = st.radio(text("mode", language), modes, index=modes.index(default_mode) if default_mode in modes else 0, format_func=lambda value: text(value, language), key="model_mode")
        st.caption(text(f"{mode}_note", language))
        st.divider()
        st.markdown(f'**{text("try", language)}**')
        question_options = examples(language)
        example = st.selectbox(text("try", language), question_options, label_visibility="collapsed", key=f"example_{language}")
        use_example = st.button(text("ask_button", language), use_container_width=True)
        clear = st.button(text("clear", language), use_container_width=True)
        st.divider()
        st.caption(text("sidebar_note", language))
        st.caption(f'{text("checked", language)}: {CHECKED_ON}')

    direction = "rtl" if language == "he" else "ltr"
    align = "right" if language == "he" else "left"
    st.html(f'<style>[data-testid="stMain"],[data-testid="stSidebar"] {{direction:{direction};text-align:{align};}} h1,h2,h3 {{letter-spacing:{"0" if language == "he" else "-.035em"};}} [data-testid="stTabs"] [role="tablist"] {{direction:{direction};}} [data-testid="stChatInputTextArea"] {{direction:{direction};text-align:{align};}}</style>')
    st.html(f'<div class="eyebrow">{escape(text("eyebrow", language))}</div>')
    st.title(text("hero", language))
    st.html(f'<p class="hero-copy">{escape(text("intro", language))}</p><div class="notice">{escape(text("notice", language))}</div>')
    st.caption(f'{text("snapshot", language)} · {text("checked", language)}: {CHECKED_ON}')
    ask_tab, directory_tab, sources_tab, design_tab = st.tabs([text(key, language) for key in ("ask_tab", "directory_tab", "sources_tab", "design_tab")])
    history = st.session_state.setdefault("hit_history_v2", [])
    for old_question, old_mode, old_turn in st.session_state.pop("hit_history_v1", []):
        if len(old_question) > 2000 or contains_sensitive_data(old_question):
            old_question = None
        if old_mode == "groq":
            old_turn.steps = [step for step in old_turn.steps if step["kind"] in {"tool_result", "privacy", "error"}]
        history.append((old_question, old_mode, old_turn))
    if clear:
        history.clear()

    with ask_tab:
        question = st.chat_input(text("placeholder", language))
        if use_example:
            question = example
        if question:
            try:
                models = Models.load(mode, config)
            except ValueError as exc:
                message = str(exc)
                if mode == "codex":
                    message = text("codex_help", language)
                elif "Groq key" in message:
                    message = text("key_error", language)
                st.error(message)
            else:
                with st.spinner(text("running", language)):
                    turn = run_workflow(question, models, mode=mode, language=language)
                    if mode == "codex" and turn.status == "error":
                        st.info(text("codex_help", language))
                    history.append((None if turn.withhold_question else question, mode, turn))
        if not history:
            st.subheader(text("empty_title", language))
            st.write(text("empty_body", language))
            for col, heading, body in zip(st.columns(3), ("find", "prepare", "verify"), ("find_body", "prepare_body", "verify_body")):
                with col:
                    st.markdown(f"**{text(heading, language)}**")
                    st.caption(text(body, language))
        for question, turn_mode, turn in history:
            show_turn(question, turn_mode, turn, language)
        if history:
            export = [{"question": question, "mode": turn_mode, "status": turn.status, "answer": turn.answer, "next_steps": turn.next_steps, "evidence_ids": turn.evidence_ids, "evidence": turn.evidence, "trace": turn.steps, "source_checked_on": CHECKED_ON} for question, turn_mode, turn in history]
            st.download_button(text("export", language), json.dumps(export, indent=2, ensure_ascii=False, default=str), file_name="campus-compass-session.json", mime="application/json")

    with directory_tab:
        st.subheader(text("directory_title", language))
        query = st.text_input(text("search", language), placeholder=text("search_placeholder", language))
        records = search_services(query)["records"] if query else directory()
        if not records:
            st.info(text("no_results", language))
        cols = st.columns(2)
        for index, record in enumerate(records):
            with cols[index % 2]:
                service_card(record, language)

    with sources_tab:
        st.subheader(text("sources_title", language))
        st.write(text("sources_body", language))
        st.caption(f'{text("checked", language)}: {CHECKED_ON}')
        for source in SOURCES.values():
            title = source["title_he"] if language == "he" else source["title"]
            st.link_button(title, source["url"])

    with design_tab:
        st.subheader(text("design_title", language))
        st.write(text("design_body", language))
        st.write(text("design_limits", language))
        st.info(text("demo_limits", language))


main()
