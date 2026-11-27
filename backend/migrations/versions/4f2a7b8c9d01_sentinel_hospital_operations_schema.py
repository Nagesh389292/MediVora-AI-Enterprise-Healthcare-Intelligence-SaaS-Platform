"""sentinel_hospital_operations_schema

Revision ID: 4f2a7b8c9d01
Revises: 1d3acaa93014
Create Date: 2026-11-11 12:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4f2a7b8c9d01'
down_revision: Union[str, Sequence[str], None] = '1d3acaa93014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Departments
    op.create_table('departments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('department_type', sa.String(length=50), nullable=False),
        sa.Column('floor', sa.String(length=20), nullable=True),
        sa.Column('total_capacity', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_departments_code'), 'departments', ['code'], unique=False)
    op.create_index(op.f('ix_departments_organization_id'), 'departments', ['organization_id'], unique=False)

    # 2. Hospital Beds
    op.create_table('hospital_beds',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('department_id', sa.String(length=36), nullable=False),
        sa.Column('bed_number', sa.String(length=50), nullable=False),
        sa.Column('bed_type', sa.String(length=50), nullable=True),
        sa.Column('current_status', sa.String(length=50), nullable=True),
        sa.Column('current_patient_id', sa.String(length=36), nullable=True),
        sa.Column('last_cleaned_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('notes', sa.String(length=255), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['current_patient_id'], ['patients.id'], ),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id'], ),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_hospital_beds_bed_number'), 'hospital_beds', ['bed_number'], unique=False)
    op.create_index(op.f('ix_hospital_beds_current_status'), 'hospital_beds', ['current_status'], unique=False)
    op.create_index(op.f('ix_hospital_beds_department_id'), 'hospital_beds', ['department_id'], unique=False)
    op.create_index(op.f('ix_hospital_beds_organization_id'), 'hospital_beds', ['organization_id'], unique=False)

    # 3. Hospital Events
    op.create_table('hospital_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=True),
        sa.Column('encounter_id', sa.String(length=36), nullable=True),
        sa.Column('department_id', sa.String(length=36), nullable=True),
        sa.Column('event_type', sa.String(length=100), nullable=False),
        sa.Column('severity', sa.String(length=20), nullable=True),
        sa.Column('payload', sa.JSON(), nullable=True),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id'], ),
        sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_hospital_events_event_type'), 'hospital_events', ['event_type'], unique=False)
    op.create_index(op.f('ix_hospital_events_occurred_at'), 'hospital_events', ['occurred_at'], unique=False)
    op.create_index(op.f('ix_hospital_events_organization_id'), 'hospital_events', ['organization_id'], unique=False)
    op.create_index(op.f('ix_hospital_events_patient_id'), 'hospital_events', ['patient_id'], unique=False)

    # 4. Workflow Tasks
    op.create_table('workflow_tasks',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=True),
        sa.Column('encounter_id', sa.String(length=36), nullable=True),
        sa.Column('workflow_type', sa.String(length=50), nullable=False),
        sa.Column('stage', sa.String(length=100), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=True),
        sa.Column('blocking_reason', sa.Text(), nullable=True),
        sa.Column('root_dependency_task_id', sa.String(length=36), nullable=True),
        sa.Column('assigned_department_id', sa.String(length=36), nullable=True),
        sa.Column('assigned_role', sa.String(length=50), nullable=False),
        sa.Column('assigned_user_id', sa.String(length=36), nullable=True),
        sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sla_minutes', sa.Integer(), nullable=True),
        sa.Column('escalated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['assigned_department_id'], ['departments.id'], ),
        sa.ForeignKeyConstraint(['assigned_user_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['completed_by_user_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_workflow_tasks_created_at'), 'workflow_tasks', ['created_at'], unique=False)
    op.create_index(op.f('ix_workflow_tasks_organization_id'), 'workflow_tasks', ['organization_id'], unique=False)
    op.create_index(op.f('ix_workflow_tasks_patient_id'), 'workflow_tasks', ['patient_id'], unique=False)
    op.create_index(op.f('ix_workflow_tasks_status'), 'workflow_tasks', ['status'], unique=False)
    op.create_index(op.f('ix_workflow_tasks_workflow_type'), 'workflow_tasks', ['workflow_type'], unique=False)

    # 5. Workflow Dependencies
    op.create_table('workflow_dependencies',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('task_id', sa.String(length=36), nullable=False),
        sa.Column('depends_on_task_id', sa.String(length=36), nullable=False),
        sa.Column('dependency_type', sa.String(length=50), nullable=True),
        sa.ForeignKeyConstraint(['depends_on_task_id'], ['workflow_tasks.id'], ),
        sa.ForeignKeyConstraint(['task_id'], ['workflow_tasks.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_workflow_dependencies_depends_on_task_id'), 'workflow_dependencies', ['depends_on_task_id'], unique=False)
    op.create_index(op.f('ix_workflow_dependencies_task_id'), 'workflow_dependencies', ['task_id'], unique=False)

    # 6. Safety Surveillance Alerts
    op.create_table('safety_surveillance_alerts',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('alert_category', sa.String(length=100), nullable=False),
        sa.Column('risk_score', sa.Float(), nullable=True),
        sa.Column('severity', sa.String(length=20), nullable=True),
        sa.Column('trigger_features', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=True),
        sa.Column('assigned_clinician_id', sa.String(length=36), nullable=True),
        sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('acknowledged_by', sa.String(length=36), nullable=True),
        sa.Column('action_taken', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['acknowledged_by'], ['users.id'], ),
        sa.ForeignKeyConstraint(['assigned_clinician_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_safety_surveillance_alerts_created_at'), 'safety_surveillance_alerts', ['created_at'], unique=False)
    op.create_index(op.f('ix_safety_surveillance_alerts_organization_id'), 'safety_surveillance_alerts', ['organization_id'], unique=False)
    op.create_index(op.f('ix_safety_surveillance_alerts_patient_id'), 'safety_surveillance_alerts', ['patient_id'], unique=False)
    op.create_index(op.f('ix_safety_surveillance_alerts_status'), 'safety_surveillance_alerts', ['status'], unique=False)

    # 7. Surgical Cases
    op.create_table('surgical_cases',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('procedure_name', sa.String(length=255), nullable=False),
        sa.Column('theatre_number', sa.String(length=50), nullable=False),
        sa.Column('scheduled_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('scheduled_end', sa.DateTime(timezone=True), nullable=False),
        sa.Column('lead_surgeon_id', sa.String(length=36), nullable=False),
        sa.Column('anesthesiologist_id', sa.String(length=36), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=True),
        sa.Column('delay_reason', sa.Text(), nullable=True),
        sa.Column('consent_verified', sa.Boolean(), nullable=True),
        sa.Column('preop_labs_verified', sa.Boolean(), nullable=True),
        sa.Column('anesthesia_cleared', sa.Boolean(), nullable=True),
        sa.Column('equipment_sterilized', sa.Boolean(), nullable=True),
        sa.Column('postop_pacu_bed_reserved', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['anesthesiologist_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['lead_surgeon_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_surgical_cases_organization_id'), 'surgical_cases', ['organization_id'], unique=False)
    op.create_index(op.f('ix_surgical_cases_patient_id'), 'surgical_cases', ['patient_id'], unique=False)
    op.create_index(op.f('ix_surgical_cases_status'), 'surgical_cases', ['status'], unique=False)

    # 8. Medication Reconciliations
    op.create_table('medication_reconciliations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('encounter_id', sa.String(length=36), nullable=True),
        sa.Column('stage', sa.String(length=50), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=True),
        sa.Column('discrepancy_count', sa.Integer(), nullable=True),
        sa.Column('findings', sa.JSON(), nullable=True),
        sa.Column('reviewed_by', sa.String(length=36), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_medication_reconciliations_organization_id'), 'medication_reconciliations', ['organization_id'], unique=False)
    op.create_index(op.f('ix_medication_reconciliations_patient_id'), 'medication_reconciliations', ['patient_id'], unique=False)
    op.create_index(op.f('ix_medication_reconciliations_status'), 'medication_reconciliations', ['status'], unique=False)

    # 9. Revenue Integrity Cases
    op.create_table('revenue_integrity_cases',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('encounter_id', sa.String(length=36), nullable=False),
        sa.Column('insurance_provider', sa.String(length=200), nullable=True),
        sa.Column('preauth_status', sa.String(length=50), nullable=True),
        sa.Column('documentation_status', sa.String(length=50), nullable=True),
        sa.Column('estimated_amount', sa.Float(), nullable=True),
        sa.Column('flagged_issues', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_revenue_integrity_cases_documentation_status'), 'revenue_integrity_cases', ['documentation_status'], unique=False)
    op.create_index(op.f('ix_revenue_integrity_cases_organization_id'), 'revenue_integrity_cases', ['organization_id'], unique=False)
    op.create_index(op.f('ix_revenue_integrity_cases_patient_id'), 'revenue_integrity_cases', ['patient_id'], unique=False)
    op.create_index(op.f('ix_revenue_integrity_cases_preauth_status'), 'revenue_integrity_cases', ['preauth_status'], unique=False)


def downgrade() -> None:
    op.drop_table('revenue_integrity_cases')
    op.drop_table('medication_reconciliations')
    op.drop_table('surgical_cases')
    op.drop_table('safety_surveillance_alerts')
    op.drop_table('workflow_dependencies')
    op.drop_table('workflow_tasks')
    op.drop_table('hospital_events')
    op.drop_table('hospital_beds')
    op.drop_table('departments')

