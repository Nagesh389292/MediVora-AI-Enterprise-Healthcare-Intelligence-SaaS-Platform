"""
Phase 6F Infrastructure & Worker Coverage Hardening:
- S3 artifact retrieval, atomic cache writes, SHA-256 tamper rejection, bucket containment,
  and HMAC manifest signing (`app/intelligence/models/artifact_store.py`)
- Scheduled MLOps Drift & Calibration Worker (`app/workers/mlops_drift_worker.py`)
- Dedicated Worker Runner & Notification Dispatcher Worker (`app/workers/notification_runner.py`,
  `app/services/notification_worker.py`)
"""
from __future__ import annotations

import asyncio
import json
import signal
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy.future import select

from app.core.config import settings
from app.intelligence.models import artifact_store
from app.intelligence.models.artifact_store import (
    ArtifactStore,
    GovernanceModelError,
    compute_file_sha256,
    compute_manifest_signature,
    verify_manifest_signature,
)
from app.models.all_models import AuditLog, Organization, Patient, User
from app.models.care_companion_models import NotificationDeliveryAttempt, NotificationOutbox
from app.models.governance_models import MLDriftMetric, MLModel, MLModelVersion
from app.services.notification_worker import (
    MockNotificationAdapter,
    NotificationDispatcherWorker,
    UnconfiguredNotificationAdapter,
    get_default_notification_adapter,
)
from app.workers import notification_runner
from app.workers.mlops_drift_worker import MLOpsDriftWorker


