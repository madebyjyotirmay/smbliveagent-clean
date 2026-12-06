class PlanningError(RuntimeError):
    """Base exception for a categorized planning failure."""

    category = "planning_error"


class PlannerDisabled(PlanningError):
    category = "planner_disabled"


class VertexUnavailable(PlanningError):
    category = "vertex_unavailable"


class PlanningBudgetExceeded(PlanningError):
    category = "budget_exceeded"


class InvalidModelOutput(PlanningError):
    category = "invalid_model_output"


class ToolContractError(PlanningError):
    category = "tool_error"


class PrivacyBoundaryError(ToolContractError):
    category = "privacy_boundary"
