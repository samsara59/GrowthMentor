from __future__ import annotations

import hashlib
import uuid

from growthmentor.core.contracts import SourceRef
from growthmentor.core.enums import ActorAttribution, PrivacyScope, TrustClass


class CaptureService:
    """Creates provenance metadata only; persistence is injected separately."""

    def describe_bytes(
        self,
        *,
        source_system: str,
        source_locator: str,
        raw_bytes: bytes,
        actor_attribution: ActorAttribution = ActorAttribution.USER,
        privacy_scope: PrivacyScope = PrivacyScope.PRIVATE_LOCAL,
    ) -> SourceRef:
        if not raw_bytes:
            raise ValueError("Empty capture is not accepted.")
        return SourceRef(
            source_id="src_" + uuid.uuid4().hex,
            source_system=source_system,
            source_locator=source_locator,
            content_hash=hashlib.sha256(raw_bytes).hexdigest(),
            trust_class=TrustClass.USER_CONFIRMED if actor_attribution == ActorAttribution.USER else TrustClass.UNVERIFIED,
            actor_attribution=actor_attribution,
            privacy_scope=privacy_scope,
        )
