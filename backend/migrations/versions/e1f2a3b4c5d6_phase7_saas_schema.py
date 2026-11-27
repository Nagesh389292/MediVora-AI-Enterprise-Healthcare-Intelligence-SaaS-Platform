"""phase7_saas_schema

Revision ID: e1f2a3b4c5d6
Revises: d4e5f6a7b8c9
Create Date: 2026-11-27

Phase 7 — Enterprise SaaS Productization
Adds: subscription_plans, plan_versions, tenant_subscriptions, subscription_events,
      feature_entitlements, usage_events, usage_quotas, billing_invoices, payment_events,
      tenant_branding, support_tickets, tenant_offboarding_requests, platform_audit_logs
Extends: organizations (lifecycle_state, onboarding fields, subscription ref)
Adds role: PLATFORM_SUPER_ADMIN to users.role check
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "e1f2a3b4c5d6"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # =========================================================================
    # 1. Extend organizations table with SaaS lifecycle columns
    # =========================================================================
    op.add_column("organizations", sa.Column(
        "lifecycle_state",
        sa.String(50),
        nullable=False,
        server_default="PENDING_REVIEW",
    ))
    op.add_column("organizations", sa.Column("contact_email", sa.String(255), nullable=True))
    op.add_column("organizations", sa.Column("contact_phone", sa.String(50), nullable=True))
    op.add_column("organizations", sa.Column("country_code", sa.String(10), nullable=True))
    op.add_column("organizations", sa.Column("timezone", sa.String(100), nullable=True))
    op.add_column("organizations", sa.Column("onboarding_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("organizations", sa.Column("onboarding_approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("organizations", sa.Column("trial_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("organizations", sa.Column("active_subscription_id", sa.String(36), nullable=True))

    op.create_check_constraint(
        "ck_organizations_lifecycle_state",
        "organizations",
        "lifecycle_state IN ('PENDING_REVIEW','TRIAL','ACTIVE','SUSPENDED','CANCELLED','OFFBOARDED')",
    )

    # =========================================================================
    # 2. subscription_plans
    # =========================================================================
    op.create_table(
        "subscription_plans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("tier", sa.String(50), nullable=False),   # STARTER, PROFESSIONAL, ENTERPRISE
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("TRUE")),
        sa.Column("max_users", sa.Integer, nullable=True),
        sa.Column("max_patients", sa.Integer, nullable=True),
        sa.Column("max_api_calls_per_month", sa.Integer, nullable=True),
        sa.Column("max_storage_gb", sa.Integer, nullable=True),
        sa.Column("max_ai_inferences_per_month", sa.Integer, nullable=True),
        sa.Column("price_minor_units", sa.BigInteger, nullable=False, server_default=sa.text("0")),
        sa.Column("currency_code", sa.String(3), nullable=False, server_default=sa.text("'USD'")),
        sa.Column("billing_interval", sa.String(20), nullable=False, server_default=sa.text("'MONTHLY'")),  # MONTHLY, ANNUAL
        sa.Column("trial_days", sa.Integer, nullable=False, server_default=sa.text("30")),
        sa.Column("features", sa.JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("tier IN ('STARTER','PROFESSIONAL','ENTERPRISE')", name="ck_plans_tier"),
        sa.CheckConstraint("billing_interval IN ('MONTHLY','ANNUAL','ONE_TIME')", name="ck_plans_billing_interval"),
        sa.CheckConstraint("price_minor_units >= 0", name="ck_plans_price_nonneg"),
    )

    # =========================================================================
    # 3. plan_versions (audit trail of plan changes)
    # =========================================================================
    op.create_table(
        "plan_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("subscription_plans.id"), nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("snapshot", sa.JSON, nullable=False),
        sa.Column("changed_by", sa.String(36), nullable=True),  # platform admin user id
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_plan_versions_plan_id", "plan_versions", ["plan_id"])

    # =========================================================================
    # 4. tenant_subscriptions
    # =========================================================================
    op.create_table(
        "tenant_subscriptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("subscription_plans.id"), nullable=False),
        sa.Column("status", sa.String(50), nullable=False, server_default=sa.text("'TRIAL'")),
        sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.Text, nullable=True),
        sa.Column("external_subscription_id", sa.String(255), nullable=True),  # Stripe/Razorpay sub id
        sa.Column("billing_provider", sa.String(50), nullable=True),  # STRIPE, RAZORPAY, MOCK
        sa.Column("idempotency_key", sa.String(255), nullable=True, unique=True),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('TRIAL','ACTIVE','PAST_DUE','SUSPENDED','CANCELLED','EXPIRED')",
            name="ck_tenant_subscriptions_status",
        ),
    )
    op.create_index("ix_tenant_subscriptions_org_id", "tenant_subscriptions", ["organization_id"])
    op.create_index("ix_tenant_subscriptions_status", "tenant_subscriptions", ["status"])

    # =========================================================================
    # 5. subscription_events (immutable state machine log)
    # =========================================================================
    op.create_table(
        "subscription_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("subscription_id", sa.String(36), sa.ForeignKey("tenant_subscriptions.id"), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False, index=True),
        sa.Column("event_type", sa.String(100), nullable=False),  # TRIAL_STARTED, ACTIVATED, SUSPENDED, ...
        sa.Column("from_status", sa.String(50), nullable=True),
        sa.Column("to_status", sa.String(50), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=True),  # platform admin or system
        sa.Column("actor_type", sa.String(50), nullable=True),  # PLATFORM_ADMIN, SYSTEM, WEBHOOK
        sa.Column("details", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), index=True),
    )
    op.create_index("ix_subscription_events_sub_id", "subscription_events", ["subscription_id"])

    # =========================================================================
    # 6. feature_entitlements
    # =========================================================================
    op.create_table(
        "feature_entitlements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("subscription_plans.id"), nullable=False),
        sa.Column("feature_key", sa.String(100), nullable=False),  # e.g., AI_INFERENCE, FHIR_EXPORT
        sa.Column("is_enabled", sa.Boolean, nullable=False, server_default=sa.text("TRUE")),
        sa.Column("quota_value", sa.Integer, nullable=True),   # NULL = unlimited
        sa.Column("quota_period", sa.String(20), nullable=True),  # DAILY, MONTHLY, TOTAL
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("plan_id", "feature_key", name="uq_feature_entitlements_plan_feature"),
    )
    op.create_index("ix_feature_entitlements_plan_id", "feature_entitlements", ["plan_id"])

    # =========================================================================
    # 7. usage_events (append-only metering log)
    # =========================================================================
    op.create_table(
        "usage_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("subscription_id", sa.String(36), sa.ForeignKey("tenant_subscriptions.id"), nullable=True),
        sa.Column("feature_key", sa.String(100), nullable=False, index=True),
        sa.Column("quantity", sa.Integer, nullable=False, server_default=sa.text("1")),
        sa.Column("unit", sa.String(50), nullable=True),  # API_CALL, PATIENT_RECORD, INFERENCE, GB
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(255), nullable=True, unique=True),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), index=True),
        sa.CheckConstraint("quantity >= 0", name="ck_usage_events_quantity_nonneg"),
    )

    # =========================================================================
    # 8. usage_quotas (materialized quota state per org per feature)
    # =========================================================================
    op.create_table(
        "usage_quotas",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("feature_key", sa.String(100), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_quantity", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("quota_limit", sa.Integer, nullable=True),   # NULL = unlimited
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "feature_key", "period_start", name="uq_usage_quotas_org_feature_period"),
        sa.CheckConstraint("used_quantity >= 0", name="ck_usage_quotas_used_nonneg"),
    )
    op.create_index("ix_usage_quotas_org_id", "usage_quotas", ["organization_id"])

    # =========================================================================
    # 9. billing_invoices
    # =========================================================================
    op.create_table(
        "billing_invoices",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("subscription_id", sa.String(36), sa.ForeignKey("tenant_subscriptions.id"), nullable=True),
        sa.Column("invoice_number", sa.String(100), nullable=True, unique=True),
        sa.Column("status", sa.String(50), nullable=False, server_default=sa.text("'DRAFT'")),
        sa.Column("amount_minor_units", sa.BigInteger, nullable=False),
        sa.Column("currency_code", sa.String(3), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_invoice_id", sa.String(255), nullable=True),
        sa.Column("line_items", sa.JSON, nullable=True),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('DRAFT','OPEN','PAID','VOID','UNCOLLECTIBLE')",
            name="ck_billing_invoices_status",
        ),
    )

    # =========================================================================
    # 10. payment_events (webhook-sourced, idempotent)
    # =========================================================================
    op.create_table(
        "payment_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("invoice_id", sa.String(36), sa.ForeignKey("billing_invoices.id"), nullable=True),
        sa.Column("provider", sa.String(50), nullable=False),  # STRIPE, RAZORPAY, MOCK
        sa.Column("event_type", sa.String(100), nullable=False),  # payment.succeeded, payment.failed, ...
        sa.Column("external_event_id", sa.String(255), nullable=True, unique=True),  # idempotency
        sa.Column("amount_minor_units", sa.BigInteger, nullable=True),
        sa.Column("currency_code", sa.String(3), nullable=True),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("raw_payload", sa.JSON, nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_payment_events_org_id", "payment_events", ["organization_id"])

    # =========================================================================
    # 11. tenant_branding
    # =========================================================================
    op.create_table(
        "tenant_branding",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, unique=True),
        sa.Column("logo_url", sa.String(500), nullable=True),
        sa.Column("primary_color", sa.String(7), nullable=True),   # #RRGGBB
        sa.Column("secondary_color", sa.String(7), nullable=True),
        sa.Column("portal_title", sa.String(255), nullable=True),
        sa.Column("support_email", sa.String(255), nullable=True),
        sa.Column("custom_css", sa.Text, nullable=True),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # =========================================================================
    # 12. support_tickets
    # =========================================================================
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("submitted_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("ticket_number", sa.String(50), nullable=True, unique=True),
        sa.Column("subject", sa.String(500), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("category", sa.String(100), nullable=True),  # BILLING, TECHNICAL, CLINICAL_DATA, OTHER
        sa.Column("priority", sa.String(50), nullable=False, server_default=sa.text("'NORMAL'")),
        sa.Column("status", sa.String(50), nullable=False, server_default=sa.text("'OPEN'")),
        sa.Column("assigned_to", sa.String(36), nullable=True),  # platform admin user id
        sa.Column("resolution", sa.Text, nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('OPEN','IN_PROGRESS','RESOLVED','CLOSED')", name="ck_support_tickets_status"),
        sa.CheckConstraint("priority IN ('LOW','NORMAL','HIGH','CRITICAL')", name="ck_support_tickets_priority"),
    )

    # =========================================================================
    # 13. tenant_offboarding_requests
    # =========================================================================
    op.create_table(
        "tenant_offboarding_requests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, unique=True),
        sa.Column("requested_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("status", sa.String(50), nullable=False, server_default=sa.text("'REQUESTED'")),
        sa.Column("reason", sa.Text, nullable=True),
        sa.Column("export_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("export_file_ref", sa.String(500), nullable=True),   # local path or S3 ref
        sa.Column("anonymization_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deletion_eligible_at", sa.DateTime(timezone=True), nullable=True),
        # SAFETY: clinical_records_deleted must only be set by explicit admin override with
        # supervisor approval — NEVER automatically
        sa.Column("clinical_records_deleted", sa.Boolean, nullable=False, server_default=sa.text("FALSE")),
        sa.Column("approved_by", sa.String(36), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('REQUESTED','EXPORT_IN_PROGRESS','EXPORT_COMPLETE','ANONYMIZING','AWAITING_DELETION_APPROVAL','COMPLETED','CANCELLED')",
            name="ck_offboarding_status",
        ),
    )

    # =========================================================================
    # 14. platform_audit_logs (super admin actions — separate from clinical audit_logs)
    # =========================================================================
    op.create_table(
        "platform_audit_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("actor_id", sa.String(36), nullable=True),
        sa.Column("actor_role", sa.String(100), nullable=False),
        sa.Column("action", sa.String(200), nullable=False),
        sa.Column("resource_type", sa.String(100), nullable=False),
        sa.Column("resource_id", sa.String(100), nullable=True),
        sa.Column("organization_id", sa.String(36), nullable=True, index=True),  # target org, may be null for global
        sa.Column("details", sa.JSON, nullable=True),
        sa.Column("ip_address", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), index=True),
    )

    # =========================================================================
    # 15. RLS policies for new tables
    # =========================================================================
    # Note: organizations is already non-RLS (it's the anchor); new SaaS tables
    # that contain sensitive tenant data get RLS by organization_id.
    # platform_audit_logs and subscription_plans are platform-wide — no RLS (admin access only via RBAC).

    rls_tables = [
        ("tenant_subscriptions", "organization_id"),
        ("subscription_events", "organization_id"),
        ("usage_events", "organization_id"),
        ("usage_quotas", "organization_id"),
        ("billing_invoices", "organization_id"),
        ("payment_events", "organization_id"),
        ("tenant_branding", "organization_id"),
        ("support_tickets", "organization_id"),
        ("tenant_offboarding_requests", "organization_id"),
    ]

    for table, col in rls_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
            USING (
                {col} = current_setting('app.current_organization_id', TRUE)
                OR current_setting('app.bypass_rls', TRUE) = 'true'
            )
        """)


def downgrade() -> None:
    # Drop RLS policies
    rls_tables = [
        "tenant_subscriptions", "subscription_events", "usage_events",
        "usage_quotas", "billing_invoices", "payment_events",
        "tenant_branding", "support_tickets", "tenant_offboarding_requests",
    ]
    for table in rls_tables:
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    # Drop tables in reverse dependency order
    op.drop_table("platform_audit_logs")
    op.drop_table("tenant_offboarding_requests")
    op.drop_table("support_tickets")
    op.drop_table("tenant_branding")
    op.drop_table("payment_events")
    op.drop_table("billing_invoices")
    op.drop_table("usage_quotas")
    op.drop_table("usage_events")
    op.drop_table("feature_entitlements")
    op.drop_table("subscription_events")
    op.drop_table("tenant_subscriptions")
    op.drop_table("plan_versions")
    op.drop_table("subscription_plans")

    # Remove organization extensions
    op.drop_constraint("ck_organizations_lifecycle_state", "organizations", type_="check")
    for col in [
        "lifecycle_state", "contact_email", "contact_phone", "country_code",
        "timezone", "onboarding_submitted_at", "onboarding_approved_at",
        "trial_expires_at", "active_subscription_id",
    ]:
        op.drop_column("organizations", col)
