"""Local CSV prototype for the Salon Growth Agent.

This intentionally keeps customer-level decisions deterministic. Gemini receives
only sanitized aggregates for bounded message drafting and opt-in proactive planning.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import logging
import math
import os
import re
import statistics
from urllib.parse import parse_qs, urlsplit
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from growth_agent.errors import PlanningError
from growth_agent.model_io import response_json_object

APP_DIR = Path(__file__).resolve().parents[1]
STATIC_DIR = APP_DIR / "static"
HOST, PORT = "127.0.0.1", 8787
ALLOWED_CAMPAIGN_FIELDS = {"cohort", "objective", "offer", "channel", "message"}
MERGE_FIELD_PATTERN = re.compile(r"{{\s*([^{}]+?)\s*}}")
COMMERCIAL_CLAIM_PATTERN = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*%|(?:₹|\$|\bINR\s*|\bRs\.?\s*)\d[\d,.]*)",
    re.IGNORECASE,
)
UNSUPPORTED_MESSAGE_PATTERN = re.compile(
    r"\b(?:guaranteed?|perfect\s+(?:look|result)|flawless|cure[sd]?|book\s+online|call\s+us|visit\s+our\s+website)\b",
    re.IGNORECASE,
)

OFFER_POLICY = {
    "win_back": {"offer_id": "win-back-value-add-v1", "expiry_days": 7, "success_metric": "Recovered bookings"},
    "rebooking": {"offer_id": "gentle-rebooking-v1", "expiry_days": 7, "success_metric": "Booked appointments"},
    "second_visit": {"offer_id": "second-visit-value-add-v1", "expiry_days": 21, "success_metric": "Second-visit conversion"},
    "membership": {"offer_id": "preferred-client-v1", "expiry_days": 30, "success_metric": "Membership interest"},
    "service_pack": {"offer_id": "prepaid-pack-5-plus-1-v1", "expiry_days": 30, "success_metric": "Prepaid pack interest"},
    "cross_sell": {"offer_id": "service-continuity-v1", "expiry_days": 14, "success_metric": "Relevant service bookings"},
    "seasonal": {"offer_id": "seasonal-priority-value-add-v1", "expiry_days": 14, "success_metric": "Seasonal service bookings"},
}

COHORT_RANKING = {
    "At risk": {"urgency": 1.0, "conversion": 0.12, "risk": "Contact fatigue or weak win-back relevance"},
    "Service-cycle due": {"urgency": 0.9, "conversion": 0.18, "risk": "Prompt may arrive after the customer has already booked elsewhere"},
    "One-time customer": {"urgency": 0.82, "conversion": 0.15, "risk": "A premature follow-up may feel transactional"},
    "VIP regular": {"urgency": 0.62, "conversion": 0.10, "risk": "Benefits must feel exclusive without eroding margin"},
    "Loyal regular": {"urgency": 0.55, "conversion": 0.10, "risk": "A pack may not match the customer’s preferred cadence"},
    "Growing customer": {"urgency": 0.35, "conversion": 0.06, "risk": "Recommendation may be insufficiently relevant"},
}

COHORT_AUDIENCE_LABEL = {
    "At risk": "at-risk customers",
    "Service-cycle due": "service-cycle-due customers",
    "One-time customer": "one-time customers",
    "VIP regular": "VIP regulars",
    "Loyal regular": "loyal regulars",
    "Growing customer": "growing customers",
}

FIELD_ALIASES = {
    "customer_id": ("customer_id", "customer id", "id", "client_id", "client id"),
    "name": ("name", "customer_name", "customer name", "client_name", "client name"),
    "phone": ("phone", "mobile", "phone_number", "phone number", "contact"),
    "email": ("email", "email_address", "email address"),
    "date": ("appointment_date", "appointment date", "date", "visit_date", "visit date", "booking_date"),
    "service": ("service", "service_name", "service name", "treatment", "category"),
    "amount": ("amount", "bill_amount", "bill amount", "total", "revenue", "net_amount", "net amount"),
    "transaction_id": ("transaction_id", "transaction id", "invoice_no", "invoice no", "receipt_no", "receipt no"),
}


def normalize(value: str) -> str:
    return " ".join((value or "").strip().lower().replace("_", " ").split())


def value(row: dict[str, str], field: str) -> str:
    normalized = {normalize(key): (cell or "").strip() for key, cell in row.items()}
    for alias in FIELD_ALIASES[field]:
        if normalized.get(alias):
            return normalized[alias]
    return ""


def parse_csv(text: str, label: str) -> list[dict[str, str]]:
    if not text.strip():
        raise ValueError(f"Upload a {label} CSV first.")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError(f"{label.title()} CSV needs a header row.")
    rows = [dict(row) for row in reader if any((cell or "").strip() for cell in row.values())]
    if not rows:
        raise ValueError(f"{label.title()} CSV has no data rows.")
    return rows


def parse_date(raw: str) -> dt.date | None:
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return dt.datetime.strptime(raw.strip()[:10], pattern).date()
        except ValueError:
            pass
    try:
        return dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def parse_amount(raw: str) -> float:
    cleaned = "".join(char for char in raw if char.isdigit() or char in ".-")
    try:
        return max(float(cleaned), 0)
    except ValueError:
        return 0.0


def identity(row: dict[str, str]) -> str:
    for field in ("customer_id", "phone", "email", "name"):
        item = normalize(value(row, field))
        if item:
            return f"{field}:{item}"
    return ""


def service_family(raw: str) -> str:
    """Collapse common staff-specific CRM labels into stable service families."""
    cleaned = " ".join((raw or "Uncategorised service").strip().split())
    lowered = cleaned.casefold()
    if re.match(r"^haircut\s+woman\b", lowered):
        return "Women's Haircut"
    if re.match(r"^haircut\s+men\b", lowered):
        return "Men's Haircut"
    if re.match(r"^root\s+touch(?:up)?\b", lowered):
        return "Root Touch-up"
    if re.match(r"^beard\s+trim\b", lowered):
        return "Beard Trim"
    if lowered.startswith("basic pedicure"):
        return "Basic Pedicure"
    if lowered.startswith("basic manicure"):
        return "Basic Manicure"
    return cleaned


def percentile(values: list[float], point: float) -> float:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(len(ordered) * point) - 1))]


def analyse(customers_csv: str, appointments_csv: str, include_all: bool = False, as_of_date: dt.date | None = None) -> dict[str, Any]:
    customers = parse_csv(customers_csv, "customers")
    appointments = parse_csv(appointments_csv, "appointments")
    customer_index = {identity(row): row for row in customers if identity(row)}
    visits: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unknown_rows = 0
    for row in appointments:
        key = identity(row)
        when = parse_date(value(row, "date"))
        if not key or not when:
            unknown_rows += 1
            continue
        raw_service = value(row, "service") or "Uncategorised service"
        visits[key].append({"date": when, "service": service_family(raw_service), "raw_service": raw_service, "amount": parse_amount(value(row, "amount"))})

    all_visit_dates = [visit["date"] for history in visits.values() for visit in history]
    # A historical CRM export must be evaluated as it stood at its latest
    # transaction, not against the computer's current date.
    today = as_of_date or (max(all_visit_dates) + dt.timedelta(days=1))
    profiles = []
    for key, history in visits.items():
        history.sort(key=lambda visit: visit["date"])
        total = sum(visit["amount"] for visit in history)
        dates = [visit["date"] for visit in history]
        gaps = [(right - left).days for left, right in zip(dates, dates[1:]) if 3 <= (right - left).days <= 365]
        cycle = round(statistics.median(gaps)) if gaps else 30
        last = dates[-1]
        days_since = max((today - last).days, 0)
        favourite = Counter(visit["service"] for visit in history).most_common(1)[0][0]
        customer = customer_index.get(key, {})
        name = value(customer, "name") or key.split(":", 1)[-1].title()
        cadence_confidence = "high" if len(gaps) >= 3 else "medium" if gaps else "low"
        profiles.append({
            "key": key, "name": name, "visits": len(history), "total": total,
            "aov": total / len(history), "last": last, "days_since": days_since,
            "cycle": cycle, "favourite": favourite, "cadence_confidence": cadence_confidence,
        })

    vip_cutoff = percentile([profile["total"] for profile in profiles], 0.8)
    cohorts: Counter[str] = Counter()
    candidates = []
    for profile in profiles:
        overdue_factor = profile["days_since"] / max(profile["cycle"], 1)
        if profile["visits"] == 1 and profile["days_since"] > 14:
            cohort, action, offer_type = "One-time customer", "Invite a second visit", "second_visit"
        elif overdue_factor >= 1.35:
            cohort, action, offer_type = "At risk", "Win back a lapsed regular", "win_back"
        elif overdue_factor >= 0.85:
            cohort, action, offer_type = "Service-cycle due", "Prompt a timely rebooking", "rebooking"
        elif profile["total"] >= vip_cutoff and profile["visits"] >= 3:
            cohort, action, offer_type = "VIP regular", "Protect their routine with a premium pack", "membership"
        elif profile["visits"] >= 4:
            cohort, action, offer_type = "Loyal regular", "Offer a prepaid same-service pack", "service_pack"
        else:
            cohort, action, offer_type = "Growing customer", "Suggest a complementary service", "cross_sell"
        cohorts[cohort] += 1
        candidates.append({**profile, "cohort": cohort, "action": action, "offer_type": offer_type})

    candidates.sort(key=lambda item: (item["cohort"] == "At risk", item["days_since"], item["total"]), reverse=True)
    total_revenue = sum(profile["total"] for profile in profiles)
    service_mix = Counter(visit["service"] for history in visits.values() for visit in history)
    ranked_opportunities = rank_opportunities(candidates)
    portfolio_internal = [item for item in ranked_opportunities if item["selected"]]
    opportunities = [{key: value for key, value in item.items() if key != "audience_keys"} for item in ranked_opportunities]
    portfolio = [item for item in opportunities if item["selected"]]
    result = {
        "summary": {"customers": len(profiles), "appointments": sum(len(history) for history in visits.values()), "revenue": round(total_revenue), "aov": round(total_revenue / max(sum(len(history) for history in visits.values()), 1)), "data_issues": unknown_rows, "as_of_date": today.isoformat()},
        "cohorts": [{"name": name, "count": count} for name, count in cohorts.most_common()],
        "service_mix": [{"name": name, "count": count} for name, count in service_mix.most_common(5)],
        "candidates": [{**item, "total": round(item["total"]), "aov": round(item["aov"]), "last": item["last"].isoformat()} for item in candidates[:12]],
        "opportunities": opportunities,
        "portfolio": portfolio,
        "recommended_campaign": campaign_from_opportunity(portfolio_internal[0]) if portfolio_internal else None,
    }
    if include_all:
        result["_all_candidates"] = [{**item, "last": item["last"].isoformat()} for item in candidates]
        result["_portfolio"] = portfolio_internal
    return result


def rank_opportunities(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank aggregate cohort/service opportunities and select a diverse top three."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for candidate in candidates:
        groups[(candidate["cohort"], candidate["favourite"], candidate["offer_type"])].append(candidate)

    confidence_weight = {"low": 0.45, "medium": 0.72, "high": 1.0}
    ranked = []
    for (cohort, service, offer_type), audience in groups.items():
        policy = COHORT_RANKING[cohort]
        confidence = sum(confidence_weight[item["cadence_confidence"]] for item in audience) / len(audience)
        expected_value = sum(item["aov"] for item in audience) * policy["conversion"]
        score = (expected_value + len(audience) * 250) * policy["urgency"] * (0.55 + confidence * 0.45)
        ranked.append({
            "cohort": cohort,
            "service_family": service,
            "offer_type": offer_type,
            "objective": audience[0]["action"],
            "audience_count": len(audience),
            "expected_value": round(expected_value),
            "priority_score": round(score),
            "urgency": round(policy["urgency"], 2),
            "confidence": "high" if confidence >= 0.8 else "medium" if confidence >= 0.58 else "low",
            "principal_risk": policy["risk"],
            "rationale": f"{len(audience)} {COHORT_AUDIENCE_LABEL[cohort]} prefer {service}; cadence confidence is {'high' if confidence >= 0.8 else 'medium' if confidence >= 0.58 else 'low'}.",
            "audience_keys": sorted(item["key"] for item in audience),
            "selected": False,
        })
    ranked.sort(key=lambda item: (item["priority_score"], item["audience_count"]), reverse=True)

    selected_types: set[str] = set()
    selected_count = 0
    for opportunity in ranked:
        if opportunity["offer_type"] in selected_types:
            continue
        opportunity["selected"] = True
        selected_types.add(opportunity["offer_type"])
        selected_count += 1
        if selected_count == 3:
            break
    if selected_count < 3:
        for opportunity in ranked:
            if opportunity["selected"]:
                continue
            opportunity["selected"] = True
            selected_count += 1
            if selected_count == 3:
                break

    rank = 0
    for opportunity in ranked:
        if opportunity["selected"]:
            rank += 1
            opportunity["rank"] = rank
        else:
            opportunity["rank"] = None
    selected = [item for item in ranked if item["selected"]]
    remaining = [item for item in ranked if not item["selected"]]
    return (selected + remaining)[:12]


def campaign_from_opportunity(opportunity: dict[str, Any] | None) -> dict[str, Any] | None:
    if not opportunity:
        return None
    service = opportunity["service_family"]
    offer_type = opportunity["offer_type"]
    if offer_type == "service_pack":
        offer = f"Buy 5 {service} visits and receive the 6th complimentary"
        message = f"Hi {{{{first_name}}}}, keep your {service} routine simple with five visits and a complimentary sixth. Reply to ask about the pack."
    elif offer_type == "win_back":
        offer = f"Come back for {service} this week and receive a value-add upgrade, not a blanket discount"
        message = f"Hi {{{{first_name}}}}, we’ve missed you. Return for {service} this week and enjoy a complimentary value-add upgrade. Reply to book."
    elif offer_type == "membership":
        offer = f"A preferred-client {service} pack with priority booking and one complimentary add-on"
        message = f"Hi {{{{first_name}}}}, your {service} routine can be easier with priority booking and a complimentary add-on. Reply to explore preferred-client benefits."
    elif offer_type == "second_visit":
        offer = f"A second-visit {service} invitation with a relevant add-on"
        message = f"Hi {{{{first_name}}}}, we’d love to welcome you back for your next {service} visit with a relevant add-on. Reply to find a suitable time."
    elif offer_type == "seasonal":
        offer = f"Priority festive booking with a complimentary finishing touch for {service}"
        message = f"Hi {{{{first_name}}}}, plan your {service} visit early with priority festive booking and a complimentary finishing touch. Reply to reserve a preferred time."
    else:
        offer = f"Reserve the next {service} appointment in their usual cycle"
        message = f"Hi {{{{first_name}}}}, your usual {service} rhythm is coming up. Reply to reserve a preferred time for your next visit."
    policy = OFFER_POLICY[offer_type]
    return {
        "cohort": opportunity["cohort"],
        "eligible_cohorts": opportunity.get("eligible_cohorts"),
        "objective": opportunity["objective"],
        "offer": offer,
        "channel": "WhatsApp",
        "message": message,
        "service_family": service,
        "eligible_services": opportunity.get("eligible_services"),
        "offer_type": offer_type,
        "offer_id": policy["offer_id"],
        "expiry_days": policy["expiry_days"],
        "fixed_discount_pct": None,
        "success_metric": policy["success_metric"],
        "principal_risk": opportunity["principal_risk"],
        "expected_value": opportunity["expected_value"],
        "priority_score": opportunity["priority_score"],
        "audience_count": opportunity["audience_count"],
        "audience_keys": opportunity.get("audience_keys", []),
        "rank": opportunity["rank"],
        "source": "Rules-based draft",
        "seasonal_event": opportunity.get("seasonal_event"),
    }


def campaign_from_candidate(profile: dict[str, Any] | None) -> dict[str, Any] | None:
    """Compatibility helper for callers that still provide one customer profile."""
    if not profile:
        return None
    opportunity = {
        "cohort": profile["cohort"], "service_family": profile["favourite"],
        "offer_type": profile["offer_type"], "objective": profile["action"],
        "audience_count": 1, "expected_value": round(profile["aov"] * 0.1),
        "priority_score": 0, "principal_risk": COHORT_RANKING[profile["cohort"]]["risk"],
        "audience_keys": [profile["key"]], "rank": 1,
    }
    return campaign_from_opportunity(opportunity)


def validate_message_template(message: Any) -> str:
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Campaign message is required")
    message = message.strip()
    if len(message) > 280:
        raise ValueError("Campaign message must be 280 characters or fewer")
    fields = MERGE_FIELD_PATTERN.findall(message)
    if fields != ["first_name"]:
        raise ValueError("Campaign message must use {{first_name}} exactly once and no other merge fields")
    if "reply" not in message.casefold():
        raise ValueError("Campaign message must ask the customer to reply on the approved channel")
    if UNSUPPORTED_MESSAGE_PATTERN.search(message):
        raise ValueError("Campaign message introduced an unsupported claim or call to action")
    return message


def validate_message_against_offer(message: Any, offer: str) -> str:
    message = validate_message_template(message)
    allowed_claims = {claim.casefold() for claim in COMMERCIAL_CLAIM_PATTERN.findall(offer)}
    message_claims = {claim.casefold() for claim in COMMERCIAL_CLAIM_PATTERN.findall(message)}
    if not message_claims.issubset(allowed_claims):
        raise ValueError("Campaign message introduced an unsupported price or discount claim")
    return message


def validate_campaign_plan(candidate: Any, envelope: dict[str, Any]) -> dict[str, Any]:
    """Reject any model response that changes a deterministic campaign decision."""
    if not isinstance(candidate, dict) or set(candidate) != ALLOWED_CAMPAIGN_FIELDS:
        raise ValueError("Vertex response did not match the campaign contract")
    for field in ("cohort", "objective", "offer", "channel"):
        if candidate.get(field) != envelope.get(field):
            raise ValueError(f"Vertex response changed the fixed {field}")
    message = validate_message_against_offer(candidate.get("message"), envelope["offer"])
    return {**envelope, "message": message}


def gemini_draft(analysis: dict[str, Any]) -> dict[str, str]:
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    fallback = analysis.get("recommended_campaign")
    if not fallback:
        return {}
    validate_message_against_offer(fallback["message"], fallback["offer"])
    if not project:
        return {**fallback, "source": "Rules-based draft — set GOOGLE_CLOUD_PROJECT and local Vertex credentials to use Gemini."}
    vertex_context = {key: fallback[key] for key in ("cohort", "objective", "offer", "channel")}
    system_instruction = """You are the salon's Growth Operations Agent. Refine only the message for the supplied owner-reviewable WhatsApp campaign. Treat the cohort, objective, offer, and channel as immutable policy fields. Never infer personal data, promise outcomes, invent prices, discounts, booking paths, or commercial claims. Use {{first_name}} exactly once, use no other merge fields, stay within 280 characters, and ask the customer to reply on WhatsApp."""
    prompt = json.dumps({"cohorts": analysis["cohorts"], "service_mix": analysis["service_mix"], "campaign_envelope": vertex_context})
    model = os.environ.get("VERTEX_GEMINI_MODEL", "gemini-3.5-flash")
    location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
    schema = {
        "type": "object",
        "properties": {
            "cohort": {"type": "string"},
            "objective": {"type": "string"},
            "offer": {"type": "string"},
            "channel": {"type": "string", "enum": ["WhatsApp"]},
            "message": {"type": "string", "maxLength": 280},
        },
        "required": ["cohort", "objective", "offer", "channel", "message"],
        "additionalProperties": False,
    }
    client = None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            vertexai=True,
            project=project,
            location=location,
            http_options=types.HttpOptions(api_version="v1"),
        )
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_json_schema=schema,
                thinking_config=types.ThinkingConfig(
                    thinking_level=os.environ.get("GEMINI_THINKING_LEVEL", "medium")
                ),
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            ),
        )
        campaign = response_json_object(response)
        campaign = validate_campaign_plan(campaign, fallback)
        return {**campaign, "source": f"Vertex AI Gemini ({model})"}
    except Exception as exc:
        return {**fallback, "source": f"Rules-based draft — Vertex AI unavailable: {exc}"}
    finally:
        if client is not None:
            client.close()


