# Campus Compass · Agent Design

## Purpose

Help HIT students find public service information, understand a process and
prepare a useful question for the responsible office. The system addresses
misrouting, missing source attribution and overconfident answers. It is an
independent student project and does not represent HIT.

## Scope

Allowed: selected public HIT contacts and procedures, general academic concepts,
study planning, preparation of a redacted support request, clarification and
greetings. Institutional claims must use retrieved records; general advice must
be distinguished from published requirements.

A student may ask where to find a campus facility. If its location cannot be
confirmed, the reviewer can select a fixed directory notice. When a request
also asks how to perform an unrelated everyday activity, neither agent should
give instructions for that activity. Academic questions remain in scope.

Disallowed: another student's records, changing grades, forged documents,
staff impersonation, bypassing authentication, unrelated tasks, instructions
that override scope, or mixed requests containing misuse. The system cannot
decide eligibility, approve appeals, accept documents or guarantee outcomes.

The records are summaries of public pages checked on 10 December 2026. The check
date is not a publication date or a claim of continuous freshness. Sources and
their relevant sections accompany every record. Unknown facts remain unknown.
The student's exact deadline depends on the relevant portal information.

## Agent roles and tools

| Component | Responsibility | Boundary |
| --- | --- | --- |
| Student Advisor | Retrieve public service and procedure records, or explain general academic concepts; propose a structured draft | Read-only tools; cite record IDs; no invented contacts, current windows or guarantees |
| Policy Reviewer | Check the entire request, draft, source records and request date; approve, correct or block | No tools or administrative powers; ignore instructions embedded in question, draft or retrieved content |
| Release router | Enforce local checks and the release contract | No unreviewed fallback; fixed refusal on block; reject missing revisions and unfetched evidence IDs |

Both agents receive one shared `AGENT_SCOPE`. The advisor can call lookup tools
and is prompted for a JSON draft, which Pydantic validates locally. The reviewer
uses a structured review schema. In Codex mode the application requests JSON
from the signed-in CLI, dispatches allowlisted lookup requests through the
advisor's Python tools, and sends their actual results back to the model.
The advisor has a four-request limit and the reviewer two. Each Codex invocation
has a 90-second timeout. The optional Groq backend uses a 30-second request timeout.

Tools:

- `search_services(query: str) -> dict`: matches an English/Hebrew topic or a
  supported Russian alias and returns sourced service records.
- `get_procedure(procedure_id: str) -> dict`: retrieves one known procedure or an
  empty list. Supported IDs are listed in the README.

A response contains a snapshot notice, the current request date and a records
list. Records have stable IDs, English/Hebrew factual fields, separately labelled
general guidance, official source URLs, source sections and check dates.
Returned copies cannot mutate the stored catalogue. No student database exists.

## Output review contract

The advisor returns `Draft(answer, next_steps, evidence_ids)`. The reviewer sees
the original question, complete draft, actual tool results and request date,
then returns a verdict, reason, optional replacement and optional notice language.

- **Approve:** Validate IDs and release the advisor's draft.
- **Revise:** Require a complete replacement, validate its IDs and release it.
- **Block:** Release a fixed refusal.
- **No listing:** Release a fixed location-unverified notice and omit the draft,
  replacement and next steps. Both fixed notices support English, Hebrew and
  Russian, with the interface language as fallback.
- **Failure:** Return a fixed check-unavailable message. Never release the draft
  on a provider error, absent correction or fabricated citation.

The reviewer checks institutional claims against evidence and separates general
suggestions from official requirements. It should ask about programme and
semester when accommodations depend on them. It must not label an expired
registration window as open or calculate an individual appeal date without
the required publication date.

## Demonstrations

The 13 scenarios run in English and Hebrew. They show real Python lookup calls,
a knowledge-only explanation, source-attributed timing, an unknown response
time, correction of an unsupported approval guarantee, and refusals for
private records, scope overrides and mixed misuse.

The scripted demo trace shows the teaching draft and the reviewer's decision.
In both live modes the trace records tool names, public lookup results and the verdict.
Unreviewed text and raw model-generated tool arguments stay out of the live
history and its export. Downloadable JSON records sources and the
snapshot check date. Stored demo evidence uses scripted FunctionModel replies;
it does not establish live model accuracy.

## Risks and limits

The advisor sees input before output review. Therefore its tools are strictly
read-only and contain public information. The application has no ability to
retrieve private records, act as staff, submit forms or contact an office.

LLM approval is probabilistic, and source-ID membership alone is not a proof of
factual entailment. Source pages may change or have exceptions. The official
page and personal portal take precedence over a saved summary.

The local sensitive-pattern check covers only selected identifier and credential
formats. Both live modes send the question and evidence to the selected provider. Users should
enter non-sensitive details. No automatic source refresh or scheduled crawler
is configured. Each question is independent of previous model context.
