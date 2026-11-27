"""patient_journey_experience_schema

Revision ID: 5e3d2c1b0a9f
Revises: 4f2a7b8c9d01
Create Date: 2026-11-11 12:17:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5e3d2c1b0a9f'
down_revision: Union[str, Sequence[str], None] = '4f2a7b8c9d01'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Caregiver Authorizations
    op.create_table('caregiver_authorizations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('caregiver_user_id', sa.String(length=36), nullable=False),
        sa.Column('relationship_type', sa.String(length=50), nullable=False),
        sa.Column('permissions', sa.String(length=50), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True),
        sa.Column('authorized_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['caregiver_user_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_caregiver_authorizations_caregiver_user_id'), 'caregiver_authorizations', ['caregiver_user_id'], unique=False)
    op.create_index(op.f('ix_caregiver_authorizations_organization_id'), 'caregiver_authorizations', ['organization_id'], unique=False)
    op.create_index(op.f('ix_caregiver_authorizations_patient_id'), 'caregiver_authorizations', ['patient_id'], unique=False)

    # 2. Patient Discharge Instructions
    op.create_table('patient_discharge_instructions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('encounter_id', sa.String(length=36), nullable=False),
        sa.Column('condition_summary_plain', sa.Text(), nullable=False),
        sa.Column('warning_signs_json', sa.JSON(), nullable=False),
        sa.Column('medication_schedule_json', sa.JSON(), nullable=False),
        sa.Column('follow_up_instructions', sa.Text(), nullable=False),
        sa.Column('emergency_contact_info', sa.String(length=255), nullable=True),
        sa.Column('patient_understood', sa.Boolean(), nullable=True),
        sa.Column('patient_signature_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_patient_discharge_instructions_encounter_id'), 'patient_discharge_instructions', ['encounter_id'], unique=False)
    op.create_index(op.f('ix_patient_discharge_instructions_organization_id'), 'patient_discharge_instructions', ['organization_id'], unique=False)
    op.create_index(op.f('ix_patient_discharge_instructions_patient_id'), 'patient_discharge_instructions', ['patient_id'], unique=False)

    # 3. Pending Result Follow-Ups
    op.create_table('pending_result_follow_ups',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('encounter_id', sa.String(length=36), nullable=True),
        sa.Column('lab_order_id', sa.String(length=36), nullable=False),
        sa.Column('test_name', sa.String(length=150), nullable=False),
        sa.Column('ordering_doctor_id', sa.String(length=36), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=True),
        sa.Column('urgency', sa.String(length=20), nullable=True),
        sa.Column('patient_notified', sa.Boolean(), nullable=True),
        sa.Column('patient_contacted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('clinician_action_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
        sa.ForeignKeyConstraint(['lab_order_id'], ['lab_orders.id'], ),
        sa.ForeignKeyConstraint(['ordering_doctor_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_pending_result_follow_ups_created_at'), 'pending_result_follow_ups', ['created_at'], unique=False)
    op.create_index(op.f('ix_pending_result_follow_ups_lab_order_id'), 'pending_result_follow_ups', ['lab_order_id'], unique=False)
    op.create_index(op.f('ix_pending_result_follow_ups_organization_id'), 'pending_result_follow_ups', ['organization_id'], unique=False)
    op.create_index(op.f('ix_pending_result_follow_ups_patient_id'), 'pending_result_follow_ups', ['patient_id'], unique=False)
    op.create_index(op.f('ix_pending_result_follow_ups_status'), 'pending_result_follow_ups', ['status'], unique=False)

    # 4. Treatment Cost Estimates
    op.create_table('treatment_cost_estimates',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('encounter_id', sa.String(length=36), nullable=True),
        sa.Column('service_category', sa.String(length=100), nullable=False),
        sa.Column('estimated_total', sa.Float(), nullable=False),
        sa.Column('insurance_covered_estimate', sa.Float(), nullable=True),
        sa.Column('patient_estimated_share', sa.Float(), nullable=False),
        sa.Column('actual_billed_amount', sa.Float(), nullable=True),
        sa.Column('insurance_preauth_status', sa.String(length=50), nullable=True),
        sa.Column('cost_variance_notified', sa.Boolean(), nullable=True),
        sa.Column('dispute_status', sa.String(length=50), nullable=True),
        sa.Column('dispute_reason', sa.Text(), nullable=True),
        sa.Column('itemized_charges', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_treatment_cost_estimates_organization_id'), 'treatment_cost_estimates', ['organization_id'], unique=False)
    op.create_index(op.f('ix_treatment_cost_estimates_patient_id'), 'treatment_cost_estimates', ['patient_id'], unique=False)

    # 5. Patient Service Tickets
    op.create_table('patient_service_tickets',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('category', sa.String(length=50), nullable=False),
        sa.Column('priority', sa.String(length=20), nullable=True),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('department_id', sa.String(length=36), nullable=True),
        sa.Column('assigned_staff_id', sa.String(length=36), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=True),
        sa.Column('sla_hours', sa.Integer(), nullable=True),
        sa.Column('resolution_summary', sa.Text(), nullable=True),
        sa.Column('patient_satisfied', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['assigned_staff_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_patient_service_tickets_created_at'), 'patient_service_tickets', ['created_at'], unique=False)
    op.create_index(op.f('ix_patient_service_tickets_organization_id'), 'patient_service_tickets', ['organization_id'], unique=False)
    op.create_index(op.f('ix_patient_service_tickets_patient_id'), 'patient_service_tickets', ['patient_id'], unique=False)
    op.create_index(op.f('ix_patient_service_tickets_status'), 'patient_service_tickets', ['status'], unique=False)

    # 6. Patient Consent Records
    op.create_table('patient_consent_records',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('patient_id', sa.String(length=36), nullable=False),
        sa.Column('consent_type', sa.String(length=50), nullable=False),
        sa.Column('granted', sa.Boolean(), nullable=True),
        sa.Column('granted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('signature_metadata', sa.JSON(), nullable=True),
        sa.Column('notes', sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_patient_consent_records_organization_id'), 'patient_consent_records', ['organization_id'], unique=False)
    op.create_index(op.f('ix_patient_consent_records_patient_id'), 'patient_consent_records', ['patient_id'], unique=False)


def downgrade() -> None:
    op.drop_table('patient_consent_records')
    op.drop_table('patient_service_tickets')
    op.drop_table('treatment_cost_estimates')
    op.drop_table('pending_result_follow_ups')
    op.drop_table('patient_discharge_instructions')
    op.drop_table('caregiver_authorizations')

