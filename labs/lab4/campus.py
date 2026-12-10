"""Read-only, source-attributed summaries of selected public HIT pages."""

from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import re

CATALOG = json.loads((Path(__file__).parent / "data/hit-catalog.json").read_text())
CHECKED_ON = CATALOG["checked_on"]
DATA_NOTICE = CATALOG["notice"]
SOURCES = CATALOG["sources"]
SERVICES = {record["id"]: record for record in CATALOG["services"]}
PROCEDURES = {record["id"]: record for record in CATALOG["procedures"]}


def with_sources(record):
    result = deepcopy({key: value for key, value in record.items() if key != "aliases"})
    result["sources"] = [{"id": source_id, **SOURCES[source_id], "checked_on": CHECKED_ON} for source_id in record["source_ids"]]
    if record["kind"] == "service":
        result["procedure_ids"] = [proc["id"] for proc in PROCEDURES.values() if proc["facts"]["owner"] == record["id"]]
    return result


def tool_response(records):
    return {"notice": DATA_NOTICE, "request_date": datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat(), "records": records}


def search_services(query: str) -> dict:
    """Find HIT service summaries; returns records with official sources and check dates.

    Args:
        query: A short topic or service ID: tuition-desk, student-administration,
            exam-support, it-helpdesk, accessibility-desk or library. Use an ID
            for a recognized office, including when the question is in another language.
    """
    query = query.strip().casefold()
    if not query or len(query) > 200:
        return tool_response([])
    words = set(re.findall(r"\w+", query))
    records = []
    for service in SERVICES.values():
        terms = [service["id"], service["name"].casefold(), *service["aliases"]]
        if any(term == query or (term in words if " " not in term else term in query) for term in terms):
            records.append(with_sources(service))
    return tool_response(records)


def get_procedure(procedure_id: str) -> dict:
    """Return a sourced procedure summary, or no records for an unknown identifier.

    Args:
        procedure_id: course-registration, grade-appeal, account-access,
            accessibility-request, or tuition-payment.
    """
    record = PROCEDURES.get(procedure_id.strip().casefold())
    return tool_response([with_sources(record)] if record else [])


def directory() -> list[dict]:
    return [with_sources(record) for record in SERVICES.values()]


def localized(record, language="en"):
    result = deepcopy(record)
    if language == "he":
        result["name"] = record.get("name_he", record["name"])
        result["facts"] = record.get("facts_he", record["facts"])
        result["guidance"] = record.get("guidance_he", record.get("guidance", {}))
    return result
