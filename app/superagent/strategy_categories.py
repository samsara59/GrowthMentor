"""P5 feedback classification shared by routing and automatic candidate selection."""

# Workflow issues use the authorized task-context template. A manually created
# workflow overlay remains a distinct category outside the auto-policy scope.
AUTO_STRATEGY_BY_ISSUE = {
    "grounding": "prompt",
    "relevance": "prompt",
    "actionability": "prompt",
    "calibration": "prompt",
    "continuity": "memory",
    "retrieval": "rag",
    "memory": "memory",
    "skills": "skills",
    "workflow": "context",
}

# The router can recommend review even when automatic creation is not allowed.
P5_CATEGORY = {**AUTO_STRATEGY_BY_ISSUE, "safety_scope": "prompt", "other": "prompt"}