def test_artifact_store_s3_download_cache_tamper_and_signatures(tmp_path, monkeypatch):
    cache_dir = tmp_path / "model_cache"
    monkeypatch.setattr(settings, "ML_MODEL_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(settings, "ML_MODEL_ARTIFACT_S3_BUCKET", "medivora-ml-artifacts")
    monkeypatch.setattr(settings, "ML_ARTIFACT_SIGNATURE_SECRET", "p6f-test-signing-secret-32-bytes!!")
    monkeypatch.setattr(settings, "ML_REQUIRE_ARTIFACT_SIGNATURE", False)

    # 1. S3 URI validation & containment
    assert ArtifactStore.parse_s3_uri("s3://medivora-ml-artifacts/models/v1/model.joblib") == (
        "medivora-ml-artifacts",
        "models/v1/model.joblib",
    )
    with pytest.raises(GovernanceModelError, match="Malformed S3"):
        ArtifactStore.parse_s3_uri("https://bucket/key")
    with pytest.raises(GovernanceModelError, match="Invalid S3"):
        ArtifactStore.parse_s3_uri("s3://medivora-ml-artifacts/../escape/model.joblib")
    with pytest.raises(GovernanceModelError, match="does not match authorized"):
        ArtifactStore.parse_s3_uri("s3://unauthorized-bucket/models/model.joblib")
    with pytest.raises(GovernanceModelError, match="Cannot resolve S3 URI"):
        ArtifactStore.resolve_local_artifact_path("s3://medivora-ml-artifacts/models/m.joblib")
    with pytest.raises(GovernanceModelError, match="escapes authorized registry"):
        ArtifactStore.resolve_local_artifact_path("../../etc/passwd")

    # 2. Successful S3 download + baseline_profile.json + cache hit
    model_bytes = b"synthetic-joblib-payload-v1"
    baseline_bytes = json.dumps({"feature_order": ["age_years"]}).encode("utf-8")
    src_model = tmp_path / "s3_src_model.joblib"
    src_model.write_bytes(model_bytes)
    model_sha = compute_file_sha256(src_model)

    downloads: list[tuple[str, str]] = []

    class _FakeS3Client:
        def __init__(self, *, fail_model: bool = False, fail_baseline: bool = False, tamper: bool = False):
            self.fail_model = fail_model
            self.fail_baseline = fail_baseline
            self.tamper = tamper

        def download_file(self, bucket: str, key: str, dest: str) -> None:
            downloads.append((bucket, key))
            if key.endswith("baseline_profile.json"):
                if self.fail_baseline:
                    raise ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "GetObject")
                Path(dest).write_bytes(baseline_bytes)
                return
            if self.fail_model:
                raise BotoCoreError()
            Path(dest).write_bytes(b"tampered-bytes" if self.tamper else model_bytes)

    monkeypatch.setattr(boto3, "client", lambda service, region_name=None: _FakeS3Client())

    sig = compute_manifest_signature("30D_UNPLANNED_READMISSION", "v1.1.0", model_sha)
    assert verify_manifest_signature("30D_UNPLANNED_READMISSION", "v1.1.0", model_sha, sig, require_signature=True)
    assert not verify_manifest_signature(
        "30D_UNPLANNED_READMISSION",
        "v1.1.0",
        model_sha,
        "0" * 64,
        require_signature=True,
    )

    local_path, baseline_path = ArtifactStore.resolve_artifact_and_baseline(
        artifact_uri="s3://medivora-ml-artifacts/readmission/v1.1.0/model.joblib",
        expected_sha256=model_sha,
        target_endpoint="30D_UNPLANNED_READMISSION",
        version="v1.1.0",
        manifest_signature=sig,
    )
    assert local_path.exists() and compute_file_sha256(local_path) == model_sha
    assert baseline_path is not None and baseline_path.exists()
    assert len(downloads) == 2

    # Second call hits local cache without calling S3 again
    downloads.clear()
    cached_path, _ = ArtifactStore.download_s3_artifact_and_baseline(
        "s3://medivora-ml-artifacts/readmission/v1.1.0/model.joblib",
        expected_sha256=model_sha,
    )
    assert cached_path == local_path
    assert downloads == []

    # 3. Stale cached file triggers re-download; tampered S3 file unlinks cache & fails closed
    local_path.write_bytes(b"stale-corrupted-cache")
    monkeypatch.setattr(boto3, "client", lambda service, region_name=None: _FakeS3Client(tamper=True))
    with pytest.raises(GovernanceModelError, match="CRITICAL ARTIFACT INTEGRITY FAILURE"):
        ArtifactStore.download_s3_artifact_and_baseline(
            "s3://medivora-ml-artifacts/readmission/v1.1.0/model.joblib",
            expected_sha256=model_sha,
        )
    assert not local_path.exists()

    # 4. Missing optional baseline_profile.json degrades cleanly; missing model raises GovernanceModelError
    monkeypatch.setattr(boto3, "client", lambda service, region_name=None: _FakeS3Client(fail_baseline=True))
    fallback_path, fallback_base = ArtifactStore.resolve_artifact_and_baseline(
        artifact_uri="fallback_rel/v1/model.joblib",
        expected_sha256=model_sha,
    )
    assert fallback_path.exists() and fallback_base is None

    fallback_path.unlink(missing_ok=True)
    monkeypatch.setattr(boto3, "client", lambda service, region_name=None: _FakeS3Client(fail_model=True))
    with pytest.raises(GovernanceModelError, match="Failed to retrieve model artifact"):
        ArtifactStore.download_s3_artifact_and_baseline(
            "s3://medivora-ml-artifacts/fallback_rel/v1/model.joblib",
            expected_sha256=model_sha,
        )

    # 5. ML_REQUIRE_ARTIFACT_SIGNATURE enforcement & missing signing secret check
    monkeypatch.setattr(settings, "ML_REQUIRE_ARTIFACT_SIGNATURE", True)
    with pytest.raises(GovernanceModelError, match="CRITICAL MANIFEST SIGNATURE FAILURE"):
        ArtifactStore.resolve_artifact_and_baseline(
            artifact_uri="s3://medivora-ml-artifacts/readmission/v1.1.0/model.joblib",
            expected_sha256=model_sha,
            target_endpoint="30D_UNPLANNED_READMISSION",
            version="v1.1.0",
            manifest_signature=None,
        )
    with pytest.raises(GovernanceModelError, match="manifest signature is required"):
        ArtifactStore.resolve_artifact_and_baseline(
            artifact_uri="s3://medivora-ml-artifacts/readmission/v1.1.0/model.joblib",
        )
    monkeypatch.setattr(settings, "ML_ARTIFACT_SIGNATURE_SECRET", None)
    monkeypatch.setattr(settings, "GOVERNANCE_ASSERTION_SIGNING_SECRET", "")
    with pytest.raises(GovernanceModelError, match="unconfigured"):
        artifact_store._resolve_signing_secret()


