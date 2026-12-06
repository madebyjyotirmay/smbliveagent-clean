"""Deterministic, auditable campaign-audience eligibility rules.

The model may ask for the aggregate result of these rules but never chooses or
receives individual recipients.  The prototype assumes a usable delivery
channel, per the hackathon demo policy; production delivery checks belong in a
separate channel-policy layer.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


POLICY_VERSION = "eligibility-v1"
RECENT_OUTREACH_DAYS = 21


@dataclass(frozen=True)
class EligibilityDecision:
    customer_key: str
    analytical_eligible: bool
    campaign_eligible: bool
    delivery_eligible: bool
    included_reasons: list[str]
    exclusion_reasons: list[str]
    policy_version: str = POLICY_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_customer(
    customer: dict[str, Any],
    *,
    campaign: dict[str, Any],
    has_future_booking: bool = False,
    has_active_overlap: bool = False,
    recent_outreach_days: int | None = None,
    capacity_available: bool = True,
) -> EligibilityDecision:
    """Evaluate one preselected customer against non-negotiable campaign rules.

    ``customer`` is a local-only feature record. The caller must not send the
    returned customer key to a model. Service and cohort fit are deliberately
    checked again here so a campaign cannot use an unrelated audience.
    """
    customer_key = str(customer.get("customer_key") or customer.get("key") or "")
    reasons: list[str] = []
    excluded: list[str] = []

    cohort = str(customer.get("cohort") or "")
    primary_service = str(customer.get("primary_service") or customer.get("favourite") or "")
    allowed_cohorts = set(campaign.get("eligible_cohorts") or [campaign.get("cohort")])
    allowed_services = set(campaign.get("eligible_services") or [campaign.get("service_family")])
    cycle_days = int(customer.get("service_cycle_days") or customer.get("cycle") or 0)
    days_since = int(customer.get("days_since_last_visit") or customer.get("days_since") or 0)
    cycle_position = days_since / max(cycle_days, 1)

    if not customer_key:
        excluded.append("missing_customer_key")
    if cohort not in allowed_cohorts:
        excluded.append("cohort_mismatch")
    else:
        reasons.append("cohort_match")
    if primary_service not in allowed_services:
        excluded.append("service_not_relevant")
    else:
        reasons.append("service_match")

    offer_type = str(campaign.get("offer_type") or "")
    if offer_type == "rebooking" and cycle_position < 0.85:
        excluded.append("before_service_cycle")
    elif offer_type == "win_back" and cycle_position < 1.35:
        excluded.append("not_yet_at_risk")
    elif offer_type == "second_visit" and int(customer.get("visits") or 0) != 1:
        excluded.append("not_first_time_customer")
    else:
        reasons.append("behavioural_rule_match")

    analytical_eligible = not excluded
    if has_future_booking:
        excluded.append("future_booking")
    if has_active_overlap:
        excluded.append("active_campaign_overlap")
    if recent_outreach_days is not None and recent_outreach_days < RECENT_OUTREACH_DAYS:
        excluded.append("recent_outreach")
    if not capacity_available:
        excluded.append("capacity_unavailable")

    campaign_eligible = not excluded
    # Delivery eligibility is intentionally assumed for this demo. This keeps
    # the eligibility engine focused on business relevance and campaign safety.
    delivery_eligible = campaign_eligible
    return EligibilityDecision(
        customer_key=customer_key,
        analytical_eligible=analytical_eligible,
        campaign_eligible=campaign_eligible,
        delivery_eligible=delivery_eligible,
        included_reasons=reasons,
        exclusion_reasons=excluded,
    )


def summarize(decisions: list[EligibilityDecision]) -> dict[str, Any]:
    excluded: dict[str, int] = {}
    for decision in decisions:
        for reason in decision.exclusion_reasons:
            excluded[reason] = excluded.get(reason, 0) + 1
    eligible = sum(1 for decision in decisions if decision.delivery_eligible)
    return {
        "analytical_audience": len(decisions),
        "campaign_eligible": sum(1 for decision in decisions if decision.campaign_eligible),
        "delivery_eligible": eligible,
        "delivery_readiness": "ready" if eligible else "blocked_no_eligible_audience",
        "suppressed_count": len(decisions) - eligible,
        "suppression_breakdown": excluded,
        "policy_version": POLICY_VERSION,
    }
