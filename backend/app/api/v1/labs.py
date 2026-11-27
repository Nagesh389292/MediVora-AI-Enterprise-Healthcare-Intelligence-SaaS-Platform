import uuid
from typing import List, Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from app.core.database import get_db
from app.models.all_models import (
    LabOrder, LabResult, LabTestCatalog, Encounter, Patient, AlertNotification, User, AuditLog
)
from app.schemas.lab import (
    LabOrderCreate, LabOrderResponse, SubmitLabResultsRequest, LabCatalogResponse
)
from app.api.deps import get_current_user, require_roles, verify_patient_access

router = APIRouter(prefix="/labs", tags=["Diagnostics & Lab Management"])

# Standard Diagnostic Test Catalog
DEFAULT_LAB_CATALOG = [
    {
        "test_code": "CBC-001",
        "test_name": "Complete Blood Count (CBC) with Differential",
        "category": "Hematology",
        "specimen": "Whole Blood (EDTA)",
        "unit": "cells/mcL",
        "ref_low": 4500.0,
        "ref_high": 11000.0,
        "critical_low": 2000.0,
        "critical_high": 30000.0,
        "description": "Evaluates overall health and detects broad range of disorders including anemia and infection."
    },
    {
        "test_code": "GLU-002",
        "test_name": "Fasting Plasma Glucose",
        "category": "Biochemistry",
        "specimen": "Plasma (Sodium Fluoride)",
        "unit": "mg/dL",
        "ref_low": 70.0,
        "ref_high": 99.0,
        "critical_low": 45.0,
        "critical_high": 300.0,
        "description": "Primary diagnostic marker for diabetes mellitus and impaired glucose regulation."
    },
    {
        "test_code": "HBA1C-003",
        "test_name": "Glycated Hemoglobin (HbA1c)",
        "category": "Biochemistry",
        "specimen": "Whole Blood (EDTA)",
        "unit": "%",
        "ref_low": 4.0,
        "ref_high": 5.6,
        "critical_low": 3.0,
        "critical_high": 14.0,
        "description": "Measures average blood glucose levels over the preceding 2 to 3 months."
    },
    {
        "test_code": "LIPID-004",
        "test_name": "Lipid Profile Panel (Total / HDL / LDL / Triglycerides)",
        "category": "Biochemistry",
        "specimen": "Serum",
        "unit": "mg/dL",
        "ref_low": 120.0,
        "ref_high": 200.0,
        "critical_low": 80.0,
        "critical_high": 400.0,
        "description": "Cardiovascular risk stratification profiling lipid cholesterol fractions."
    },
    {
        "test_code": "LFT-005",
        "test_name": "Comprehensive Liver Function Test (ALT / AST / Bilirubin)",
        "category": "Biochemistry",
        "specimen": "Serum",
        "unit": "U/L",
        "ref_low": 7.0,
        "ref_high": 56.0,
        "critical_low": 2.0,
        "critical_high": 500.0,
        "description": "Screens for hepatic injury, hepatitis, cirrhosis, and hepatotoxic medication reactions."
    },
    {
        "test_code": "K-006",
        "test_name": "Serum Potassium (K+)",
        "category": "Biochemistry",
        "specimen": "Serum",
        "unit": "mEq/L",
        "ref_low": 3.5,
        "ref_high": 5.1,
        "critical_low": 2.8,
        "critical_high": 6.2,
        "description": "Essential electrolyte monitoring for cardiac conduction abnormalities and renal function."
    },
    {
        "test_code": "TSH-007",
        "test_name": "Thyroid Stimulating Hormone (TSH)",
        "category": "Endocrinology",
        "specimen": "Serum",
        "unit": "mIU/L",
        "ref_low": 0.4,
        "ref_high": 4.0,
        "critical_low": 0.01,
        "critical_high": 20.0,
        "description": "Screening marker for hypothyroidism and hyperthyroidism."
    }
]


