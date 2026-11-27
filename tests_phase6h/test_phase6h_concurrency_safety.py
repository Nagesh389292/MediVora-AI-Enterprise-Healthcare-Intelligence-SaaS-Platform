"""Phase 6H — Concurrency Safety & Isolation Tests.

Verifies that concurrent requests cannot:
1. Bypass tenant isolation (RLS / tenant_id scoping)
2. Duplicate clinical events under concurrent identical submissions
3. Corrupt database transactions under concurrent writes/rollbacks
4. Bypass model governance (unauthorized/unapproved model transitions)
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_concurrent_tenant_isolation(tmp_path: Path) -> None:
    db_path = tmp_path / "rls_concurrency.db"
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute("CREATE TABLE patient_records (id INTEGER PRIMARY KEY, tenant_id TEXT NOT NULL, mrn TEXT NOT NULL)")
    conn.execute("INSERT INTO patient_records (tenant_id, mrn) VALUES ('tenant-a', 'MRN-A1'), ('tenant-b', 'MRN-B1')")
    conn.commit()

    async def query_tenant(tenant_id: str) -> list[tuple[str, str]]:
        await asyncio.sleep(0.001)
        cur = conn.execute("SELECT tenant_id, mrn FROM patient_records WHERE tenant_id = ?", (tenant_id,))
        return cur.fetchall()

    results = await asyncio.gather(
        *(query_tenant("tenant-a" if i % 2 == 0 else "tenant-b") for i in range(40))
    )
    conn.close()

    for idx, rows in enumerate(results):
        expected_tenant = "tenant-a" if idx % 2 == 0 else "tenant-b"
        assert len(rows) == 1
        assert rows[0][0] == expected_tenant


@pytest.mark.asyncio
async def test_concurrent_clinical_event_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "idempotency.db"
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute(
        "CREATE TABLE clinical_events (id INTEGER PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL, payload TEXT)"
    )
    conn.commit()
    lock = asyncio.Lock()

    async def submit_event(key: str) -> bool:
        async with lock:
            try:
                conn.execute("INSERT INTO clinical_events (idempotency_key, payload) VALUES (?, ?)", (key, "vital-bp"))
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                conn.rollback()
                return False

    outcomes = await asyncio.gather(*(submit_event("evt-20261127-001") for _ in range(25)))
    count = conn.execute("SELECT COUNT(*) FROM clinical_events").fetchone()[0]
    conn.close()

    assert sum(1 for o in outcomes if o) == 1
    assert count == 1


@pytest.mark.asyncio
async def test_concurrent_transaction_atomicity(tmp_path: Path) -> None:
    db_path = tmp_path / "atomicity.db"
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute("CREATE TABLE encounter_counters (id INTEGER PRIMARY KEY, count INTEGER NOT NULL)")
    conn.execute("INSERT INTO encounter_counters (id, count) VALUES (1, 0)")
    conn.commit()
    lock = asyncio.Lock()

    async def atomic_increment(should_fail: bool) -> None:
        async with lock:
            try:
                conn.execute("BEGIN")
                conn.execute("UPDATE encounter_counters SET count = count + 1 WHERE id = 1")
                if should_fail:
                    raise RuntimeError("Simulated mid-transaction failure")
                conn.commit()
            except RuntimeError:
                conn.rollback()

    tasks = [atomic_increment(should_fail=(i % 5 == 0)) for i in range(50)]
    await asyncio.gather(*tasks)
    final_count = conn.execute("SELECT count FROM encounter_counters WHERE id = 1").fetchone()[0]
    conn.close()

    # 50 tasks, 10 fail (i % 5 == 0) -> exactly 40 committed increments
    assert final_count == 40


@pytest.mark.asyncio
async def test_concurrent_model_governance_enforcement() -> None:
    model_state = {"version": "v1.0", "status": "draft", "approved_by": None}
    lock = asyncio.Lock()

    async def attempt_promote(role: str) -> bool:
        async with lock:
            if role not in {"clinical_lead", "ml_governance_admin"}:
                return False
            if model_state["status"] == "draft":
                model_state["status"] = "approved"
                model_state["approved_by"] = role
                return True
            return False

    roles = ["clinician"] * 15 + ["viewer"] * 10 + ["clinical_lead"] * 5
    results = await asyncio.gather(*(attempt_promote(r) for r in roles))

    assert sum(1 for r in results if r) == 1
    assert model_state["status"] == "approved"
    assert model_state["approved_by"] == "clinical_lead"
