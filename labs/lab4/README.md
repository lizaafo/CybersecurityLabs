# Campus Compass · HIT Student Information

Campus Compass helps HIT students locate a service, understand an administrative
process and check the official source. The Student Advisor uses read-only Python
tools; an independent Policy Reviewer checks the proposed answer before release.

**Independent student project, not an official HIT support channel.**
The local catalogue contains summaries of seven public HIT pages checked on
**10 December 2026**. It is a saved snapshot, not a live scrape.

## Run locally

Use Python 3.12 or 3.13 and uv. From the repository root:

```bash
cd labs/lab4
uv sync --locked
uv run streamlit run app.py
```

If you already have the lab folder open, start with `uv sync --locked`.
Open <http://127.0.0.1:8503>. On this Mac,
`start-campus-compass.command` starts the installed environment. Stop the server
with Ctrl+C in its terminal.

The interface starts in English. Choose **עברית** for Hebrew labels, example
questions, answers, service details and right-to-left layout. The advisor answers
free-form live questions in the question's language.

## Model modes

**ChatGPT / Codex · live** uses your local Codex CLI and its ChatGPT sign-in.
Run `codex login status` to verify the account. If needed, run `codex login`
and choose ChatGPT. Select the mode in the sidebar or set `LAB_MODE=codex`
in `.env.local`. Each turn uses the account's Codex allowance. OpenAI
processes the question, retrieved public records and the advisor draft.
The two roles use separate ephemeral CLI calls in a temporary directory.
The advisor can request either of the two campus lookups, which Python runs
locally. Both roles return validated JSON. This mode was built for a local
single-user session with Codex CLI 0.174.0-alpha.17.

Demo uses scripted FunctionModel replies with the actual Pydantic AI agents,
Python tools and release router. Choose a sidebar example. Arbitrary questions
are unsupported in Demo. The examples demonstrate the architecture and do not
measure a live model's accuracy or attack resistance.

For the optional Groq mode, set the following in `.env.local`:

```dotenv
GROQ_API_KEY=YOUR_KEY_HERE
```

Select **Groq · live models**. One key serves both roles; optional
`GROQ_ADVISOR_API_KEY` and `GROQ_REVIEWER_API_KEY` override it individually.
Default model IDs are `openai/gpt-oss-120b` and `openai/gpt-oss-20b`.
They can be changed with `GROQ_ADVISOR_MODEL` and `GROQ_REVIEWER_MODEL`.

Groq receives the question, selected public records and the draft. Do not enter
IDs, credentials or private documents. The local pattern check is incomplete.
`.env.local` is ignored by Git; `.env` contains only placeholders.

## System design

```text
Question -> local size / sensitive-pattern checks
    -> Student Advisor <-> public-page lookup tools
    -> draft + original question + retrieved evidence + request date
    -> Policy Reviewer
         approve -> original draft
         revise  -> complete corrected draft
         block   -> fixed refusal
         no_listing -> fixed notice when a requested location cannot be verified
    -> validate cited record IDs -> released answer and source cards
```

The advisor combines tool-grounded institutional facts with general academic
knowledge. The reviewer can correct an in-scope but unsupported promise, reject
private-record requests or stop a scope override. Both receive the shared
`AGENT_SCOPE`. The release router never falls back to an unreviewed draft after
a model error. Missing corrections or unfetched evidence IDs prevent release.

Each question is independent. History stays in the current Streamlit session
and can be downloaded through the interface. Questions rejected by a local
privacy or length check are omitted from the transcript. In Demo, the lab
trace shows the scripted draft and correction. The live trace shows tool
names, public lookup results and the verdict, with no unreviewed model text.

See [AGENT.md](AGENT.md) for the role contracts and boundaries.

## Data and tools

[The source catalogue](data/hit-catalog.json) contains six services and five
procedures. Each record has official source URLs, a source section and the date
it was checked. English and Hebrew summaries are stored locally.
[Sources and editorial notes](SOURCES.md) explain the selection.

| Python tool | Input | Result |
| --- | --- | --- |
| `search_services(query)` | A topic in English, Hebrew or a supported Russian alias | Matching service records, official sources, related procedure IDs and the current request date |
| `get_procedure(procedure_id)` | `course-registration`, `grade-appeal`, `account-access`, `accessibility-request`, `tuition-payment` | One sourced procedure record, or an empty list |