@router.get("/catalog", response_model=List[LabCatalogResponse])
async def get_lab_catalog(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Retrieve standard diagnostic test catalog with reference boundaries."""
    res = await db.execute(select(LabTestCatalog))
    items = res.scalars().all()
    if not items:
        # Seed default catalog items
        for d in DEFAULT_LAB_CATALOG:
            cat_item = LabTestCatalog(
                id=str(uuid.uuid4()),
                test_code=d["test_code"],
                test_name=d["test_name"],
                category=d["category"],
                specimen=d["specimen"],
                unit=d["unit"],
                ref_low=d["ref_low"],
                ref_high=d["ref_high"],
                critical_low=d["critical_low"],
                critical_high=d["critical_high"],
                description=d["description"]
            )
            db.add(cat_item)
        await db.commit()
        res_fresh = await db.execute(select(LabTestCatalog))
        items = res_fresh.scalars().all()

    return list(items)


@router.post("/orders", response_model=LabOrderResponse, status_code=status.HTTP_201_CREATED)
async def create_lab_order(
    req: LabOrderCreate,
    current_user: User = Depends(require_roles(["DOCTOR"])),
    db: AsyncSession = Depends(get_db)
):
    """Physician orders laboratory diagnostic tests for a patient (Doctors only)."""
    patient = await verify_patient_access(req.patient_id, current_user, db)

    res_enc = await db.execute(
        select(Encounter).where(
            Encounter.id == req.encounter_id,
            Encounter.organization_id == current_user.organization_id,
        )
    )
    enc = res_enc.scalars().first()
    if not enc or enc.patient_id != patient.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Encounter invalid or does not correspond to the specified patient"
        )

    order = LabOrder(
        organization_id=current_user.organization_id,
        encounter_id=enc.id,
        patient_id=patient.id,
        ordered_by=current_user.id,
        status="ORDERED",
        specimen_type=req.specimen_type,
        priority=req.priority.upper(),
        order_date=datetime.now(timezone.utc)
    )
    db.add(order)
    await db.flush()

    for t in req.tests:
        result_placeholder = LabResult(
            order_id=order.id,
            test_name=t.test_name,
            category=t.category,
            result_value="PENDING",
            unit=t.unit,
            ref_low=t.ref_low,
            ref_high=t.ref_high,
            is_abnormal=False,
            is_critical=False
        )
        db.add(result_placeholder)

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="ORDER_LAB_TEST",
        resource_type="LAB_ORDER",
        resource_id=order.id,
        details={"patient_mrn": patient.mrn, "test_count": len(req.tests), "priority": req.priority}
    )
    db.add(audit)
    await db.commit()

    res = await db.execute(
        select(LabOrder)
        .options(selectinload(LabOrder.results))
        .where(LabOrder.id == order.id)
    )
    return res.scalars().first()


@router.get("/orders", response_model=List[LabOrderResponse])
async def list_lab_orders(
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: User = Depends(require_roles(["DOCTOR", "LAB_TECH", "ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """List lab orders across the department with optional status filtering."""
    query = (
        select(LabOrder)
        .options(selectinload(LabOrder.results))
        .where(LabOrder.organization_id == current_user.organization_id)
        .order_by(LabOrder.order_date.desc())
    )
    if status_filter:
        query = query.where(LabOrder.status == status_filter.upper())

    orders = (await db.execute(query)).scalars().all()
    return list(orders)


@router.get("/orders/{order_id}", response_model=LabOrderResponse)
async def get_lab_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve detailed lab order and test results."""
    res = await db.execute(
        select(LabOrder)
        .options(selectinload(LabOrder.results))
        .where(LabOrder.id == order_id)
    )
    order = res.scalars().first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")
    if order.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization access denied")

    await verify_patient_access(order.patient_id, current_user, db, allow_caregiver=False)
    return order


@router.put("/orders/{order_id}/results", response_model=LabOrderResponse)
async def submit_lab_results(
    order_id: str,
    req: SubmitLabResultsRequest,
    current_user: User = Depends(require_roles(["LAB_TECH", "DOCTOR"])),
    db: AsyncSession = Depends(get_db)
):
    """
    Lab technologist records specimen test results, evaluates reference ranges,
    and automatically triggers critical clinical alerts for life-threatening values.
    """
    res = await db.execute(
        select(LabOrder)
        .options(selectinload(LabOrder.results))
        .where(LabOrder.id == order_id)
    )
    order = res.scalars().first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")

    if order.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization update denied")

    res_pat = await db.execute(
        select(Patient).where(
            Patient.id == order.patient_id,
            Patient.organization_id == current_user.organization_id,
        )
    )
    patient = res_pat.scalars().first()

    critical_items = []
    # Clear existing placeholders and replace with validated results
    for existing in list(order.results):
        await db.delete(existing)
    order.results.clear()
    await db.flush()

    for item in req.results:
        is_abnormal = False
        is_critical = False

        # Automated Reference Range Evaluation
        try:
            num_val = float(item.result_value)
            if item.ref_low is not None and num_val < item.ref_low:
                is_abnormal = True
                if num_val <= item.ref_low * 0.75:  # 25% below lower boundary
                    is_critical = True
            elif item.ref_high is not None and num_val > item.ref_high:
                is_abnormal = True
                if num_val >= item.ref_high * 1.25:  # 25% above upper boundary (e.g. K >= 6.38 mmol/L)
                    is_critical = True
        except ValueError:
            # Categorical evaluation
            if item.result_value.upper() in ["POSITIVE", "REACTIVE", "HIGH RISK"]:
                is_abnormal = True

        result = LabResult(
            id=str(uuid.uuid4()),
            order_id=order.id,
            test_name=item.test_name,
            category=item.category,
            result_value=item.result_value,
            unit=item.unit,
            ref_low=item.ref_low,
            ref_high=item.ref_high,
            is_abnormal=is_abnormal,
            is_critical=is_critical,
            verified_by=current_user.id,
            verified_at=datetime.now(timezone.utc)
        )
        db.add(result)
        order.results.append(result)

        if is_critical:
            critical_items.append(f"{item.test_name}: {item.result_value} {item.unit or ''}")

    order.status = req.order_status.upper()

    # Trigger critical alert if critical diagnostic values were detected
    if critical_items and patient:
        alert = AlertNotification(
            id=str(uuid.uuid4()),
            organization_id=order.organization_id,
            patient_id=patient.id,
            alert_type="CRITICAL_LAB",
            severity="CRITICAL",
            message=f"Critical Diagnostic Alert for {patient.first_name} {patient.last_name} ({patient.mrn}): " + "; ".join(critical_items)
        )
        db.add(alert)

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="ENTER_LAB_RESULTS",
        resource_type="LAB_ORDER",
        resource_id=order.id,
        details={"critical_findings": len(critical_items)}
    )
    db.add(audit)
    await db.commit()

    res_updated = await db.execute(
        select(LabOrder)
        .options(selectinload(LabOrder.results))
        .where(LabOrder.id == order.id)
    )
    return res_updated.scalars().first()
