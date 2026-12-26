"""Versioned API contract catalogue; no HTTP server is started by this module."""

API_PREFIX = "/api/v1"

ROUTES = {
    "capture": ("POST", f"{API_PREFIX}/capture"),
    "source_detail": ("GET", f"{API_PREFIX}/sources/{{source_id}}"),
    "experience_candidates": ("GET", f"{API_PREFIX}/experiences"),
    "strength_hypotheses": ("GET", f"{API_PREFIX}/strengths"),
    "skill_requests": ("POST", f"{API_PREFIX}/skills/requests"),
    "skill_registry": ("GET", f"{API_PREFIX}/skills/registry"),
    "skill_evaluations": ("POST", f"{API_PREFIX}/skills/evaluations"),
    "rsi_status": ("GET", f"{API_PREFIX}/rsi/status"),
    "rsi_cycles": ("POST", f"{API_PREFIX}/rsi/cycles"),
    "client_sync": ("POST", f"{API_PREFIX}/clients/sync"),
    "content_drafts": ("POST", f"{API_PREFIX}/content/drafts"),
    "publication_jobs": ("POST", f"{API_PREFIX}/content/publications"),
}
