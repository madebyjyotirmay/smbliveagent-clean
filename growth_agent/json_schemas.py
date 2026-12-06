GROWTH_PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "plan_version", "executive_summary", "observations", "hypotheses", "decision",
        "initiatives", "rejected_opportunities", "owner_questions", "next_review_trigger",
    ],
    "properties": {
        "plan_version": {"type": "string", "enum": ["growth-plan-v1"]},
        "executive_summary": {"type": "string"},
        "observations": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["claim", "evidence_refs", "confidence"],
                "properties": {
                    "claim": {"type": "string"},
                    "evidence_refs": {"type": "array", "items": {"type": "string"}},
                    "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                },
            },
        },
        "hypotheses": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["id", "statement", "evidence_for", "evidence_against", "test"],
                "properties": {
                    "id": {"type": "string"}, "statement": {"type": "string"},
                    "evidence_for": {"type": "array", "items": {"type": "string"}},
                    "evidence_against": {"type": "array", "items": {"type": "string"}},
                    "test": {"type": "string"},
                },
            },
        },
        "decision": {"type": "string", "enum": ["act"]},
        "initiatives": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": [
                    "rank", "opportunity_id", "objective", "offer_id", "dependencies",
                    "rationale", "success_metric", "observation_days", "stop_conditions",
                    "principal_risks", "message_template",
                ],
                "properties": {
                    "rank": {"type": "integer", "minimum": 1, "maximum": 3},
                    "opportunity_id": {"type": "integer"}, "objective": {"type": "string"},
                    "offer_id": {"type": "string"},
                    "dependencies": {"type": "array", "items": {"type": "string"}},
                    "rationale": {"type": "string"}, "success_metric": {"type": "string"},
                    "observation_days": {"type": "integer", "minimum": 1, "maximum": 90},
                    "stop_conditions": {"type": "array", "items": {"type": "string"}},
                    "principal_risks": {"type": "array", "items": {"type": "string"}},
                    "message_template": {"type": "string", "maxLength": 280},
                },
            },
        },
        "rejected_opportunities": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["opportunity_id", "reason"],
                "properties": {"opportunity_id": {"type": "integer"}, "reason": {"type": "string"}},
            },
        },
        "owner_questions": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["question", "required_field"],
                "properties": {"question": {"type": "string"}, "required_field": {"type": "string"}},
            },
        },
        "next_review_trigger": {
            "type": "object", "additionalProperties": False,
            "required": ["type", "value"],
            "properties": {
                "type": {"type": "string", "enum": ["date", "data_change", "outcome"]},
                "value": {"type": "string"},
            },
        },
    },
}

CRITIQUE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["recommendation", "strengths", "issues"],
    "properties": {
        "recommendation": {
            "type": "string", "enum": ["proceed_to_validation", "repair_before_validation"]
        },
        "strengths": {"type": "array", "items": {"type": "string"}},
        "issues": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": [
                    "code", "severity", "path", "explanation", "evidence_refs", "suggested_resolution"
                ],
                "properties": {
                    "code": {"type": "string"},
                    "severity": {"type": "string", "enum": ["warning", "error"]},
                    "path": {"type": "string"}, "explanation": {"type": "string"},
                    "evidence_refs": {"type": "array", "items": {"type": "string"}},
                    "suggested_resolution": {"type": "string"},
                },
            },
        },
    },
}
