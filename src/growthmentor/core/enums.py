from enum import StrEnum


class TrustClass(StrEnum):
    USER_CONFIRMED = "user_confirmed"
    SOURCE_BACKED = "source_backed"
    WEAK_INFERENCE = "weak_inference"
    UNVERIFIED = "unverified"


class ActorAttribution(StrEnum):
    USER = "user"
    AGENT = "agent"
    TEAM = "team"
    EXTERNAL_AUTHOR = "external_author"
    UNKNOWN = "unknown"


class PrivacyScope(StrEnum):
    PRIVATE_LOCAL = "private_local"
    PRIVATE_SYNCED = "private_synced"
    EXPLICITLY_SHARED = "explicitly_shared"


class RoutingMode(StrEnum):
    LOCAL_ONLY = "local_only"
    CLOUD_REDACTED_ONLY = "cloud_redacted_only"
    LOCAL_PREFERRED_NO_FALLBACK = "local_preferred_no_fallback"


class RSIStage(StrEnum):
    IDLE = "idle"
    OBSERVE = "observe"
    ANALYZE = "analyze"
    GENERATE = "generate"
    EVALUATE = "evaluate"
    DECIDE = "decide"
    RELEASED = "released"
    MONITOR = "monitor"
    HOLD = "hold"
    REJECTED = "rejected"
    ROLLBACK = "rollback"
