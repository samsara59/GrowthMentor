"""Compatibility re-export; runtime implementation lives under app.modeling."""
from app.modeling.gateway import ModelGateway, ModelRoutingError

__all__ = ["ModelGateway", "ModelRoutingError"]