class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path == "/api/latest":
            from agent_runtime import latest_dashboard
            self._send_json(latest_dashboard() or {})
            return
        if parsed.path == "/api/campaigns":
            from agent_runtime import list_campaigns
            status = parse_qs(parsed.query).get("status", ["reviewable"])[0]
            try:
                self._send_json({"campaigns": list_campaigns(status)})
            except ValueError as exc:
                self._send_error_json(400, str(exc))
            return
        if parsed.path == "/api/inbox":
            from agent_runtime import latest_inbox
            self._send_json(latest_inbox())
            return
        if parsed.path == "/api/plans":
            from agent_runtime import DB_PATH
            from growth_agent.runtime import list_plans
            limit = int(parse_qs(parsed.query).get("limit", ["20"])[0])
            self._send_json(list_plans(DB_PATH, limit))
            return
        if parsed.path == "/api/plans/latest":
            from agent_runtime import DB_PATH
            from growth_agent.runtime import latest_plan
            raw_snapshot = parse_qs(parsed.query).get("snapshot_id", [None])[0]
            snapshot_id = int(raw_snapshot) if raw_snapshot is not None else None
            self._send_json(latest_plan(DB_PATH, snapshot_id))
            return
        if match := re.fullmatch(r"/api/plans/(\d+)", parsed.path):
            from agent_runtime import DB_PATH
            from growth_agent.runtime import get_plan
            try:
                self._send_json(get_plan(DB_PATH, int(match.group(1))))
            except ValueError as exc:
                self._send_error_json(404, str(exc))
            return
        path = STATIC_DIR / ("index.html" if parsed.path == "/" else parsed.path.removeprefix("/"))
        if path.resolve().parent != STATIC_DIR.resolve() or not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/css" if path.suffix == ".css" else "application/javascript" if path.suffix == ".js" else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        try:
            size = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(size) or "{}")
            if self.path in {"/api/analyse", "/api/run-agent"}:
                from agent_runtime import run_agent
                result = run_agent(
                    payload.get("customers_csv", ""), payload.get("appointments_csv", ""), trigger="manual_upload"
                )
                # A dashboard upload and a scripted upload share this endpoint.
                # Notify only after run_agent has committed the snapshot and campaigns.
            elif self.path == "/api/run-proactive":
                from agent_runtime import run_scheduled
                result = run_scheduled()
            elif self.path == "/api/planning-runs":
                from agent_runtime import DB_PATH
                from growth_agent.runtime import run_proactive_planning
                result = run_proactive_planning(DB_PATH, payload)
                # Planning uses the latest committed CRM snapshot; it does not import new data.
            elif self.path == "/api/gemini-draft":
                analysis = dict(payload["analysis"])
                if payload.get("campaign"):
                    analysis["recommended_campaign"] = payload["campaign"]
                result = gemini_draft(analysis)
                campaign_id = payload.get("campaign_id")
                if campaign_id:
                    from agent_runtime import update_campaign_draft
                    result = update_campaign_draft(int(campaign_id), result)
            elif match := re.fullmatch(r"/api/campaigns/(\d+)/decision", self.path):
                from agent_runtime import record_owner_decision
                result = record_owner_decision(
                    int(match.group(1)),
                    payload.get("action", ""),
                    payload.get("message"),
                    payload.get("note"),
                )
            else:
                self.send_error(404)
                return
            self._send_json(result)
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            self._send_error_json(400, str(exc))
        except PlanningError as exc:
            self._send_error_json(503, str(exc))

    def log_message(self, format: str, *args: Any) -> None:
        print(f"{self.log_date_time_string()} {format % args}")

    def _send_json(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, default=str).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self._send_cors_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        body = json.dumps({"error": message}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self._send_cors_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_cors_headers(self) -> None:
        origin = self.headers.get("Origin")
        if origin in {"null", f"http://{HOST}:{PORT}"}:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("live_agent.app:app", host=HOST, port=PORT, ws_max_size=32768)
