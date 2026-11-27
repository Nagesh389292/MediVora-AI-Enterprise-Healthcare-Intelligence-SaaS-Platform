"""SMART on FHIR Authorization package (Phase 6E)."""
from app.interoperability.auth.smart import SmartPrincipal, require_smart_scope

__all__ = ["SmartPrincipal", "require_smart_scope"]