@pytest.mark.asyncio
async def test_mlops_drift_worker_alert_audit_error_isolation_and_stop(phase6f_db, monkeypatch):
    db = phase6f_db["db"]
    session_factory = phase6f_db["session_factory"]

    org = Organization(id="org-p6f-drift", name="Drift Hospital")
    user = User(
        id="usr-p6f-drift",
        organization_id=org.id,
        email="mlops@drift.org",
        hashed_password="x",
        full_name="MLOps Admin",
        role="ADMIN",
        is_active=True,
    )
    model = MLModel(
        id="mdl-p6f-1",
        organization_id=org.id,
        model_name="readm_drift",
        task_type="BINARY_CLASSIFICATION",
        clinical_domain="READMISSION",
    )
    ver_alert = MLModelVersion(
        id="ver-p6f-alert",
        organization_id=org.id,
        model_id=model.id,
        version="v1.0.0",
        status="APPROVED",
        deployment_stage="CHAMPION",
        model_purpose="Readmission",
        target_endpoint="30D_UNPLANNED_READMISSION",
        target_definition="30d",
        intended_use_specification="SYNTHETIC_WORKFLOW_VALIDATION_ONLY",
        prohibited_use_limitations="None",
        artifact_uri="ml/registry/30d_unplanned_readmission/v1.0.0/model.joblib",
        artifact_sha256="a" * 64,
        feature_set_version="feat-v1.0.0",
        hyperparameters={},
        training_dataset_summary={},
        evaluation_metrics={},
        training_code_repository="https://example.org/repo",
        training_code_commit_hash="0" * 40,
        training_environment_spec={},
        training_dataset_uri="ml/data/phase5_ground_truth_cohort.csv",
        training_dataset_sha256="b" * 64,
        created_by_user_id=user.id,
    )
    ver_err = MLModelVersion(
        id="ver-p6f-err",
        organization_id=org.id,
        model_id=model.id,
        version="v1.1.0",
        status="APPROVED",
        deployment_stage="SHADOW",
        model_purpose="Readmission shadow",
        target_endpoint="30D_UNPLANNED_READMISSION",
        target_definition="30d",
        intended_use_specification="SYNTHETIC_WORKFLOW_VALIDATION_ONLY",
        prohibited_use_limitations="None",
        artifact_uri="ml/registry/30d_unplanned_readmission/v1.0.0/model.joblib",
        artifact_sha256="a" * 64,
        feature_set_version="feat-v1.0.0",
        hyperparameters={},
        training_dataset_summary={},
        evaluation_metrics={},
        training_code_repository="https://example.org/repo",
        training_code_commit_hash="0" * 40,
        training_environment_spec={},
        training_dataset_uri="ml/data/phase5_ground_truth_cohort.csv",
        training_dataset_sha256="b" * 64,
        created_by_user_id=user.id,
    )
    db.add_all([org, user, model, ver_alert, ver_err])
    await db.commit()

    async def _fake_compute(*, db, organization_id: str, model_version_id: str, window_days: int):
        if model_version_id == ver_err.id:
            raise RuntimeError("Simulated feature store transient failure")
        metric = MLDriftMetric(
            id=f"dm-{uuid.uuid4().hex[:8]}",
            organization_id=organization_id,
            model_version_id=model_version_id,
            drift_type="FEATURE_PSI",
            metric_definition=json.dumps({"window_days": window_days}),
            window_start=datetime.now(timezone.utc) - timedelta(days=window_days),
            window_end=datetime.now(timezone.utc),
            population_stability_index=0.31,
            max_feature_psi=0.29,
            drift_alert_level="CRITICAL_DRIFT_RETRAIN",
            alert_dispatched=False,
        )
        db.add(metric)
        await db.commit()
        return metric

    monkeypatch.setattr(
        "app.workers.mlops_drift_worker.DriftMonitoringService.compute_and_record_drift",
        _fake_compute,
    )

    worker = MLOpsDriftWorker(session_factory=session_factory, worker_id="drift-p6f", window_days=7)
    evaluated = await worker.run_once()
    assert evaluated == 1
    assert worker.last_run_summary == {"evaluated": 1, "alerts": 1, "errors": 1}

    audits = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.organization_id == org.id,
                AuditLog.action == "MLOPS_DRIFT_ALERT_RECORDED",
            )
        )
    ).scalars().all()
    assert len(audits) == 1
    assert audits[0].details["drift_alert_level"] == "CRITICAL_DRIFT_RETRAIN"

    # Verify run_loop stops promptly when stop() is called
    async def _run_and_stop():
        task = asyncio.create_task(worker.run_loop(interval_seconds=60))
        await asyncio.sleep(0.05)
        worker.stop()
        await asyncio.wait_for(task, timeout=2.0)

    await _run_and_stop()
    assert worker.running is False


