"""
MediVora Phase 7 SaaS Control Plane & Tenant Lifecycle SQLAlchemy 2.0 ORM Models.
Matches the PostgreSQL 17.4 schema (e1f2a3b4c5d6) across all 13 SaaS tables.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base

# Essential safety controls remain ACTIVE regardless of subscription state
# (fail-open for safety, fail-closed for commercial features).
SAFETY_CRITICAL_FEATURES: frozenset[str] = frozenset(
    {
        "ALLERGY_CHECK",
        "PRESCRIPTION_SAFETY",
        "CONSENT_GATE",
        "EMERGENCY_ACCESS",
    }
)


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


_JSONB_COMPAT = JSON().with_variant(JSONB, "postgresql")


class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(100), nullable=False, unique=True)
    display_name = Column(String(200), nullable=False)
    tier = Column(String(50), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    max_users = Column(Integer, nullable=True)
    max_patients = Column(Integer, nullable=True)
    max_api_calls_per_month = Column(Integer, nullable=True)
    max_storage_gb = Column(Integer, nullable=True)
    max_ai_inferences_per_month = Column(Integer, nullable=True)
    price_minor_units = Column(BigInteger, nullable=False, default=0)
    currency_code = Column(String(3), nullable=False, default="USD")
    billing_interval = Column(String(20), nullable=False, default="MONTHLY")
    trial_days = Column(Integer, nullable=False, default=30)
    features = Column(JSON, nullable=False, default=dict)
    metadata_ = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class PlanVersion(Base):
    __tablename__ = "plan_versions"

    id = Column(String(36), primary_key=True, default=_uuid)
    plan_id = Column(String(36), nullable=False, index=True)
    version_number = Column(Integer, nullable=False)
    snapshot = Column(JSON, nullable=False)
    changed_by = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class TenantSubscription(Base):
    __tablename__ = "tenant_subscriptions"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    plan_id = Column(String(36), nullable=False, index=True)
    status = Column(String(50), nullable=False, default="TRIAL")
    trial_ends_at = Column(DateTime(timezone=True), nullable=True)
    current_period_start = Column(DateTime(timezone=True), nullable=True)
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancel_reason = Column(Text, nullable=True)
    external_subscription_id = Column(String(255), nullable=True)
    billing_provider = Column(String(50), nullable=True)
    idempotency_key = Column(String(255), nullable=True, unique=True)
    metadata_ = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class SubscriptionEvent(Base):
    __tablename__ = "subscription_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    subscription_id = Column(String(36), nullable=False, index=True)
    organization_id = Column(String(36), nullable=False, index=True)
    event_type = Column(String(100), nullable=False)
    from_status = Column(String(50), nullable=True)
    to_status = Column(String(50), nullable=False)
    actor_id = Column(String(36), nullable=True)
    actor_type = Column(String(50), nullable=True)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class FeatureEntitlement(Base):
    __tablename__ = "feature_entitlements"

    id = Column(String(36), primary_key=True, default=_uuid)
    plan_id = Column(String(36), nullable=False, index=True)
    feature_key = Column(String(100), nullable=False)
    is_enabled = Column(Boolean, nullable=False, default=True)
    quota_value = Column(Integer, nullable=True)
    quota_period = Column(String(20), nullable=True)
    metadata_ = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class UsageEvent(Base):
    __tablename__ = "usage_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    subscription_id = Column(String(36), nullable=True)
    feature_key = Column(String(100), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    unit = Column(String(50), nullable=True)
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)
    idempotency_key = Column(String(255), nullable=True, unique=True)
    metadata_ = Column("metadata", JSON, nullable=True)
    recorded_at = Column(DateTime(timezone=True), default=_utcnow)


class UsageQuota(Base):
    __tablename__ = "usage_quotas"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    feature_key = Column(String(100), nullable=False)
    period_start = Column(DateTime(timezone=True), nullable=False)
    period_end = Column(DateTime(timezone=True), nullable=False)
    used_quantity = Column(Integer, nullable=False, default=0)
    quota_limit = Column(Integer, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class BillingInvoice(Base):
    __tablename__ = "billing_invoices"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    subscription_id = Column(String(36), nullable=True)
    invoice_number = Column(String(100), nullable=True, unique=True)
    status = Column(String(50), nullable=False, default="DRAFT")
    amount_minor_units = Column(BigInteger, nullable=False)
    currency_code = Column(String(3), nullable=False)
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)
    due_date = Column(DateTime(timezone=True), nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    external_invoice_id = Column(String(255), nullable=True)
    line_items = Column(JSON, nullable=True)
    metadata_ = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class PaymentEvent(Base):
    __tablename__ = "payment_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    invoice_id = Column(String(36), nullable=True)
    provider = Column(String(50), nullable=False)
    event_type = Column(String(100), nullable=False)
    external_event_id = Column(String(255), nullable=True, unique=True)
    amount_minor_units = Column(BigInteger, nullable=True)
    currency_code = Column(String(3), nullable=True)
    status = Column(String(50), nullable=False)
    raw_payload = Column(JSON, nullable=True)
    processed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class TenantBranding(Base):
    __tablename__ = "tenant_branding"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False, unique=True)
    logo_url = Column(String(500), nullable=True)
    primary_color = Column(String(7), nullable=True)
    secondary_color = Column(String(7), nullable=True)
    portal_title = Column(String(255), nullable=True)
    support_email = Column(String(255), nullable=True)
    custom_css = Column(Text, nullable=True)
    metadata_ = Column("metadata", JSON, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    submitted_by = Column(String(36), nullable=True)
    ticket_number = Column(String(50), nullable=True, unique=True)
    subject = Column(String(500), nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(100), nullable=True)
    priority = Column(String(50), nullable=False, default="NORMAL")
    status = Column(String(50), nullable=False, default="OPEN")
    assigned_to = Column(String(36), nullable=True)
    resolution = Column(Text, nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    metadata_ = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class TenantOffboardingRequest(Base):
    __tablename__ = "tenant_offboarding_requests"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    requested_by = Column(String(36), nullable=True)
    status = Column(String(50), nullable=False, default="REQUESTED")
    reason = Column(Text, nullable=True)
    export_completed_at = Column(DateTime(timezone=True), nullable=True)
    export_file_ref = Column(String(500), nullable=True)
    anonymization_completed_at = Column(DateTime(timezone=True), nullable=True)
    deletion_eligible_at = Column(DateTime(timezone=True), nullable=True)
    clinical_records_deleted = Column(Boolean, nullable=False, default=False)
    approved_by = Column(String(36), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    metadata_ = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class PlatformAuditLog(Base):
    __tablename__ = "platform_audit_logs"

    id = Column(String(36), primary_key=True, default=_uuid)
    actor_id = Column(String(36), nullable=True)
    actor_role = Column(String(100), nullable=False)
    action = Column(String(200), nullable=False)
    resource_type = Column(String(100), nullable=False)
    resource_id = Column(String(100), nullable=True)
    organization_id = Column(String(36), nullable=True, index=True)
    details = Column(JSON, nullable=True)
    ip_address = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
