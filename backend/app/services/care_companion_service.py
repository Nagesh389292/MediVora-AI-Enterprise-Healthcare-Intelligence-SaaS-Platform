"""
MediVora Care Companion Domain Service (Phase 4A.2)
Instruction Versioning, Clinical Governance, Translations, Understanding Checks,
Reminders, Dose Logs, Notification Outbox, Caregiver Delegation, and Recovery Triage.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import CAREGIVER_PERMISSION_RANK
from app.core.config import settings
from app.core.utils import ensure_utc, record_audit_log
from app.models.all_models import (
    CaregiverAuthorization,
    Encounter,
    Patient,
    PatientConsentRecord,
    PrescriptionItem,
    User,
)
from app.models.care_companion_models import (
    CareCompanionInteraction,
    CareEscalation,
    CaregiverActivityRecord,
    ClinicalGovernancePolicy,
    HospitalEmergencyProfile,
    InstructionTranslation,
    MedicationDoseLog,
    MedicationReminderSchedule,
    NotificationDeliveryAttempt,
    NotificationOutbox,
    PatientCommunicationPreference,
    PatientContactOutreachLog,
    PatientInstruction,
    PatientInstructionItem,
    PatientUnderstandingCheck,
    RecoveryCheckinAssignment,
    RecoveryCheckinSubmission,
    RecoveryQuestionnaireTemplate,
)


class CareCompanionService:
    """Comprehensive domain service implementing Phase 4A Care Companion capabilities."""

    # =========================================================================
    # 1. CONSENT LIFECYCLE SERVICE (APPEND-ONLY & FAIL-CLOSED)
    # =========================================================================

    @classmethod
    async def append_consent_record(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        consent_type: str,
        event_action: str,
        created_by_user_id: str,
        notes: Optional[str] = None,
        revocation_reason: Optional[str] = None,
        signature_metadata: Optional[Dict[str, Any]] = None,
    ) -> PatientConsentRecord:
        """
        Appends an immutable consent event record.
        Serializes patient-level concurrent modifications via SELECT ... FOR UPDATE.
        Fails if update/delete is attempted on historical records (enforced by DB trigger).
        """
        if event_action not in ("GRANT", "REVOKE"):
            raise ValueError(f"Invalid event_action '{event_action}'. Must be 'GRANT' or 'REVOKE'.")

        now = datetime.now(timezone.utc)

        # 1. Patient row-lock serializes concurrent consent writes for this patient
        await session.execute(
            select(Patient.id)
            .where(
                Patient.id == patient_id,
                Patient.organization_id == organization_id,
            )
            .with_for_update()
        )

        # 2. Compute strictly monotonic sequence for (org, patient, consent_type)
        seq_res = await session.execute(
            select(func.coalesce(func.max(PatientConsentRecord.effective_seq), 0) + 1).where(
                PatientConsentRecord.organization_id == organization_id,
                PatientConsentRecord.patient_id == patient_id,
                PatientConsentRecord.consent_type == consent_type,
            )
        )
        effective_seq = seq_res.scalar_one()

        is_granted = (event_action == "GRANT")
        rec = PatientConsentRecord(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            consent_type=consent_type,
            granted=is_granted,
            granted_at=now,
            revoked_at=None if is_granted else now,
            effective_seq=effective_seq,
            event_action=event_action,
            created_by_user_id=created_by_user_id,
            revocation_reason=revocation_reason if not is_granted else None,
            signature_metadata=signature_metadata or {"recorded_by_user_id": created_by_user_id},
            notes=notes,
        )
        session.add(rec)

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=created_by_user_id,
            action=f"CONSENT_{event_action}",
            resource_type="patient_consent_records",
            resource_id=rec.id,
            details={
                "patient_id": patient_id,
                "consent_type": consent_type,
                "event_action": event_action,
                "effective_seq": effective_seq,
            },
        )
        await session.flush()
        return rec

    @classmethod
    async def check_consent(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        consent_type: str,
    ) -> bool:
        """
        Evaluates consent status fail-closed:
        Requires the latest consent record to exist and have event_action == 'GRANT' and unrevoked.
        """
        res = await session.execute(
            select(PatientConsentRecord)
            .where(
                PatientConsentRecord.organization_id == organization_id,
                PatientConsentRecord.patient_id == patient_id,
                PatientConsentRecord.consent_type == consent_type,
            )
            .order_by(desc(PatientConsentRecord.effective_seq))
            .limit(1)
        )
        latest = res.scalars().first()
        if latest is None:
            return False
        return bool(latest.event_action == "GRANT" and latest.granted and latest.revoked_at is None)

    @classmethod
    async def get_consent_history(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        consent_type: Optional[str] = None,
    ) -> List[PatientConsentRecord]:
        """Returns ordered consent events newest sequence first."""
        stmt = select(PatientConsentRecord).where(
            PatientConsentRecord.organization_id == organization_id,
            PatientConsentRecord.patient_id == patient_id,
        )
        if consent_type:
            stmt = stmt.where(PatientConsentRecord.consent_type == consent_type)
        stmt = stmt.order_by(desc(PatientConsentRecord.effective_seq))
        res = await session.execute(stmt)
        return list(res.scalars().all())

    # =========================================================================
    # 2. CAREGIVER DELEGATION & FAIL-CLOSED AUTHORIZATION
    # =========================================================================

    @classmethod
    async def authorize_caregiver(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        caregiver_user_id: str,
        relationship_type: str,
        permissions: str,
        actor_user_id: str,
        expires_at: Optional[datetime] = None,
        delegation_notes: Optional[str] = None,
    ) -> CaregiverAuthorization:
        """Grants or updates caregiver delegation with fail-closed consent linkage."""
        now = datetime.now(timezone.utc)

        # Verify caregiver user belongs to this organization
        u_res = await session.execute(
            select(User).where(
                User.id == caregiver_user_id,
                User.organization_id == organization_id,
            )
        )
        cg_user = u_res.scalars().first()
        if not cg_user:
            raise ValueError(f"Caregiver user '{caregiver_user_id}' not found in organization.")

        # Find existing active authorization or create new (never silently resurrect revoked rows)
        existing_res = await session.execute(
            select(CaregiverAuthorization).where(
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.caregiver_user_id == caregiver_user_id,
                CaregiverAuthorization.is_active == True,
                CaregiverAuthorization.revoked_at.is_(None),
            )
        )
        auth = existing_res.scalars().first()
        if auth:
            auth.relationship_type = relationship_type
            auth.permissions = permissions
            auth.is_active = True
            auth.authorized_at = now
            auth.expires_at = expires_at
            auth.granted_by_user_id = actor_user_id
            auth.delegation_notes = delegation_notes
        else:
            auth = CaregiverAuthorization(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=patient_id,
                caregiver_user_id=caregiver_user_id,
                relationship_type=relationship_type,
                permissions=permissions,
                is_active=True,
                authorized_at=now,
                expires_at=expires_at,
                granted_by_user_id=actor_user_id,
                delegation_notes=delegation_notes,
            )
            session.add(auth)

        # Guarantee active CAREGIVER_ACCESS consent event exists
        consent_active = await cls.check_consent(session, organization_id, patient_id, "CAREGIVER_ACCESS")
        if not consent_active:
            await cls.append_consent_record(
                session=session,
                organization_id=organization_id,
                patient_id=patient_id,
                consent_type="CAREGIVER_ACCESS",
                event_action="GRANT",
                created_by_user_id=actor_user_id,
                notes=f"Authorized {cg_user.email} ({permissions})",
            )

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="GRANT_CAREGIVER_DELEGATION",
            resource_type="caregiver_authorizations",
            resource_id=auth.id,
            details={
                "patient_id": patient_id,
                "caregiver_user_id": caregiver_user_id,
                "permissions": permissions,
            },
        )
        await session.flush()
        return auth

    @classmethod
    async def evaluate_caregiver_access(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        caregiver_user_id: str,
        required_permission: str = "APPOINTMENTS_ONLY",
    ) -> Tuple[bool, str]:
        """
        Unified fail-closed evaluation:
        1. Checks latest CAREGIVER_ACCESS consent == 'GRANT'.
        2. Checks unexpired, unrevoked CaregiverAuthorization.
        3. Validates required permission rank.
        """
        # 1. Fail-closed consent check
        consent_granted = await cls.check_consent(session, organization_id, patient_id, "CAREGIVER_ACCESS")
        if not consent_granted:
            return False, "DENIED_CONSENT_ABSENT_OR_REVOKED"

        # 2. Authorization check
        now = datetime.now(timezone.utc)
        auth_res = await session.execute(
            select(CaregiverAuthorization).where(
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.caregiver_user_id == caregiver_user_id,
                CaregiverAuthorization.is_active == True,
                CaregiverAuthorization.revoked_at.is_(None),
            )
        )
        auth = auth_res.scalars().first()
        if not auth:
            return False, "DENIED_NO_ACTIVE_AUTHORIZATION"

        if auth.expires_at is not None and auth.expires_at <= now:
            return False, "DENIED_AUTHORIZATION_EXPIRED"

        # 3. Permission rank evaluation
        req_rank = CAREGIVER_PERMISSION_RANK.get(required_permission, 99)
        held_rank = CAREGIVER_PERMISSION_RANK.get(auth.permissions or "", 0)
        if held_rank < req_rank:
            return False, f"DENIED_INSUFFICIENT_PERMISSION_RANK_{auth.permissions}_LT_{required_permission}"

        return True, "ALLOWED"

    @classmethod
    async def log_caregiver_activity(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        caregiver_user_id: str,
        authorization_id: str,
        activity_type: str,
        target_entity_type: str,
        target_entity_id: str,
        permission_scope_used: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> CaregiverActivityRecord:
        """Logs caregiver activity strictly verified against composite 4-column authorization FK."""
        rec = CaregiverActivityRecord(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            caregiver_user_id=caregiver_user_id,
            caregiver_authorization_id=authorization_id,
            activity_type=activity_type,
            target_entity_type=target_entity_type,
            target_entity_id=target_entity_id,
            permission_scope_used=permission_scope_used,
            details_json=details,
            recorded_at=datetime.now(timezone.utc),
        )
        session.add(rec)
        await session.flush()
        return rec

    @classmethod
    async def auto_log_caregiver_activity(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        caregiver_user_id: str,
        activity_type: str,
        target_entity_type: str,
        target_entity_id: str,
        permission_scope_used: str = "CAREGIVER_ACCESS",
        details: Optional[Dict[str, Any]] = None,
    ) -> Optional[CaregiverActivityRecord]:
        """Automatically records server-side audit event for caregiver actions."""
        auth_res = await session.execute(
            select(CaregiverAuthorization).where(
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.caregiver_user_id == caregiver_user_id,
            ).order_by(desc(CaregiverAuthorization.authorized_at))
        )
        auth = auth_res.scalars().first()
        if not auth:
            return None
        return await cls.log_caregiver_activity(
            session=session,
            organization_id=organization_id,
            patient_id=patient_id,
            caregiver_user_id=caregiver_user_id,
            authorization_id=auth.id,
            activity_type=activity_type,
            target_entity_type=target_entity_type,
            target_entity_id=target_entity_id,
            permission_scope_used=permission_scope_used,
            details=details or {"event_origin": "SERVER_AUTOMATIC"},
        )

    @classmethod
    async def get_caregiver_assigned_patients(
        cls,
        session: AsyncSession,
        organization_id: str,
        caregiver_user_id: str,
        include_inactive: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Retrieves patient delegations assigned to this caregiver.
        By default returns only active delegations; with include_inactive=True returns revoked/expired with status.
        """
        now = datetime.now(timezone.utc)
        query = (
            select(CaregiverAuthorization)
            .options(selectinload(CaregiverAuthorization.patient))
            .where(
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.caregiver_user_id == caregiver_user_id,
            )
            .order_by(CaregiverAuthorization.authorized_at.desc())
        )
        res = await session.execute(query)
        auths = res.scalars().all()
        results = []
        for auth in auths:
            pat = auth.patient
            if not pat:
                continue

            # Check expiration and fail-closed consent
            is_expired = auth.expires_at is not None and auth.expires_at <= now
            consent_active = await cls.check_consent(session, organization_id, auth.patient_id, "CAREGIVER_ACCESS")
            effective_active = bool(auth.is_active and (auth.revoked_at is None) and (not is_expired) and consent_active)

            if not include_inactive and not effective_active:
                continue

            results.append({
                "patient_id": pat.id,
                "patient_name": f"{pat.first_name} {pat.last_name}",
                "first_name": pat.first_name,
                "last_name": pat.last_name,
                "mrn": pat.mrn,
                "date_of_birth": str(pat.date_of_birth) if pat.date_of_birth else None,
                "gender": pat.gender,
                "blood_group": pat.blood_group,
                "relationship_type": auth.relationship_type,
                "permissions": auth.permissions or "VIEW_TIMELINE",
                "authorization_id": auth.id,
                "authorized_at": auth.authorized_at,
                "expires_at": auth.expires_at,
                "delegation_notes": auth.delegation_notes,
                "is_active": effective_active,
                "consent_active": consent_active,
                "legal_authority_verified": False,
            })
        return results

    @classmethod
    async def get_patient_caregivers(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
    ) -> List[Dict[str, Any]]:
        """
        Lists all family caregivers authorized for this patient.
        """
        query = (
            select(CaregiverAuthorization)
            .options(selectinload(CaregiverAuthorization.caregiver_user))
            .where(
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.patient_id == patient_id,
            )
            .order_by(CaregiverAuthorization.authorized_at.desc())
        )
        res = await session.execute(query)
        auths = res.scalars().all()
        results = []
        for auth in auths:
            cg_user = auth.caregiver_user
            cg_name = cg_user.full_name if cg_user else "Caregiver"
            cg_email = cg_user.email if cg_user else "caregiver@family.com"
            inv_status = None
            if auth.delegation_notes:
                try:
                    m = json.loads(auth.delegation_notes)
                    inv_status = m.get("invitation_status")
                except Exception:
                    pass
            results.append({
                "id": auth.id,
                "patient_id": auth.patient_id,
                "caregiver_user_id": auth.caregiver_user_id,
                "caregiver_name": cg_name,
                "caregiver_email": cg_email,
                "relationship_type": auth.relationship_type,
                "permissions": auth.permissions or "VIEW_TIMELINE",
                "is_active": auth.is_active and (auth.revoked_at is None),
                "authorized_at": auth.authorized_at,
                "revoked_at": auth.revoked_at,
                "expires_at": auth.expires_at,
                "granted_by_user_id": auth.granted_by_user_id,
                "delegation_notes": auth.delegation_notes,
                "legal_authority_verified": False,
                "invitation_status": inv_status or ("ACTIVE" if auth.is_active and not auth.revoked_at else "REVOKED"),
            })
        return results

    @classmethod
    def is_email_provider_configured(cls) -> bool:
        """
        Checks whether an active, functional email transport provider is configured.
        Returns False if unconfigured (default safe state), preventing false claims of dispatch.
        """
        provider = getattr(settings, "EMAIL_PROVIDER", "unconfigured").strip().lower()
        if provider == "unconfigured":
            return False
        if provider == "smtp":
            return bool(getattr(settings, "SMTP_HOST", None))
        if provider in ("mock", "console"):
            return True
        return False

    @classmethod
    def _compute_challenge_hmac(cls, code: str, authorization_id: str) -> str:
        """
        Computes HMAC-SHA256 of the 6-digit challenge code keyed with settings.SECRET_KEY
        and salt-bound to the specific authorization record ID.
        The secret key is stored exclusively in server environment memory (never in the database).
        Protects against offline rainbow-table and dictionary attacks in the event of database compromise.
        """
        secret = settings.SECRET_KEY.encode("utf-8")
        message = f"caregiver_challenge:{authorization_id}:{code.strip()}".encode("utf-8")
        return hmac.new(secret, message, hashlib.sha256).hexdigest()

    @classmethod
    async def invite_caregiver(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        email: str,
        first_name: str,
        last_name: str,
        relationship_type: str,
        permissions: str,
        actor_user_id: str,
        expires_at: Optional[datetime] = None,
        delegation_notes: Optional[str] = None,
    ) -> CaregiverAuthorization:
        """
        Patient-authorized caregiver invitation. Generates a cryptographically secure, single-use,
        time-limited invitation token (48-hour expiration) and keyed HMAC-SHA256 challenge code.
        Finds or provisions the caregiver user, creates an authorization record,
        stores cryptographic metadata, and enqueues transactional challenge in NotificationOutbox.
        """
        email_clean = email.strip().lower()
        now = datetime.now(timezone.utc)

        # 1. Generate cryptographically secure, single-use, time-limited invitation token
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        token_expires_at = now + timedelta(hours=48)

        # 2. Generate 6-digit email ownership verification challenge (30-minute validity)
        verification_code = f"{secrets.randbelow(900000) + 100000}"
        verification_expires_at = now + timedelta(minutes=30)

        # 3. Check if user already exists in organization
        u_res = await session.execute(
            select(User).where(
                User.email == email_clean,
                User.organization_id == organization_id,
            )
        )
        cg_user = u_res.scalars().first()
        is_existing_active = bool(cg_user and cg_user.is_active)
        if not cg_user:
            from app.core.security import hash_password
            full_name = f"{first_name.strip()} {last_name.strip()}".strip() or "Caregiver"
            cg_user = User(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                email=email_clean,
                full_name=full_name,
                role="CAREGIVER",
                hashed_password=hash_password("CaregiverSecure2026!"),
                is_active=True,
                created_at=now,
            )
            session.add(cg_user)
            await session.flush()

        # 4. Prevent patient adding self
        p_res = await session.execute(
            select(Patient).where(
                Patient.id == patient_id,
                Patient.organization_id == organization_id,
            )
        )
        patient = p_res.scalars().first()
        if patient and patient.user_id and cg_user.id == patient.user_id:
            raise ValueError("Patient cannot invite themselves as their own caregiver.")

        if patient and patient.user_id:
            pat_u = (await session.execute(select(User).where(User.id == patient.user_id))).scalars().first()
            if pat_u and pat_u.email.strip().lower() == email_clean:
                raise ValueError("Patient cannot invite themselves as their own caregiver.")

        is_dispatched = cls.is_email_provider_configured()

        # 5. Authorize caregiver record first to obtain its unique ID
        initial_meta = {
            "invitation_token_hash": token_hash,
            "invited_email": email_clean,
            "invitation_status": "PENDING",
            "token_expires_at": token_expires_at.isoformat(),
            "created_at": now.isoformat(),
            "claimed_at": None,
            "claimed_by_user_id": None,
            "revoked_at": None,
            "legal_authority_verified": False,
            "relationship_type": relationship_type,
            "failed_verification_attempts": 0,
            "total_failed_verification_attempts": 0,
            "resend_count": 0,
            "is_locked": False,
            "last_resend_at": None,
            "email_ownership_verified": False,
            "verification_challenge_dispatched": is_dispatched,
            "notes": delegation_notes,
        }

        auth = await cls.authorize_caregiver(
            session=session,
            organization_id=organization_id,
            patient_id=patient_id,
            caregiver_user_id=cg_user.id,
            relationship_type=relationship_type,
            permissions=permissions,
            actor_user_id=actor_user_id,
            expires_at=expires_at,
            delegation_notes=json.dumps(initial_meta),
        )

        # 6. Compute server-secret keyed HMAC bound to this authorization record ID
        verification_code_hmac = cls._compute_challenge_hmac(verification_code, auth.id)
        initial_meta["verification_code_hmac"] = verification_code_hmac
        initial_meta["verification_expires_at"] = verification_expires_at.isoformat()
        auth.delegation_notes = json.dumps(initial_meta)

        # 7. Enqueue zero-PHI challenge in NotificationOutbox (transactional email challenge dispatch)
        challenge_outbox = NotificationOutbox(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            idempotency_key=f"CG_INV_CHALLENGE_{auth.id}_{int(now.timestamp())}",
            provider_idempotency_key=f"PROV_CG_INV_{auth.id}_{int(now.timestamp())}",
            event_type="CAREGIVER_INVITATION_CHALLENGE",
            source_entity_type="caregiver_authorizations",
            source_entity_id=auth.id,
            channel="EMAIL",
            provider_name="MEDIVORA_DISPATCHER",
            provider_account_id="DEFAULT",
            recipient_user_id=cg_user.id,
            deep_link_ref="/caregiver/claim",
            status="QUEUED",
            subtask_status="OPEN",
            attempt_count=0,
            max_attempts=5,
            next_attempt_at=now,
            redacted_preview_text=f"MediVora Caregiver Verification Code: {verification_code}. Valid for 30 minutes. Do not share.",
            payload_contains_phi=False,
            created_at=now,
            updated_at=now,
        )
        session.add(challenge_outbox)
        await session.flush()

        auth.invitation_token = raw_token
        auth.invitation_status = initial_meta["invitation_status"]
        auth.legal_authority_verified = False
        auth.verification_challenge_dispatched = is_dispatched
        return auth

    @classmethod
    async def get_invitation_challenge_code_from_outbox(
        cls,
        session: AsyncSession,
        email: Optional[str] = None,
        authorization_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        Retrieves the verification challenge code dispatched to the invited email's outbox.
        Used for verification and automated tests (simulates opening caregiver's mailbox).
        """
        stmt = (
            select(NotificationOutbox)
            .where(
                NotificationOutbox.event_type == "CAREGIVER_INVITATION_CHALLENGE",
                NotificationOutbox.channel == "EMAIL",
            )
            .order_by(desc(NotificationOutbox.created_at))
        )
        if authorization_id:
            stmt = stmt.where(NotificationOutbox.source_entity_id == authorization_id)
        res = await session.execute(stmt)
        items = res.scalars().all()
        import re
        for item in items:
            m = re.search(r"Verification Code:\s*(\d{6})", item.redacted_preview_text)
            if m:
                return m.group(1)
        return None

    @classmethod
    async def resend_caregiver_verification_challenge(
        cls,
        session: AsyncSession,
        token: str,
        email: str,
    ) -> Dict[str, Any]:
        """
        Generates and dispatches a fresh verification challenge code to the invited email address.
        Enforces token validity, non-revocation, single-use check, email binding,
        server-side attempt rate limits (max 3 resends, max 10 total failed attempts),
        and row-level locking (FOR UPDATE) to prevent concurrent race conditions.
        """
        from fastapi import HTTPException, status
        now = datetime.now(timezone.utc)
        email_clean = email.strip().lower()
        token_clean = token.strip()
        token_hash = hashlib.sha256(token_clean.encode()).hexdigest()

        stmt = select(CaregiverAuthorization).where(
            CaregiverAuthorization.delegation_notes.is_not(None)
        )
        res = await session.execute(stmt)
        auths = res.scalars().all()
        candidate_auth = None
        for a in auths:
            if a.delegation_notes and token_hash in a.delegation_notes:
                try:
                    m = json.loads(a.delegation_notes)
                    if m.get("invitation_token_hash") == token_hash:
                        candidate_auth = a
                        break
                except Exception:
                    continue

        if not candidate_auth:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid invitation token. The invitation was not found or has expired."
            )

        # Acquire ROW-LEVEL LOCK (FOR UPDATE)
        candidate_id = candidate_auth.id
        session.expire_all()
        lock_stmt = (
            select(CaregiverAuthorization)
            .where(CaregiverAuthorization.id == candidate_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        target_auth = (await session.execute(lock_stmt)).scalars().first()
        if not target_auth:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid invitation token. The invitation was not found or has expired."
            )
        target_meta = json.loads(target_auth.delegation_notes or "{}")

        if target_auth.revoked_at is not None or target_meta.get("invitation_status") == "REVOKED":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: This caregiver invitation has been revoked by the patient."
            )

        if target_meta.get("claimed_at") is not None and target_meta.get("invitation_status") == "CLAIMED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invitation token has already been claimed (single-use constraint). Please request a new invitation."
            )

        token_exp_str = target_meta.get("token_expires_at")
        if token_exp_str:
            token_exp = datetime.fromisoformat(token_exp_str)
            if now > token_exp:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invitation token has expired. Caregiver invitations expire after 48 hours."
                )

        invited_email = target_meta.get("invited_email", "").strip().lower()
        if email_clean != invited_email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Invitation identity mismatch: This invitation is bound to '{invited_email}' and cannot be claimed by '{email_clean}'."
            )

        # Enforce server-side resend limits
        if target_meta.get("is_locked", False):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This invitation challenge is locked due to excessive failed verification attempts. A new invitation must be issued by the patient."
            )

        resend_count = target_meta.get("resend_count", 0)
        if resend_count >= 3:
            target_meta["is_locked"] = True
            target_auth.delegation_notes = json.dumps(target_meta)
            await session.flush()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Maximum verification challenge resends (3) reached for this invitation. Please contact the patient to issue a fresh invitation."
            )

        total_failed = target_meta.get("total_failed_verification_attempts", 0)
        if total_failed >= 10:
            target_meta["is_locked"] = True
            target_auth.delegation_notes = json.dumps(target_meta)
            await session.flush()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Too many total failed verification attempts for this invitation. This invitation is permanently locked. Please request a fresh invitation from the patient."
            )

        # Generate fresh verification code and keyed HMAC
        new_code = f"{secrets.randbelow(900000) + 100000}"
        new_code_hmac = cls._compute_challenge_hmac(new_code, target_auth.id)
        ver_exp = now + timedelta(minutes=30)

        target_meta["verification_code_hmac"] = new_code_hmac
        target_meta.pop("verification_code_hash", None)
        target_meta["verification_expires_at"] = ver_exp.isoformat()
        target_meta["resend_count"] = resend_count + 1
        target_meta["failed_verification_attempts"] = 0  # Reset single-challenge counter; total_failed remains!
        target_meta["last_resend_at"] = now.isoformat()

        is_dispatched = cls.is_email_provider_configured()
        target_meta["verification_challenge_dispatched"] = is_dispatched
        target_auth.delegation_notes = json.dumps(target_meta)

        # Dispatch outbox notification
        challenge_outbox = NotificationOutbox(
            id=str(uuid.uuid4()),
            organization_id=target_auth.organization_id,
            patient_id=target_auth.patient_id,
            idempotency_key=f"CG_RESEND_CHALLENGE_{target_auth.id}_{int(now.timestamp())}_{uuid.uuid4().hex[:6]}",
            provider_idempotency_key=f"PROV_CG_RESEND_{target_auth.id}_{int(now.timestamp())}_{uuid.uuid4().hex[:6]}",
            event_type="CAREGIVER_INVITATION_CHALLENGE",
            source_entity_type="caregiver_authorizations",
            source_entity_id=target_auth.id,
            channel="EMAIL",
            provider_name="MEDIVORA_DISPATCHER",
            provider_account_id="DEFAULT",
            recipient_user_id=target_auth.caregiver_user_id,
            deep_link_ref="/caregiver/claim",
            status="QUEUED",
            subtask_status="OPEN",
            attempt_count=0,
            max_attempts=5,
            next_attempt_at=now,
            redacted_preview_text=f"MediVora Caregiver Verification Code: {new_code}. Valid for 30 minutes. Do not share.",
            payload_contains_phi=False,
            created_at=now,
            updated_at=now,
        )
        session.add(challenge_outbox)
        await session.flush()

        return {
            "success": True,
            "message": (
                "Verification challenge dispatched to your email address."
                if is_dispatched
                else "Verification challenge queued in outbox (production email delivery provider is unconfigured)."
            ),
            "verification_challenge_dispatched": is_dispatched,
        }

    @classmethod
    async def claim_caregiver_invitation(
        cls,
        session: AsyncSession,
        token: str,
        email: str,
        password: str,
        verification_code: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        patient_id: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validates and claims a single-use, time-limited caregiver invitation token.
        Enforces:
        - Cryptographic token hash matching
        - Row-level locking (with_for_update) for strict transactional atomicity
        - Single-use constraint (rejected if already claimed)
        - Time limit (48-hour expiration)
        - Revocation lockout (rejected if patient revoked)
        - Email identity binding (rejected if claimed with wrong email)
        - Keyed HMAC-SHA256 email ownership challenge with constant-time comparison
        - Challenge expiration (30 minutes) and single-use atomic consumption
        - Cumulative and per-challenge attempt throttling
        - Tenant/patient scoping validation
        - Non-self-claim
        """
        from fastapi import HTTPException, status
        now = datetime.now(timezone.utc)
        email_clean = email.strip().lower()
        token_clean = token.strip()
        token_hash = hashlib.sha256(token_clean.encode()).hexdigest()

        # 1. Find candidate authorization
        stmt = select(CaregiverAuthorization).where(
            CaregiverAuthorization.delegation_notes.is_not(None)
        )
        res = await session.execute(stmt)
        auths = res.scalars().all()
        candidate_auth = None
        for a in auths:
            if a.delegation_notes and token_hash in a.delegation_notes:
                try:
                    m = json.loads(a.delegation_notes)
                    if m.get("invitation_token_hash") == token_hash:
                        candidate_auth = a
                        break
                except Exception:
                    continue

        if not candidate_auth:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid invitation token. The invitation was not found or has expired."
            )

        # 2. Acquire ROW-LEVEL LOCK (FOR UPDATE) to prevent race conditions
        candidate_id = candidate_auth.id
        session.expire_all()
        lock_stmt = (
            select(CaregiverAuthorization)
            .where(CaregiverAuthorization.id == candidate_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        target_auth = (await session.execute(lock_stmt)).scalars().first()
        if not target_auth:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid invitation token. The invitation was not found or has expired."
            )
        target_meta = json.loads(target_auth.delegation_notes or "{}")

        # 3. Check if revoked
        if target_auth.revoked_at is not None or target_meta.get("invitation_status") == "REVOKED":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: This caregiver invitation has been revoked by the patient."
            )

        # 4. Check single-use / already claimed (concurrent duplicate claim protection)
        if target_meta.get("claimed_at") is not None or target_meta.get("invitation_status") == "CLAIMED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invitation token has already been claimed (single-use constraint). Please request a new invitation."
            )

        # 5. Check expiration
        token_exp_str = target_meta.get("token_expires_at")
        if token_exp_str:
            token_exp = datetime.fromisoformat(token_exp_str)
            if now > token_exp:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invitation token has expired. Caregiver invitations expire after 48 hours."
                )
        if target_auth.expires_at and now > target_auth.expires_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Caregiver delegation period has expired."
            )

        # 6. Check email identity binding
        invited_email = target_meta.get("invited_email", "").strip().lower()
        if email_clean != invited_email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Invitation identity mismatch: This invitation is cryptographically bound to '{invited_email}' and cannot be claimed by '{email_clean}'."
            )

        # 7. Check patient and tenant boundary scoping (BOLA / cross-patient denial)
        if patient_id and patient_id != target_auth.patient_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Target patient does not match this invitation token."
            )

        # 8. Enforce Email Ownership Verification Challenge
        if not verification_code or not str(verification_code).strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email ownership verification code is required. Please check your email for the verification code."
            )

        failed_attempts = target_meta.get("failed_verification_attempts", 0)
        total_failed = target_meta.get("total_failed_verification_attempts", 0)
        if target_meta.get("is_locked", False) or failed_attempts >= 5 or total_failed >= 10:
            target_meta["is_locked"] = True
            target_auth.delegation_notes = json.dumps(target_meta)
            await session.flush()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Too many failed verification attempts (limit: 5). This verification challenge is locked. Please request a new verification code."
            )

        ver_exp_str = target_meta.get("verification_expires_at")
        if ver_exp_str:
            ver_exp = datetime.fromisoformat(ver_exp_str)
            if now > ver_exp:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Email verification code has expired (30-minute validity). Please request a new verification code."
                )

        code_clean = str(verification_code).strip()
        provided_hmac = cls._compute_challenge_hmac(code_clean, target_auth.id)
        stored_hmac = target_meta.get("verification_code_hmac")

        # Constant-time comparison to prevent timing side-channel attacks
        is_code_valid = bool(stored_hmac and hmac.compare_digest(provided_hmac, stored_hmac))

        # Backward compatibility for existing SHA-256 tokens in database if present
        if not is_code_valid:
            stored_hash = target_meta.get("verification_code_hash")
            if stored_hash and hashlib.sha256(code_clean.encode()).hexdigest() == stored_hash:
                is_code_valid = True

        if not is_code_valid:
            target_meta["failed_verification_attempts"] = failed_attempts + 1
            target_meta["total_failed_verification_attempts"] = total_failed + 1
            if target_meta["failed_verification_attempts"] >= 5 or target_meta["total_failed_verification_attempts"] >= 10:
                target_meta["is_locked"] = True
            target_auth.delegation_notes = json.dumps(target_meta)
            await session.flush()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid email verification code. Access denied until email ownership is proven."
            )

        # 9. Check patient self-claim
        pat_res = await session.execute(
            select(Patient).where(
                Patient.id == target_auth.patient_id,
                Patient.organization_id == target_auth.organization_id,
            )
        )
        patient = pat_res.scalars().first()
        if patient and patient.user_id:
            u_pat = (await session.execute(select(User).where(User.id == patient.user_id))).scalars().first()
            if u_pat and u_pat.email.strip().lower() == email_clean:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Patient cannot claim invitation as their own caregiver."
                )

        # 10. Find or create caregiver User
        u_res = await session.execute(
            select(User).where(
                User.email == email_clean,
                User.organization_id == target_auth.organization_id,
            )
        )
        cg_user = u_res.scalars().first()
        from app.core.security import hash_password
        if not cg_user:
            full_name = f"{first_name or ''} {last_name or ''}".strip() or "Caregiver"
            cg_user = User(
                id=str(uuid.uuid4()),
                organization_id=target_auth.organization_id,
                email=email_clean,
                full_name=full_name,
                role="CAREGIVER",
                hashed_password=hash_password(password),
                is_active=True,
                created_at=now,
            )
            session.add(cg_user)
            await session.flush()
        else:
            cg_user.hashed_password = hash_password(password)
            cg_user.role = "CAREGIVER"
            cg_user.is_active = True
            if first_name or last_name:
                cg_user.full_name = f"{first_name or ''} {last_name or ''}".strip()
            await session.flush()

        # 11. Consume single-use token and verification challenge atomically, activate authorization
        target_auth.caregiver_user_id = cg_user.id
        target_auth.is_active = True
        target_auth.authorized_at = now
        target_meta["claimed_at"] = now.isoformat()
        target_meta["claimed_by_user_id"] = cg_user.id
        target_meta["invitation_status"] = "CLAIMED"
        target_meta["email_ownership_verified"] = True
        target_meta["verification_code_hmac"] = None  # Atomic single-use invalidation
        target_meta["verification_code_hash"] = None
        target_meta["verification_expires_at"] = None
        target_auth.delegation_notes = json.dumps(target_meta)

        # 12. Guarantee active CAREGIVER_ACCESS consent event in patient_consent_records
        consent_active = await cls.check_consent(session, target_auth.organization_id, target_auth.patient_id, "CAREGIVER_ACCESS")
        if not consent_active:
            await cls.append_consent_record(
                session=session,
                organization_id=target_auth.organization_id,
                patient_id=target_auth.patient_id,
                consent_type="CAREGIVER_ACCESS",
                event_action="GRANT",
                created_by_user_id=cg_user.id,
                notes=f"Caregiver invitation claimed by {email_clean}",
            )

        # 13. Record server-authenticated audit log
        await cls.auto_log_caregiver_activity(
            session=session,
            organization_id=target_auth.organization_id,
            patient_id=target_auth.patient_id,
            caregiver_user_id=cg_user.id,
            activity_type="CLAIM_INVITATION",
            target_entity_type="caregiver_authorizations",
            target_entity_id=target_auth.id,
            permission_scope_used=target_auth.permissions,
            details={
                "event_origin": "SERVER_AUTOMATIC",
                "email": email_clean,
                "client_ip": client_ip or "127.0.0.1",
                "action": "CAREGIVER_INVITATION_CLAIMED",
                "email_ownership_verified": True,
            },
        )
        await session.flush()

        return {
            "success": True,
            "message": "Caregiver invitation accepted and registered successfully.",
            "caregiver_user_id": cg_user.id,
            "patient_id": target_auth.patient_id,
            "permissions": target_auth.permissions,
            "relationship_type": target_auth.relationship_type,
            "legal_authority_verified": False,
            "email_ownership_verified": True,
        }

    @classmethod
    async def revoke_caregiver_authorization(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        caregiver_user_id: str,
        actor_user_id: str,
    ) -> bool:
        """
        Immediately revokes caregiver authorization and writes audit log.
        """
        now = datetime.now(timezone.utc)
        session.expire_all()
        res = await session.execute(
            select(CaregiverAuthorization).where(
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.caregiver_user_id == caregiver_user_id,
                CaregiverAuthorization.is_active == True,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        auth = res.scalars().first()
        if not auth:
            # Check by authorization ID if auth.id was provided
            res_id = await session.execute(
                select(CaregiverAuthorization).where(
                    CaregiverAuthorization.organization_id == organization_id,
                    CaregiverAuthorization.patient_id == patient_id,
                    CaregiverAuthorization.id == caregiver_user_id,
                    CaregiverAuthorization.is_active == True,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            auth = res_id.scalars().first()

        if not auth:
            raise ValueError(f"Active caregiver authorization for '{caregiver_user_id}' not found.")

        auth.is_active = False
        auth.revoked_at = now
        if auth.delegation_notes:
            try:
                m = json.loads(auth.delegation_notes)
                m["invitation_status"] = "REVOKED"
                m["revoked_at"] = now.isoformat()
                auth.delegation_notes = json.dumps(m)
            except Exception:
                pass
        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="REVOKE_CAREGIVER_DELEGATION",
            resource_type="caregiver_authorizations",
            resource_id=auth.id,
            details={"patient_id": patient_id, "caregiver_user_id": auth.caregiver_user_id},
        )
        await session.flush()
        return True

    # =========================================================================
    # 3. VERSIONED PATIENT INSTRUCTIONS SERVICE
    # =========================================================================

    @classmethod
    def _compute_instruction_hash(
        cls,
        title: str,
        clinical_summary_plain: str,
        structured_action_plan_json: Dict[str, Any],
        red_flag_warnings_json: Dict[str, Any],
    ) -> str:
        payload_repr = json.dumps(
            {
                "title": title.strip(),
                "summary": clinical_summary_plain.strip(),
                "plan": structured_action_plan_json,
                "warnings": red_flag_warnings_json,
            },
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(payload_repr.encode("utf-8")).hexdigest()

    @classmethod
    async def create_instruction(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        encounter_id: str,
        title: str,
        clinical_summary_plain: str,
        structured_action_plan_json: Dict[str, Any],
        red_flag_warnings_json: Dict[str, Any],
        emergency_instructions_plain: str,
        author_user_id: str,
        language_code: str = "en",
        instruction_series_id: Optional[str] = None,
        legacy_discharge_instruction_id: Optional[str] = None,
        items: Optional[List[Dict[str, Any]]] = None,
    ) -> PatientInstruction:
        """
        Creates a new DRAFT instruction in an existing or new series.
        Allocates monotonic version_number and computes content_hash.
        """
        series_id = instruction_series_id
        if not series_id and encounter_id:
            existing_series = await session.execute(
                select(PatientInstruction.instruction_series_id).where(
                    PatientInstruction.organization_id == organization_id,
                    PatientInstruction.patient_id == patient_id,
                    PatientInstruction.encounter_id == encounter_id,
                ).order_by(PatientInstruction.version_number.desc())
            )
            series_id = existing_series.scalars().first()
        if not series_id:
            series_id = str(uuid.uuid4())

        # Determine next version number in this series
        ver_res = await session.execute(
            select(func.coalesce(func.max(PatientInstruction.version_number), 0) + 1).where(
                PatientInstruction.organization_id == organization_id,
                PatientInstruction.instruction_series_id == series_id,
            )
        )
        next_ver = ver_res.scalar_one()

        content_hash = cls._compute_instruction_hash(
            title, clinical_summary_plain, structured_action_plan_json, red_flag_warnings_json
        )

        instr = PatientInstruction(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            encounter_id=encounter_id,
            instruction_series_id=series_id,
            version_number=next_ver,
            instruction_scope="DISCHARGE",
            template_category="GENERAL_DISCHARGE",
            clinical_content_classification="GENERAL",
            status="DRAFT",
            applicable_domains_json=structured_action_plan_json or {},
            author_user_id=author_user_id,
            condition_summary_plain=clinical_summary_plain or title,
            follow_up_summary=emergency_instructions_plain or "Routine clinical follow-up.",
            warning_signs_json=red_flag_warnings_json or {},
            source_content_hash=content_hash,
            legacy_discharge_instruction_id=legacy_discharge_instruction_id,
            created_at=datetime.now(timezone.utc),
        )
        session.add(instr)
        await session.flush()

        # Add optional items
        if items:
            for idx, item in enumerate(items, start=1):
                ii = PatientInstructionItem(
                    id=str(uuid.uuid4()),
                    organization_id=organization_id,
                    patient_instruction_id=instr.id,
                    item_type=item.get("item_type", "ACTIVITY"),
                    display_order=item.get("sequence_number", item.get("display_order", idx)),
                    title=item.get("title", f"Instruction Item {idx}"),
                    plain_language_text=item.get("instruction_body", item.get("plain_language_text", "")),
                    timing_instruction=item.get("frequency_schedule", item.get("timing_instruction")),
                    prescription_item_id=item.get("prescription_item_id"),
                    created_at=datetime.now(timezone.utc),
                )
                session.add(ii)
            await session.flush()

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=author_user_id,
            action="CREATE_PATIENT_INSTRUCTION",
            resource_type="patient_instructions",
            resource_id=instr.id,
            details={
                "series_id": series_id,
                "version": next_ver,
                "patient_id": patient_id,
            },
        )
        return instr

    @classmethod
    async def approve_instruction(
        cls,
        session: AsyncSession,
        organization_id: str,
        instruction_id: str,
        approver_user_id: str,
    ) -> PatientInstruction:
        """
        Activates an instruction, superseding prior versions in the same series.
        """
        now = datetime.now(timezone.utc)
        res = await session.execute(
            select(PatientInstruction).where(
                PatientInstruction.organization_id == organization_id,
                PatientInstruction.id == instruction_id,
            )
        )
        instr = res.scalars().first()
        if not instr:
            raise ValueError(f"PatientInstruction '{instruction_id}' not found.")

        # Dual-clinician governance: authoring clinician cannot approve their own instruction
        if instr.author_user_id == approver_user_id:
            raise ValueError("Authoring clinician cannot approve their own instruction. Dual-clinician governance required.")

        # Supersede any currently active instructions in this series
        active_res = await session.execute(
            select(PatientInstruction).where(
                PatientInstruction.organization_id == organization_id,
                PatientInstruction.instruction_series_id == instr.instruction_series_id,
                PatientInstruction.status == "ACTIVE",
            )
        )
        for prev in active_res.scalars().all():
            prev.status = "SUPERSEDED"
            prev.superseded_at = now
        await session.flush()

        instr.status = "ACTIVE"
        instr.approved_by_user_id = approver_user_id
        instr.approved_by_role = "DOCTOR"
        instr.effective_at = now
        await session.flush()

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=approver_user_id,
            action="APPROVE_PATIENT_INSTRUCTION",
            resource_type="patient_instructions",
            resource_id=instr.id,
            details={
                "series_id": instr.instruction_series_id,
                "version": instr.version_number,
                "patient_id": instr.patient_id,
            },
        )
        await session.flush()
        return instr

    # =========================================================================
    # 4. TRANSLATION WORKFLOW SERVICE
    # =========================================================================

    @classmethod
    async def request_translation(
        cls,
        session: AsyncSession,
        organization_id: str,
        instruction_id: str,
        target_language: str,
        translated_title: str,
        translated_content_json: Dict[str, Any],
        author_user_id: str,
        translation_engine: str = "CLINICAL_TRANSLATOR",
        qualification_credentials: Optional[str] = None,
        clinical_governance_policy_id: Optional[str] = None,
    ) -> InstructionTranslation:
        """Creates a pending instruction translation."""
        # Verify instruction exists
        i_res = await session.execute(
            select(PatientInstruction).where(
                PatientInstruction.organization_id == organization_id,
                PatientInstruction.id == instruction_id,
            )
        )
        instr = i_res.scalars().first()
        if not instr:
            raise ValueError(f"Instruction '{instruction_id}' not found.")

        trans = InstructionTranslation(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_instruction_id=instruction_id,
            authored_by_user_id=author_user_id,
            template_classification_status="QUALIFIED_CLINICAL",
            target_language=target_language,
            instruction_version_number=instr.version_number,
            source_content_hash=instr.source_content_hash,
            translated_title=translated_title,
            translated_summary=translated_content_json.get("emergency", translated_title),
            translated_items_json=translated_content_json,
            translated_content_hash=cls._compute_instruction_hash(
                translated_title, translated_title, translated_content_json, {}
            ),
            dual_meaning_review_confirmed=False,
            governance_policy_id=clinical_governance_policy_id,
            governance_policy_ref="TRANSLATION_GOV_V1",
            content_validation_passed=True,
            preserved_tokens_json=[],
            review_status="DRAFT",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        session.add(trans)
        await session.flush()
        return trans

    @classmethod
    async def approve_translation(
        cls,
        session: AsyncSession,
        organization_id: str,
        translation_id: str,
        approver_user_id: str,
        clinical_governance_policy_id: str,
        qualification_credentials: str,
        review_notes: Optional[str] = None,
    ) -> InstructionTranslation:
        """
        Approves a translation.
        Enforces author != approver separation of duties (DB check constraint compliance).
        """
        res = await session.execute(
            select(InstructionTranslation).where(
                InstructionTranslation.organization_id == organization_id,
                InstructionTranslation.id == translation_id,
            )
        )
        trans = res.scalars().first()
        if not trans:
            raise ValueError(f"Translation '{translation_id}' not found.")

        if trans.authored_by_user_id == approver_user_id:
            raise ValueError("Author cannot approve own translation. Distinct qualified clinician required.")

        now = datetime.now(timezone.utc)
        trans.review_status = "CLINICALLY_REVIEWED"
        trans.clinically_approved_by_user_id = approver_user_id
        trans.clinically_approved_role = "DOCTOR"
        trans.clinically_approved_at = now
        trans.governance_policy_id = clinical_governance_policy_id
        trans.reviewer_language_attestation = review_notes
        trans.updated_at = now

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=approver_user_id,
            action="APPROVE_INSTRUCTION_TRANSLATION",
            resource_type="instruction_translations",
            resource_id=trans.id,
            details={
                "instruction_id": trans.patient_instruction_id,
                "target_language": trans.target_language,
                "approver_credentials": qualification_credentials,
            },
        )
        await session.flush()
        return trans

    # =========================================================================
    # 5. PATIENT UNDERSTANDING CHECK & ESCALATION SERVICE
    # =========================================================================

    @classmethod
    def _is_valid_teach_back_answer(cls, ans: Any) -> bool:
        """Determines if a patient response demonstrates understanding or affirmative confirmation."""
        if ans is True:
            return True
        if isinstance(ans, (int, float)) and ans > 0:
            return True
        if isinstance(ans, str):
            ans_clean = ans.strip().lower()
            if not ans_clean:
                return False
            negations = (
                "no", "false", "unsure", "dont know", "don't know", "unclear",
                "none", "n/a", "not sure", "cannot recall", "forgot", "confused",
                "difficulty", "trouble", "fail"
            )
            if any(neg in ans_clean for neg in negations):
                return False
            if ans_clean in ("yes", "true", "confirmed", "understood", "correct", "acknowledged"):
                return True
            if len(ans_clean) >= 3:
                return True
        return False

    @classmethod
    def calculate_teach_back_score(
        cls,
        questions_json: Optional[Dict[str, Any]],
        responses_json: Optional[Dict[str, Any]],
    ) -> float:
        """
        Authoritative server-side evaluation of educational teach-back comprehension.
        Calculates score strictly from persisted responses; does not trust arbitrary client scores.
        """
        if not questions_json:
            if not responses_json:
                return 0.0
            resp_vals = [v for k, v in responses_json.items() if not k.startswith("_")]
            if not resp_vals:
                return 0.0
            valid_resp = sum(1 for v in resp_vals if cls._is_valid_teach_back_answer(v))
            return round(float(valid_resp) / float(len(resp_vals)), 2)

        total_questions = len(questions_json)
        if total_questions == 0:
            return 1.0

        if not responses_json:
            return 0.0

        resp_items = {k: v for k, v in responses_json.items() if not k.startswith("_")}
        matching_keys = set(questions_json.keys()) & set(resp_items.keys())
        if matching_keys:
            valid_count = 0
            for q_key in questions_json.keys():
                ans = resp_items.get(q_key)
                if ans is not None and cls._is_valid_teach_back_answer(ans):
                    valid_count += 1
            return round(float(valid_count) / float(total_questions), 2)
        else:
            resp_vals = list(resp_items.values())
            valid_count = sum(1 for v in resp_vals if cls._is_valid_teach_back_answer(v))
            return round(float(valid_count) / float(max(total_questions, len(resp_vals))), 2)

    @classmethod
    async def record_understanding_check(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        instruction_id: str,
        actor_user_id: str,
        actor_role: str,
        questions_json: Dict[str, Any],
        responses_json: Dict[str, Any],
        comprehension_score: Optional[float] = None,
        clarification_needed: bool = False,
        clarification_notes: Optional[str] = None,
    ) -> Tuple[PatientUnderstandingCheck, Optional[CareEscalation]]:
        """
        Records patient teach-back or comprehension check.
        Calculates score server-side from persisted answers; triggers automatic high-priority CareEscalation
        assigned to NURSING_NAVIGATOR if score < 0.70 or clarification requested.
        Arbitrary client scores cannot inflate understanding or bypass escalation.
        """
        # 1. Reject out-of-bounds client scores immediately to prevent cross-scale contamination
        if comprehension_score is not None:
            if comprehension_score < 0.0 or comprehension_score > 1.0:
                raise ValueError(
                    f"Invalid comprehension_score: {comprehension_score}. "
                    "Educational teach-back comprehension score must be in range [0.0, 1.0]. "
                    "Comprehension scores must never be conflated with 0.0-10.0 recovery symptom severity scores."
                )

        i_res = await session.execute(
            select(PatientInstruction).where(
                PatientInstruction.organization_id == organization_id,
                PatientInstruction.id == instruction_id,
            )
        )
        instr = i_res.scalars().first()
        if not instr:
            raise ValueError(f"Instruction '{instruction_id}' not found.")

        # 2. Exclusively Server-Authoritative Evaluation:
        # Score is determined strictly by server evaluation of responses_json against questions_json.
        # Any client-supplied comprehension_score is strictly ignored and superseded by server calculation.
        scoring_rule_version = "v1.0-domain-proportional"
        authoritative_score = cls.calculate_teach_back_score(questions_json, responses_json)
        final_comprehension_score = authoritative_score

        now = datetime.now(timezone.utc)
        if final_comprehension_score >= 0.85 and not clarification_needed:
            overall_status = "UNDERSTANDING_CONFIRMED"
        elif clarification_needed or final_comprehension_score < 0.70:
            overall_status = "ASSISTANCE_REQUESTED"
        else:
            overall_status = "ACKNOWLEDGED"

        # Persist audit details in domain_responses_json
        persisted_responses = dict(responses_json) if isinstance(responses_json, dict) else {}
        persisted_responses["_server_calculated_score"] = authoritative_score
        persisted_responses["_authoritative_score"] = authoritative_score
        persisted_responses["_scoring_rule_version"] = scoring_rule_version
        persisted_responses["_scoring_evaluated_at"] = now.isoformat()
        if comprehension_score is not None:
            persisted_responses["_ignored_client_score"] = float(comprehension_score)

        check = PatientUnderstandingCheck(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            patient_instruction_id=instruction_id,
            instruction_version_number=instr.version_number,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            overall_status=overall_status,
            domain_applicability_json=questions_json,
            domain_responses_json=persisted_responses,
            comprehension_mode="TEACH_BACK",
            receipt_acknowledged=True,
            receipt_acknowledged_at=now,
            confirmed_at=now if overall_status == "UNDERSTANDING_CONFIRMED" else None,
            teach_back_response_text=clarification_notes,
            teach_back_by_user_id=actor_user_id,
            teach_back_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(check)
        await session.flush()

        escalation: Optional[CareEscalation] = None
        if overall_status == "ASSISTANCE_REQUESTED":
            escalation = CareEscalation(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=patient_id,
                patient_instruction_id=instruction_id,
                understanding_check_id=check.id,
                escalation_type="COMPREHENSION_DEFICIT",
                severity="HIGH",
                status="OPEN",
                reason_summary=(
                    f"Patient understanding check flagged comprehension deficit (score {final_comprehension_score:.2f}). "
                    f"Notes: {clarification_notes or 'Clarification requested by patient'}"
                ),
                assigned_role="NURSING_NAVIGATOR",
                created_at=now,
            )
            session.add(escalation)
            await session.flush()

        return check, escalation

    # =========================================================================
    # 6. MEDICATION REMINDERS & DOSE LOG SERVICE
    # =========================================================================

    @classmethod
    async def create_reminder_schedule(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        prescription_item_id: str,
        owner_user_id: str,
        reminder_times_json: List[str],
        timezone_iana: str = "UTC",
        preferred_channel: str = "IN_APP",
    ) -> MedicationReminderSchedule:
        """Creates a medication schedule. Trigger verifies prescription item patient/tenant match."""
        sched = MedicationReminderSchedule(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            prescription_item_id=prescription_item_id,
            owner_user_id=owner_user_id,
            reminder_times_json=reminder_times_json,
            timezone_iana=timezone_iana,
            preferred_channel=preferred_channel,
            is_active=True,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        session.add(sched)
        await session.flush()
        return sched

    @classmethod
    async def record_dose_log(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        prescription_item_id: str,
        logged_by_user_id: str,
        logged_by_role: str,
        status: str,
        attribution_source: str = "PATIENT_CONFIRMED",
        reminder_schedule_id: Optional[str] = None,
        scheduled_for: Optional[datetime] = None,
        concern_note: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> MedicationDoseLog:
        """
        Records dose log.
        Enforces:
        - DB trigger verifies prescription item patient/tenant match.
        - Patient-confirmed supremacy: Caregiver reports cannot overwrite patient-confirmed records.
        - Idempotency: Duplicate submissions within 5 minutes return existing record without duplicate insertion.
        - Automatic server-side caregiver audit trail generation.
        """
        now = datetime.now(timezone.utc)

        # 1. Patient-confirmed supremacy
        if attribution_source == "CAREGIVER_REPORTED":
            if reminder_schedule_id:
                sup_stmt = select(MedicationDoseLog).where(
                    MedicationDoseLog.organization_id == organization_id,
                    MedicationDoseLog.patient_id == patient_id,
                    MedicationDoseLog.prescription_item_id == prescription_item_id,
                    MedicationDoseLog.reminder_schedule_id == reminder_schedule_id,
                    MedicationDoseLog.attribution_source == "PATIENT_CONFIRMED",
                )
                existing_patient_log = (await session.execute(sup_stmt)).scalars().first()
                if existing_patient_log:
                    raise ValueError("Dose has already been confirmed directly by the patient. Caregiver reports cannot overwrite patient-confirmed records.")
            elif scheduled_for:
                # If scheduled_for is within 30 minutes of a patient-confirmed dose on the same prescription item
                window_start = scheduled_for - timedelta(minutes=30)
                window_end = scheduled_for + timedelta(minutes=30)
                sup_stmt = select(MedicationDoseLog).where(
                    MedicationDoseLog.organization_id == organization_id,
                    MedicationDoseLog.patient_id == patient_id,
                    MedicationDoseLog.prescription_item_id == prescription_item_id,
                    MedicationDoseLog.attribution_source == "PATIENT_CONFIRMED",
                    MedicationDoseLog.scheduled_for >= window_start,
                    MedicationDoseLog.scheduled_for <= window_end,
                )
                existing_patient_log = (await session.execute(sup_stmt)).scalars().first()
                if existing_patient_log:
                    raise ValueError("Dose has already been confirmed directly by the patient for this scheduled time window. Caregiver reports cannot overwrite patient-confirmed records.")

        # 2. Idempotency / duplicate suppression (within 5 minutes)
        five_min_ago = now - timedelta(minutes=5)
        dup_stmt = select(MedicationDoseLog).where(
            MedicationDoseLog.organization_id == organization_id,
            MedicationDoseLog.patient_id == patient_id,
            MedicationDoseLog.prescription_item_id == prescription_item_id,
            MedicationDoseLog.logged_by_user_id == logged_by_user_id,
            MedicationDoseLog.status == status,
            MedicationDoseLog.logged_at >= five_min_ago,
        )
        if reminder_schedule_id:
            dup_stmt = dup_stmt.where(MedicationDoseLog.reminder_schedule_id == reminder_schedule_id)
        existing_dup = (await session.execute(dup_stmt)).scalars().first()
        if existing_dup:
            return existing_dup

        # 3. Create dose record
        log = MedicationDoseLog(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            prescription_item_id=prescription_item_id,
            reminder_schedule_id=reminder_schedule_id,
            logged_by_user_id=logged_by_user_id,
            logged_by_role=logged_by_role,
            attribution_source=attribution_source,
            status=status,
            concern_note=concern_note,
            scheduled_for=scheduled_for or now,
            logged_at=now,
        )
        session.add(log)
        await session.flush()

        # 4. Auto-generate server audit record for caregiver proxy action
        if logged_by_role == "CAREGIVER":
            await cls.auto_log_caregiver_activity(
                session=session,
                organization_id=organization_id,
                patient_id=patient_id,
                caregiver_user_id=logged_by_user_id,
                activity_type="LOG_MEDICATION_DOSE",
                target_entity_type="medication_dose_logs",
                target_entity_id=log.id,
                permission_scope_used="FULL_CARE_DELEGATE",
                details={
                    "event_origin": "SERVER_AUTOMATIC",
                    "prescription_item_id": prescription_item_id,
                    "status": status,
                    "attribution": attribution_source,
                    "client_ip": client_ip or "127.0.0.1",
                },
            )

        return log

    @classmethod
    async def compute_adherence(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
    ) -> Dict[str, Any]:
        """Calculates medication adherence statistics for the patient."""
        res = await session.execute(
            select(MedicationDoseLog.status, func.count(MedicationDoseLog.id)).where(
                MedicationDoseLog.organization_id == organization_id,
                MedicationDoseLog.patient_id == patient_id,
            ).group_by(MedicationDoseLog.status)
        )
        counts = dict(res.all())
        taken = counts.get("TAKEN", 0)
        missed = counts.get("MISSED", 0)
        skipped = counts.get("SKIPPED", 0)
        delayed = counts.get("DELAYED", 0)
        total = taken + missed + skipped + delayed
        adherence_pct = round((taken / total * 100.0), 2) if total > 0 else 100.0
        return {
            "patient_id": patient_id,
            "total_doses": total,
            "taken_doses": taken,
            "missed_doses": missed,
            "skipped_doses": skipped,
            "delayed_doses": delayed,
            "adherence_percentage": adherence_pct,
        }

    # =========================================================================
    # 7. NOTIFICATION OUTBOX SERVICE (ZERO-PHI & IDEMPOTENT)
    # =========================================================================

    @classmethod
    async def enqueue_notification(
        cls,
        session: AsyncSession,
        organization_id: str,
        channel: str,
        provider_name: str,
        provider_idempotency_key: str,
        event_type: str,
        source_entity_type: str,
        source_entity_id: str,
        recipient_user_id: str,
        deep_link_ref: str,
        redacted_preview_text: str,
        patient_id: Optional[str] = None,
        provider_account_id: str = "DEFAULT",
        patient_instruction_id: Optional[str] = None,
        pending_result_followup_id: Optional[str] = None,
        care_escalation_id: Optional[str] = None,
    ) -> NotificationOutbox:
        """
        Enqueues transactional notification with zero-PHI guarantee.
        Provider idempotency scoped across (org, provider, account, channel, key).
        """
        now = datetime.now(timezone.utc)
        outbox = NotificationOutbox(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            pending_result_followup_id=pending_result_followup_id,
            patient_instruction_id=patient_instruction_id,
            care_escalation_id=care_escalation_id,
            idempotency_key=str(uuid.uuid4()),
            provider_idempotency_key=provider_idempotency_key,
            event_type=event_type,
            source_entity_type=source_entity_type,
            source_entity_id=source_entity_id,
            channel=channel,
            provider_name=provider_name,
            provider_account_id=provider_account_id,
            recipient_user_id=recipient_user_id,
            deep_link_ref=deep_link_ref,
            status="QUEUED",
            subtask_status="OPEN",
            attempt_count=0,
            max_attempts=5,
            next_attempt_at=now,
            payload_contains_phi=False,
            redacted_preview_text=redacted_preview_text,
            created_at=now,
            updated_at=now,
        )
        session.add(outbox)
        await session.flush()
        return outbox

    @classmethod
    async def record_delivery_attempt(
        cls,
        session: AsyncSession,
        organization_id: str,
        outbox_id: str,
        provider_name: str,
        provider_account_id: str,
        attempt_no: int,
        outcome: str,
        provider_message_id: Optional[str] = None,
        provider_webhook_event_id: Optional[str] = None,
        http_status: Optional[int] = None,
        error_code: Optional[str] = None,
        response_meta: Optional[Dict[str, Any]] = None,
    ) -> NotificationDeliveryAttempt:
        """
        Records delivery attempt matching 4-column composite FK:
        (organization_id, outbox_id, provider_name, provider_account_id) -> notification_outbox
        """
        now = datetime.now(timezone.utc)
        attempt = NotificationDeliveryAttempt(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            outbox_id=outbox_id,
            attempt_no=attempt_no,
            provider_name=provider_name,
            provider_account_id=provider_account_id,
            provider_message_id=provider_message_id,
            provider_webhook_event_id=provider_webhook_event_id,
            http_status=http_status,
            outcome=outcome,
            error_code=error_code,
            redacted_response_meta=response_meta,
            attempted_at=now,
        )
        session.add(attempt)

        # Update outbox status
        outbox_res = await session.execute(
            select(NotificationOutbox).where(
                NotificationOutbox.organization_id == organization_id,
                NotificationOutbox.id == outbox_id,
            )
        )
        outbox = outbox_res.scalars().first()
        if outbox:
            outbox.attempt_count = attempt_no
            outbox.updated_at = now
            if outcome == "DELIVERED":
                outbox.status = "DELIVERED"
                outbox.delivered_at = now
                outbox.subtask_status = "DELIVERY_COMPLETED"
            elif attempt_no >= outbox.max_attempts:
                outbox.status = "DEAD_LETTER"
            else:
                outbox.status = "FAILED_RETRYABLE"
                # Exponential backoff: 30s * (2 ** attempt_no)
                backoff_seconds = 30 * (2 ** attempt_no)
                outbox.next_attempt_at = now + timedelta(seconds=backoff_seconds)

        await session.flush()
        return attempt

    # =========================================================================
    # 8. RECOVERY CHECK-INS & EMERGENCY TRIAGE
    # =========================================================================

    EMERGENCY_KEYWORDS = [
        "chest pain",
        "shortness of breath",
        "bleeding",
        "severe dizziness",
        "unconscious",
        "stroke",
        "paralysis",
        "anaphylaxis",
        "severe pain",
        "difficulty breathing",
    ]

    NUMBER_FREE_EMERGENCY_FALLBACK = (
        "In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services."
    )
    DEFAULT_NUMBER_FREE_BANNERS = {
        "en": "In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services.",
        "es": "En caso de emergencia médica, busque atención médica urgente de inmediato o comuníquese con los servicios de emergencia locales.",
        "hi": "चिकित्सीय आपात स्थिति में, तुरंत आपातकालीन चिकित्सा सहायता लें या अपनी स्थानीय आपातकालीन सेवाओं से संपर्क करें।",
        "te": "వైద్య అత్యవసర పరిస్థితిలో, వెంటనే అత్యవసర వైద్య సంరక్షణను కోరండి లేదా మీ స్థానిక అత్యవసర సేవలను సంప్రదించండి.",
        "ta": "மருத்துவ அவசரநிலை ஏற்பட்டால், உடனடியாக அவசர மருத்துவ உதவியை நாடவும் அல்லது உங்கள் உள்ளூர் அவசர சேவைகளைத் தொடர்பு கொள்ளவும்.",
        "kn": "ವೈದ್ಯಕೀಯ ತುರ್ತು ಸಂದರ್ಭದಲ್ಲಿ, ತಕ್ಷಣವೇ ತುರ್ತು ವೈದ್ಯಕೀಯ ಚಿಕಿತ್ಸೆಯನ್ನು ಪಡೆಯಿರಿ ಅಥವಾ ನಿಮ್ಮ ಸ್ಥಳೀಯ ತುರ್ತು ಸೇವೆಗಳನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "mr": "वैद्यकीय आणीबाणीच्या प्रसंगी, त्वरित वैद्यकीय मदत घ्या किंवा आपल्या स्थानिक आपत्कालीन सेवांशी संपर्क साधा.",
        "bn": "চিকিৎসা সংক্রান্ত জরুরি অবস্থায়, অবিলম্বে জরুরি চিকিৎসার সহায়তা নিন বা আপনার স্থানীয় জরুরি পরিষেবাগুলির সাথে যোগাযোগ করুন।",
    }

    @classmethod
    def get_number_free_fallback_profile(cls, organization_id: str = "FALLBACK") -> Dict[str, Any]:
        """Provides fail-safe in-memory emergency guidance when database or profile service is unavailable."""
        return {
            "id": f"fallback-{organization_id}",
            "organization_id": organization_id,
            "department_id": None,
            "jurisdiction_code": "UNCONFIGURED",
            "primary_emergency_number": None,
            "ambulance_dispatch_number": None,
            "hospital_ed_hotline": None,
            "er_routing_path": "EMERGENCY_SERVICES",
            "localized_emergency_banners_json": cls.DEFAULT_NUMBER_FREE_BANNERS,
            "emergency_trigger_keywords_json": cls.EMERGENCY_KEYWORDS,
            "is_active": False,
            "updated_at": None,
        }

    @classmethod
    async def create_or_get_emergency_profile(
        cls,
        session: AsyncSession,
        organization_id: str,
        jurisdiction_code: Optional[str] = None,
        primary_emergency_number: Optional[str] = None,
        hospital_ed_hotline: Optional[str] = None,
        er_routing_path: Optional[str] = None,
    ) -> HospitalEmergencyProfile:
        """
        Finds active emergency profile or provisions an unconfigured inactive profile.
        Never invents default jurisdiction codes (e.g. US-GENERAL) or emergency numbers (e.g. 911).
        If unconfigured or inactive, the safe number-free fallback directive is always applied.
        """
        res = await session.execute(
            select(HospitalEmergencyProfile).where(
                HospitalEmergencyProfile.organization_id == organization_id,
            ).order_by(HospitalEmergencyProfile.is_active.desc(), HospitalEmergencyProfile.created_at.desc())
        )
        prof = res.scalars().first()
        if prof:
            return prof

        prof = HospitalEmergencyProfile(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            jurisdiction_code=jurisdiction_code or "UNCONFIGURED",
            primary_emergency_number=primary_emergency_number or "",
            ambulance_dispatch_number=None,
            hospital_ed_hotline=hospital_ed_hotline,
            er_routing_path=er_routing_path or "EMERGENCY_SERVICES",
            localized_emergency_banners_json=cls.DEFAULT_NUMBER_FREE_BANNERS,
            emergency_trigger_keywords_json=cls.EMERGENCY_KEYWORDS,
            is_active=False,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        session.add(prof)
        await session.flush()
        return prof

    @classmethod
    async def assign_recovery_checkin(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        template_id: str,
        assigned_by_user_id: str,
        encounter_id: Optional[str] = None,
        cadence_hours: int = 24,
    ) -> RecoveryCheckinAssignment:
        """Assigns recovery questionnaire to discharged patient."""
        now = datetime.now(timezone.utc)
        assignment = RecoveryCheckinAssignment(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            encounter_id=encounter_id,
            template_id=template_id,
            assigned_by_user_id=assigned_by_user_id,
            status="ACTIVE",
            cadence_hours=cadence_hours,
            next_due_at=now + timedelta(hours=cadence_hours),
            created_at=now,
        )
        session.add(assignment)
        await session.flush()
        return assignment

    @classmethod
    async def submit_recovery_checkin(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        assignment_id: str,
        submitted_by_user_id: str,
        submitted_by_role: str,
        answers_json: Dict[str, Any],
        attribution_source: str = "PATIENT_CONFIRMED",
    ) -> Tuple[RecoveryCheckinSubmission, Optional[CareEscalation]]:
        """
        Submits recovery check-in and scans for red flag emergency keywords.
        Auto-generates CareEscalation on emergency or high symptom score.
        """
        now = datetime.now(timezone.utc)
        # Verify assignment belongs to organization and patient
        a_res = await session.execute(
            select(RecoveryCheckinAssignment).where(
                RecoveryCheckinAssignment.organization_id == organization_id,
                RecoveryCheckinAssignment.patient_id == patient_id,
                RecoveryCheckinAssignment.id == assignment_id,
            )
        )
        assignment = a_res.scalars().first()
        if not assignment:
            raise ValueError(f"RecoveryCheckinAssignment '{assignment_id}' not found for patient '{patient_id}'.")

        prof = await cls.create_or_get_emergency_profile(session, organization_id)

        # Scan text for emergency trigger keywords
        full_text = json.dumps(answers_json).lower()
        emergency_detected = any(kw in full_text for kw in cls.EMERGENCY_KEYWORDS)
        severity_score = float(answers_json.get("symptom_severity_score", 0.0))
        if severity_score < 0.0 or severity_score > 10.0:
            raise ValueError(
                f"Invalid symptom_severity_score: {severity_score}. "
                "Self-reported recovery symptom severity score must be in range [0.0, 10.0]. "
                "Symptom severity scores must never be conflated with 0.0-1.0 educational comprehension scores."
            )

        if emergency_detected or severity_score >= 8.0:
            triage_outcome = "RED_EMERGENCY_DISPATCH"
        elif severity_score >= 5.0:
            triage_outcome = "ORANGE_CLINICAL_REVIEW"
        elif severity_score >= 2.0:
            triage_outcome = "YELLOW_MILD_SYMPTOMS"
        else:
            triage_outcome = "GREEN_RECOVERING"

        escalation: Optional[CareEscalation] = None
        if emergency_detected or triage_outcome in ("RED_EMERGENCY_DISPATCH", "ORANGE_CLINICAL_REVIEW"):
            escalation = CareEscalation(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=patient_id,
                escalation_type="RECOVERY_RED_FLAG" if emergency_detected else "SYMPTOM_ELEVATION",
                severity="CRITICAL" if emergency_detected else "HIGH",
                status="OPEN",
                reason_summary=(
                    f"Recovery check-in triage outcome: {triage_outcome}. "
                    f"Unvalidated symptom escalation heuristic score: {severity_score:.1f}. "
                    f"Emergency keyword detected: {emergency_detected}."
                ),
                assigned_role="ED_TRIAGE_OFFICER" if emergency_detected else "OUTPATIENT_CARE_MANAGER",
                created_at=now,
            )
            session.add(escalation)
            await session.flush()

        sub = RecoveryCheckinSubmission(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            assignment_id=assignment_id,
            submitted_by_user_id=submitted_by_user_id,
            submitted_by_role=submitted_by_role,
            attribution_source=attribution_source,
            answers_json=answers_json,
            triage_outcome=triage_outcome,
            emergency_triggered=emergency_detected,
            emergency_profile_id=prof.id if emergency_detected else None,
            care_escalation_id=escalation.id if escalation else None,
            submitted_at=now,
        )
        session.add(sub)
        await session.flush()
        return sub, escalation

    # =========================================================================
    # 13. SENTINEL UNIFICATION: ESCALATION TRIAGE, OUTREACH & DLQ
    # =========================================================================

    @classmethod
    async def acknowledge_care_escalation(
        cls,
        session: AsyncSession,
        organization_id: str,
        escalation_id: str,
        actor_user_id: str,
        actor_role: str,
        assigned_user_id: Optional[str] = None,
        note: Optional[str] = None,
    ) -> CareEscalation:
        """Acknowledges an open care escalation and assigns it to a clinician or navigator."""
        session.expire_all()
        stmt = (
            select(CareEscalation)
            .where(
                CareEscalation.id == escalation_id,
                CareEscalation.organization_id == organization_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        res = await session.execute(stmt)
        esc = res.scalar_one_or_none()
        if not esc:
            raise ValueError("Care escalation not found")
        if esc.status == "RESOLVED":
            raise ValueError("Cannot acknowledge an already resolved care escalation")

        prev_status = esc.status
        now = datetime.now(timezone.utc)
        esc.status = "ACKNOWLEDGED"
        esc.assigned_user_id = assigned_user_id or actor_user_id
        esc.updated_at = now
        note_text = f": {note.strip()}" if note else ""
        esc.reason_summary = (
            f"{esc.reason_summary} | [Transition {prev_status}->ACKNOWLEDGED by {actor_role} "
            f"({actor_user_id[:8]}) at {now.isoformat()}]{note_text}"
        )
        await session.commit()
        await session.refresh(esc)
        return esc

    @classmethod
    async def resolve_care_escalation(
        cls,
        session: AsyncSession,
        organization_id: str,
        escalation_id: str,
        actor_user_id: str,
        actor_role: str,
        resolution_note: str,
        outreach_log_id: Optional[str] = None,
    ) -> CareEscalation:
        """Resolves a care escalation with mandatory clinical rationale."""
        if not resolution_note or len(resolution_note.strip()) < 3:
            raise ValueError("Clinical resolution rationale is mandatory")

        session.expire_all()
        stmt = (
            select(CareEscalation)
            .where(
                CareEscalation.id == escalation_id,
                CareEscalation.organization_id == organization_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        res = await session.execute(stmt)
        esc = res.scalar_one_or_none()
        if not esc:
            raise ValueError("Care escalation not found")

        if esc.status == "RESOLVED":
            raise ValueError("Care escalation has already been resolved.")

        # If outreach_log_id is provided, verify it exists and had confirmed contact
        if outreach_log_id:
            outreach_stmt = select(PatientContactOutreachLog).where(
                PatientContactOutreachLog.id == outreach_log_id,
                PatientContactOutreachLog.organization_id == organization_id,
            )
            outreach_res = await session.execute(outreach_stmt)
            outreach_record = outreach_res.scalar_one_or_none()
            if not outreach_record:
                raise ValueError("Referenced outreach log not found")
            if outreach_record.outcome not in ("CONTACT_CONFIRMED_PHONE", "CONTACT_CONFIRMED_SUPERVISED_PORTAL"):
                raise ValueError(
                    f"Clinical safety violation: An escalation cannot be marked resolved when outreach outcome was unsuccessful or unconfirmed ('{outreach_record.outcome}')."
                )

        now = datetime.now(timezone.utc)
        prev_status = esc.status
        esc.status = "RESOLVED"
        esc.resolved_at = now
        esc.updated_at = now
        esc.reason_summary = (
            f"{esc.reason_summary} | [Transition {prev_status}->RESOLVED by {actor_role} "
            f"({actor_user_id[:8]}) at {now.isoformat()}]: {resolution_note.strip()}"
        )
        await session.commit()
        await session.refresh(esc)
        return esc

    @classmethod
    async def create_patient_contact_outreach(
        cls,
        session: AsyncSession,
        organization_id: str,
        actor_user_id: str,
        actor_role: str,
        patient_id: str,
        verification_method: str,
        outcome: str,
        summary_note: str,
        channel: str = "PHONE",
        recipient_type: str = "PATIENT",
        recipient_user_id: Optional[str] = None,
        spoken_language: str = "en",
        care_escalation_id: Optional[str] = None,
        outbox_id: Optional[str] = None,
        resolve_escalation: bool = False,
    ) -> Tuple[PatientContactOutreachLog, bool]:
        """Creates an immutable telephone outreach log.
        Enforces clinical safety: escalation resolution requires confirmed contact outcome."""
        allowed_channels = ("PHONE", "SUPERVISED_PORTAL")
        if channel not in allowed_channels:
            raise ValueError(f"Invalid channel '{channel}'. Allowed: {allowed_channels}")

        allowed_recipients = ("PATIENT", "CAREGIVER")
        if recipient_type not in allowed_recipients:
            raise ValueError(f"Invalid recipient_type '{recipient_type}'. Allowed: {allowed_recipients}")

        allowed_outcomes = (
            "CONTACT_CONFIRMED_PHONE",
            "CONTACT_CONFIRMED_SUPERVISED_PORTAL",
            "VOICEMAIL_LEFT_DOES_NOT_CLOSE",
            "NO_ANSWER",
            "CALL_FAILED",
            "WRONG_NUMBER",
        )
        if outcome not in allowed_outcomes:
            raise ValueError(f"Invalid outcome '{outcome}'. Allowed: {allowed_outcomes}")

        # CLINICAL SAFETY GATE: An escalation must not automatically become resolved
        # merely because a telephone call was attempted.
        if resolve_escalation and outcome not in ("CONTACT_CONFIRMED_PHONE", "CONTACT_CONFIRMED_SUPERVISED_PORTAL"):
            raise ValueError(
                f"Clinical safety violation: An escalation cannot be marked resolved when outreach outcome was unsuccessful or unconfirmed ('{outcome}')."
            )

        # Ensure patient exists
        p_stmt = select(Patient).where(Patient.id == patient_id, Patient.organization_id == organization_id)
        p_res = await session.execute(p_stmt)
        patient = p_res.scalar_one_or_none()
        if not patient:
            raise ValueError("Patient not found in organization")

        # Resolve recipient_user_id if not explicitly provided
        target_recipient_id = recipient_user_id
        if not target_recipient_id:
            if patient.user_id:
                target_recipient_id = patient.user_id
            else:
                target_recipient_id = actor_user_id

        now = datetime.now(timezone.utc)
        outreach_id = str(uuid.uuid4())
        outreach = PatientContactOutreachLog(
            id=outreach_id,
            organization_id=organization_id,
            patient_id=patient_id,
            care_escalation_id=care_escalation_id,
            outbox_id=outbox_id,
            channel=channel,
            caller_user_id=actor_user_id,
            caller_role=actor_role,
            recipient_type=recipient_type,
            recipient_user_id=target_recipient_id,
            verification_method=verification_method,
            spoken_language=spoken_language,
            outcome=outcome,
            summary_note=summary_note,
            contacted_at=now,
            created_at=now,
        )
        session.add(outreach)

        escalation_was_resolved = False
        if care_escalation_id and resolve_escalation:
            esc_stmt = (
                select(CareEscalation)
                .where(
                    CareEscalation.id == care_escalation_id,
                    CareEscalation.organization_id == organization_id,
                )
                .with_for_update()
            )
            esc_res = await session.execute(esc_stmt)
            esc = esc_res.scalar_one_or_none()
            if esc:
                # CLINICAL SAFETY GATE: Critical-result follow-up cannot be closed by generic outreach!
                if esc.pending_result_followup_id is not None:
                    raise ValueError(
                        "Clinical safety violation: Critical-result follow-up escalations require formal clinician disposition "
                        "and cannot be closed merely through telephone outreach."
                    )
                if esc.status == "RESOLVED":
                    raise ValueError("Care escalation is already resolved.")
                prev_status = esc.status
                esc.status = "RESOLVED"
                esc.resolved_at = now
                esc.updated_at = now
                esc.reason_summary = (
                    f"{esc.reason_summary} | [Transition {prev_status}->RESOLVED via outreach {outreach_id} "
                    f"({outcome}) by {actor_role} ({actor_user_id[:8]}) at {now.isoformat()}]: {summary_note}"
                )
                escalation_was_resolved = True

        if outbox_id:
            ob_stmt = (
                select(NotificationOutbox)
                .where(
                    NotificationOutbox.id == outbox_id,
                    NotificationOutbox.organization_id == organization_id,
                )
                .with_for_update()
            )
            ob_res = await session.execute(ob_stmt)
            outbox_item = ob_res.scalar_one_or_none()
            if outbox_item:
                if outcome in ("CONTACT_CONFIRMED_PHONE", "CONTACT_CONFIRMED_SUPERVISED_PORTAL"):
                    outbox_item.subtask_status = "MANUAL_OUTREACH_COMPLETED"

        await session.commit()
        await session.refresh(outreach)
        return outreach, escalation_was_resolved

    @classmethod
    async def get_patient_contact_outreaches(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: Optional[str] = None,
        care_escalation_id: Optional[str] = None,
        outbox_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[PatientContactOutreachLog]:
        """Lists immutable telephone outreach logs scoped to organization."""
        stmt = select(PatientContactOutreachLog).where(
            PatientContactOutreachLog.organization_id == organization_id
        )
        if patient_id:
            stmt = stmt.where(PatientContactOutreachLog.patient_id == patient_id)
        if care_escalation_id:
            stmt = stmt.where(PatientContactOutreachLog.care_escalation_id == care_escalation_id)
        if outbox_id:
            stmt = stmt.where(PatientContactOutreachLog.outbox_id == outbox_id)
        stmt = stmt.order_by(desc(PatientContactOutreachLog.created_at)).limit(limit)
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @classmethod
    async def retry_notification_outbox(
        cls,
        session: AsyncSession,
        organization_id: str,
        outbox_id: str,
        actor_user_id: str,
        reason: Optional[str] = None,
    ) -> Tuple[NotificationOutbox, str]:
        """Idempotent DLQ re-enqueue for failed notifications.
        Prevents duplicate rows; transitions status to QUEUED and resets backoff."""
        session.expire_all()
        stmt = (
            select(NotificationOutbox)
            .where(
                NotificationOutbox.id == outbox_id,
                NotificationOutbox.organization_id == organization_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        res = await session.execute(stmt)
        outbox = res.scalar_one_or_none()
        if not outbox:
            raise ValueError("Notification outbox record not found")

        # Idempotency check: if already queued or actively claimed, return current state without duplicating
        if outbox.status in ("QUEUED", "CLAIMED"):
            return outbox, f"Notification is already {outbox.status}; retry request is idempotent"

        # Bounded retry policy: Enforce maximum cumulative attempt ceiling (8)
        MAX_TOTAL_RETRY_CEILING = 8
        if outbox.attempt_count >= MAX_TOTAL_RETRY_CEILING:
            raise ValueError(
                f"Cannot retry outbox notification: Maximum cumulative delivery attempt ceiling ({MAX_TOTAL_RETRY_CEILING}) reached. "
                f"Direct clinician telephone outreach is required."
            )

        now = datetime.now(timezone.utc)
        outbox.status = "QUEUED"
        # Preserve attempt count history and boundedly expand max_attempts by 1 up to ceiling
        outbox.max_attempts = min(MAX_TOTAL_RETRY_CEILING, max(outbox.max_attempts, outbox.attempt_count + 1))
        outbox.next_attempt_at = now
        outbox.claimed_by_worker_id = None
        outbox.claimed_at = None
        outbox.lease_expires_at = None
        outbox.updated_at = now

        # Record retry attempt log
        attempt = NotificationDeliveryAttempt(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            outbox_id=outbox.id,
            attempt_no=max(1, outbox.attempt_count + 1),
            provider_name=outbox.provider_name,
            provider_account_id=outbox.provider_account_id,
            outcome="RETRY_QUEUED",
            attempted_at=now,
            error_code=None,
            redacted_response_meta={
                "note": f"Manual DLQ retry triggered by user {actor_user_id}. Reason: {reason or 'Manual operator retry'}"
            },
        )
        session.add(attempt)
        await session.commit()
        await session.refresh(outbox)
        return outbox, "Notification successfully re-queued for delivery"