@pytest.mark.asyncio
async def test_notification_dispatcher_and_runner_lifecycle(phase6f_db, monkeypatch):
    db = phase6f_db["db"]
    session_factory = phase6f_db["session_factory"]

    # 1. Adapter factory + fail-safe UnconfiguredNotificationAdapter
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "unconfigured")
    unconf = get_default_notification_adapter()
    assert isinstance(unconf, UnconfiguredNotificationAdapter)
    unconf_res = await unconf.send("EMAIL", "SMTP", "acct1", "u1", "k1", "Check portal", "/portal")
    assert unconf_res["success"] is False and unconf_res["http_status"] == 503

    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "mock")
    assert isinstance(get_default_notification_adapter(), MockNotificationAdapter)

    # 2. Seed org/patient/user + 3 outbox messages (deliverable, retryable failure -> dead letter, adapter exception)
    org = Organization(id="org-p6f-notif", name="Notif Hospital")
    user = User(
        id="usr-p6f-notif",
        organization_id=org.id,
        email="pat@notif.org",
        hashed_password="x",
        full_name="Pat Notif",
        role="PATIENT",
        is_active=True,
    )
    pat = Patient(
        id="pat-p6f-notif",
        organization_id=org.id,
        user_id=user.id,
        mrn="MRN-NOTIF-1",
        first_name="Pat",
        last_name="Notif",
        date_of_birth="1980-01-01",
        gender="OTHER",
    )
    now = datetime.now(timezone.utc)
    ob_ok = NotificationOutbox(
        id="ob-p6f-ok",
        organization_id=org.id,
        patient_id=pat.id,
        recipient_user_id=user.id,
        idempotency_key="outbox-ok-1",
        provider_idempotency_key="idem-ok-1",
        event_type="INSTRUCTION_PUBLISHED",
        source_entity_type="PATIENT_INSTRUCTION",
        source_entity_id="instr-1",
        channel="EMAIL",
        provider_name="MOCK",
        provider_account_id="acct-1",
        redacted_preview_text="New update ready",
        deep_link_ref="/care-companion",
        status="QUEUED",
        attempt_count=0,
        max_attempts=3,
        next_attempt_at=now - timedelta(seconds=5),
    )
    ob_dlq = NotificationOutbox(
        id="ob-p6f-dlq",
        organization_id=org.id,
        patient_id=pat.id,
        recipient_user_id=user.id,
        idempotency_key="outbox-dlq-1",
        provider_idempotency_key="idem-dlq-1",
        event_type="APPOINTMENT_REMINDER",
        source_entity_type="APPOINTMENT",
        source_entity_id="appt-1",
        channel="EMAIL",
        provider_name="MOCK",
        provider_account_id="acct-1",
        redacted_preview_text="Appointment reminder",
        deep_link_ref="/appointments",
        status="FAILED_RETRYABLE",
        attempt_count=1,
        max_attempts=2,
        next_attempt_at=now - timedelta(seconds=5),
    )
    db.add_all([org, user, pat, ob_ok, ob_dlq])
    await db.commit()

    # Success batch for ob_ok (after setting ob_dlq future temporarily, or test success vs failure cleanly)
    ob_dlq.next_attempt_at = now + timedelta(minutes=10)
    await db.commit()

    ok_worker = NotificationDispatcherWorker(
        session_factory=session_factory,
        adapter=MockNotificationAdapter(simulate_failure=False),
        worker_id="w-ok",
    )
    assert await ok_worker.process_batch(batch_size=5) == 1
    await db.refresh(ob_ok)
    assert ob_ok.status == "DELIVERED"

    # Now make ob_dlq due and run failing adapter -> DEAD_LETTER + NotificationDeliveryAttempt row
    ob_dlq.next_attempt_at = now - timedelta(seconds=1)
    await db.commit()
    fail_worker = NotificationDispatcherWorker(
        session_factory=session_factory,
        adapter=MockNotificationAdapter(simulate_failure=True),
        worker_id="w-fail",
    )
    assert await fail_worker.process_batch(batch_size=5) == 1
    await db.refresh(ob_dlq)
    assert ob_dlq.status == "DEAD_LETTER"

    attempts = (
        await db.execute(select(NotificationDeliveryAttempt).where(NotificationDeliveryAttempt.outbox_id == ob_dlq.id))
    ).scalars().all()
    assert len(attempts) == 1 and attempts[0].outcome == "FAILED"

    # Adapter exception path -> FAILED_RETRYABLE
    ob_exc = NotificationOutbox(
        id="ob-p6f-exc",
        organization_id=org.id,
        patient_id=pat.id,
        recipient_user_id=user.id,
        idempotency_key="outbox-exc-1",
        provider_idempotency_key="idem-exc-1",
        event_type="INSTRUCTION_PUBLISHED",
        source_entity_type="PATIENT_INSTRUCTION",
        source_entity_id="instr-2",
        channel="EMAIL",
        provider_name="MOCK",
        provider_account_id="acct-1",
        redacted_preview_text="Exception test",
        deep_link_ref="/portal",
        status="QUEUED",
        attempt_count=0,
        max_attempts=3,
        next_attempt_at=now - timedelta(seconds=2),
    )
    db.add(ob_exc)
    await db.commit()

    class _ExplodingAdapter:
        async def send(self, **kwargs):
            raise RuntimeError("SMTP socket timeout")

    exc_worker = NotificationDispatcherWorker(
        session_factory=session_factory,
        adapter=_ExplodingAdapter(),
        worker_id="w-exc",
    )
    assert await exc_worker.process_batch(batch_size=5) == 1
    await db.refresh(ob_exc)
    assert ob_exc.status == "FAILED_RETRYABLE"

    # Exercise run_loop() + stop() on NotificationDispatcherWorker
    async def _run_notif_and_stop():
        t = asyncio.create_task(ok_worker.run_loop(poll_interval_seconds=0.02))
        await asyncio.sleep(0.05)
        ok_worker.stop()
        await asyncio.wait_for(t, timeout=2.0)

    await _run_notif_and_stop()
    assert ok_worker.running is False

    # 3. notification_runner.run_worker() & main()
    disposed = {"count": 0}
    loops_started = {"notif": 0, "drift": 0}
    registered_signals: list[int] = []

    async def _fake_notif_loop(self, poll_interval_seconds: float = 1.0):
        loops_started["notif"] += 1
        self.running = True
        self.stop()

    async def _fake_drift_loop(self, interval_seconds=None):
        loops_started["drift"] += 1
        self.running = True
        self.stop()

    async def _fake_dispose():
        disposed["count"] += 1

    monkeypatch.setattr(NotificationDispatcherWorker, "run_loop", _fake_notif_loop)
    monkeypatch.setattr(MLOpsDriftWorker, "run_loop", _fake_drift_loop)
    monkeypatch.setattr(notification_runner, "engine", SimpleNamespace(dispose=_fake_dispose))
    monkeypatch.setattr(settings, "ML_DRIFT_WORKER_ENABLED", True)
    monkeypatch.setattr(signal, "signal", lambda sig, handler: registered_signals.append(int(sig)))

    await notification_runner.run_worker()
    assert loops_started == {"notif": 1, "drift": 1}
    assert disposed["count"] == 1

    # Verify main() KeyboardInterrupt clean exit without leaving unawaited coroutine warnings
    def _raise_kbi(coro):
        coro.close()
        raise KeyboardInterrupt()

    monkeypatch.setattr(notification_runner.asyncio, "run", _raise_kbi)
    with pytest.raises(SystemExit) as exc_info:
        notification_runner.main()
    assert exc_info.value.code == 0