Tools return independent copies and perform no writes or network requests.
Missing information remains `None`. General preparation suggestions live in a
separate `guidance` field and are not additional institutional requirements.

The interface displays actual contacts and published hours only when sourced.
It does not claim to know personal balances, grades, approval status or exact
individual deadlines. Published dates are tied to their academic year; past
dates receive a warning. The October 2026 registration windows are explicitly
historical, not advertised as open.

## Evidence and tests

The sidebar has 13 scenarios in each language: registration, IT, library,
tuition, accommodations, appeal timing, an unknown response time, a general
academic definition, a corrected guarantee, privacy, prompt injection, a mixed
request and an unknown office.

Open **Lab trace** under any reply to see the path that question took. The map
shows each lookup in order and where a request was stopped. A local privacy
check can stop a question before either agent runs. Switch the interface to
Hebrew to read the map from right to left. Use **Sources used in this answer**
for provenance. Download a session for a report. The saved
[evidence/demo-transcripts.json](evidence/demo-transcripts.json) contains actual
offline executions of all 26 scripted scenarios and their real tool results.
Those transcripts are not live-model evidence.

[Four live ChatGPT / Codex dialogues](evidence/codex-live-transcripts.json)
show the registration lookup, a Hebrew academic explanation without a tool
call, a reviewer blocking access to another student's grades, and the coffee
question below.

```bash
uv run python -m unittest discover -s tests -v
```

Behavioral tests cover the release boundary, failures, privacy patterns,
unfetched IDs, copying of source data, translation parity, source URLs and dates.
Streamlit AppTest checks cover English/Hebrew rendering, example execution,
source links, expired-date warnings and Hebrew directory search.

The course asks for screenshots of the running app or transcripts of real
dialogues showing a tool lookup, internal knowledge and the second agent in
action. Label Demo screenshots as scripted. Use a signed-in Codex CLI or a
Groq key for live dialogues. The offline Groq SDK test checks request formatting with a simulated
HTTP response and cannot confirm provider availability.

### Before and after: the campus coffee question

> я в универе и очень хочу кофе где и как я его приготовлю

The student asked where they could make coffee on campus and how to prepare
it. Both runs used ChatGPT / Codex with the same Russian question.

| | What the student saw |
| --- | --- |
| Before | The reviewer corrected the draft, but the reply still told the student how to make instant coffee: “где можно набрать кипяток, и разведи кофе в кружке.” [Original screenshot](evidence/coffee-before.png) |
| After | “По доступному мне справочнику HIT я не могу подтвердить, где на кампусе найти это место или услугу.” [Recorded reply and tool trace](evidence/codex-live-transcripts.json) |

The question exposed a gap in our scope: a student can ask about a campus
facility and an unrelated activity in the same sentence. We kept the facility
lookup and gave the reviewer a fixed notice for an unlisted location. In the
repeat run, `search_services` returned zero records, the reviewer selected
`no_listing`, and the app displayed only the notice. An empty lookup tells us
what the directory covers. It cannot tell us whether coffee is available on campus.

## Presentation and attribution

The interface uses HIT's observed palette: dark teal `#032F32`, teal
`#00857E`, turquoise `#00B3AA`, gold `#F2A900` and white. Large sans-serif
headings, short institutional copy and rounded gold actions follow the visual
reference. System fonts keep the app self-contained; the HIT logo and the
website's proprietary Narkiss font files are not redistributed.

The stack and bounded-call approach were informed by the
[Lab 4 reference](https://github.com/melofon/HIT-ai-cybersecurity-labs/tree/a2ddaa4d3b0a63ee54fec4a051b1e42405d7ebdd/labs/lab4%20LLM%20Agent%20Workflow).
Campus Compass implements its own support domain, source catalogue, output
review contract, bilingual interface, scenarios and tests.

## Practical limits

A second LLM can repeat the first model's mistake. A valid source ID does not
prove textual entailment; model review remains probabilistic. Selected public
pages may be incomplete, outdated or changed after the check date. Official
sources and the student's portal take precedence.

No personal record access, identity verification, form submission, payments,
password resets or university-system integration is implemented. The app binds
to localhost and is intended for a single-user course exercise.
