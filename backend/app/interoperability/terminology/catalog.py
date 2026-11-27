"""
Curated Public Clinical Terminology Reference Crosswalk (Phase 6E).

Contains a strictly bounded, verified subset of standard LOINC, SNOMED CT, and ICD-10
reference mappings for MediVora's vital signs, laboratory panels, and common clinical
concepts. Every mapping carries explicit licensing and attribution metadata.

NEVER redistributes full proprietary terminology databases or invents unverified codes:
unknown codes return `mapping_status="UNMAPPED"`, and ambiguous text matches return
`mapping_status="AMBIGUOUS"` with candidate alternatives while preserving `original_code`
and `original_text`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


LOINC_URI = "http://loinc.org"
SNOMED_URI = "http://snomed.info/sct"
ICD10_URI = "http://hl7.org/fhir/sid/icd-10"

LOINC_LICENSE_NOTICE = (
    "Regenstrief LOINC License Notice — subset reference only; "
    "full LOINC distribution subject to Regenstrief Institute license terms."
)
SNOMED_LICENSE_NOTICE = (
    "SNOMED International License Restriction — requires institutional affiliate "
    "license (or NRC India/NHA membership) before bulk redistribution."
)
ICD10_LICENSE_NOTICE = (
    "WHO ICD-10 reference metadata — subset crosswalk for non-commercial engineering validation."
)

TARGET_SYSTEM_META: Dict[str, Tuple[str, str]] = {
    "LOINC": (LOINC_URI, LOINC_LICENSE_NOTICE),
    "SNOMED_CT": (SNOMED_URI, SNOMED_LICENSE_NOTICE),
    "ABDM_SNOMED": (SNOMED_URI, SNOMED_LICENSE_NOTICE),
    "ICD_10": (ICD10_URI, ICD10_LICENSE_NOTICE),
}


@dataclass(frozen=True)
class CrosswalkEntry:
    source_system: str
    source_code: Optional[str]
    aliases: Tuple[str, ...]
    target_system: str
    target_code: str
    target_display: str
    provenance_source: str
    confidence: float = 1.0


CURATED_CROSSWALK: Tuple[CrosswalkEntry, ...] = (
    # --- Vital Signs (LOINC) ---
    CrosswalkEntry(
        "LOCAL_VITAL",
        "vital_signs_panel",
        ("vital signs panel", "vital signs"),
        "LOINC",
        "85353-1",
        "Vital signs, weight, height, head circumference, oxygen saturation and BMI panel",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "systolic_bp",
        ("systolic blood pressure", "systolic bp", "sbp"),
        "LOINC",
        "8480-6",
        "Systolic blood pressure",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "diastolic_bp",
        ("diastolic blood pressure", "diastolic bp", "dbp"),
        "LOINC",
        "8462-4",
        "Diastolic blood pressure",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "heart_rate",
        ("heart rate", "pulse", "hr"),
        "LOINC",
        "8867-4",
        "Heart rate",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "respiratory_rate",
        ("respiratory rate", "rr", "breathing rate"),
        "LOINC",
        "9279-1",
        "Respiratory rate",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "temperature_c",
        ("body temperature", "temperature", "temp"),
        "LOINC",
        "8310-5",
        "Body temperature",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "oxygen_saturation",
        ("oxygen saturation", "spo2", "pulse oximetry"),
        "LOINC",
        "59408-5",
        "Oxygen saturation in Arterial blood by Pulse oximetry",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "spo2_arterial",
        ("arterial oxygen saturation",),
        "LOINC",
        "2708-6",
        "Oxygen saturation in Arterial blood",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "bmi",
        ("body mass index", "bmi"),
        "LOINC",
        "39156-5",
        "Body mass index (BMI) [Ratio]",
        "LOINC_R4_VITAL_SIGNS_PROFILE",
    ),
    CrosswalkEntry(
        "LOCAL_VITAL",
        "blood_glucose",
        ("blood glucose", "point of care glucose"),
        "LOINC",
        "2339-0",
        "Glucose [Mass/volume] in Blood",
        "LOINC_CURATED_SUBSET",
    ),
    # --- Laboratory Tests (LOINC) ---
    CrosswalkEntry(
        "LOCAL_LAB",
        "glucose",
        ("glucose", "serum glucose", "plasma glucose", "fasting glucose"),
        "LOINC",
        "2345-7",
        "Glucose [Mass/volume] in Serum or Plasma",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "blood_glucose",
        ("blood glucose", "whole blood glucose"),
        "LOINC",
        "2339-0",
        "Glucose [Mass/volume] in Blood",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "creatinine",
        ("creatinine", "serum creatinine"),
        "LOINC",
        "2160-0",
        "Creatinine [Mass/volume] in Serum or Plasma",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "urea_nitrogen",
        ("urea nitrogen", "bun", "blood urea nitrogen"),
        "LOINC",
        "3094-0",
        "Urea nitrogen [Mass/volume] in Serum or Plasma",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "potassium",
        ("potassium", "serum potassium", "k+"),
        "LOINC",
        "2823-3",
        "Potassium [Moles/volume] in Serum or Plasma",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "sodium",
        ("sodium", "serum sodium", "na+"),
        "LOINC",
        "2951-2",
        "Sodium [Moles/volume] in Serum or Plasma",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "hemoglobin",
        ("hemoglobin", "hgb", "hb"),
        "LOINC",
        "718-7",
        "Hemoglobin [Mass/volume] in Blood",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "hba1c",
        ("hba1c", "hemoglobin a1c", "glycated hemoglobin"),
        "LOINC",
        "4548-4",
        "Hemoglobin A1c/Hemoglobin.total in Blood",
        "LOINC_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_LAB",
        "troponin_i",
        ("troponin i", "cardiac troponin i"),
        "LOINC",
        "10839-9",
        "Troponin I.cardiac [Mass/volume] in Serum or Plasma",
        "LOINC_CURATED_SUBSET",
    ),
    # --- Conditions (ICD-10 & SNOMED CT curated Synthea/seed crosswalk) ---
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "I10",
        ("essential hypertension", "hypertension"),
        "ICD_10",
        "I10",
        "Essential (primary) hypertension",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "59621000",
        ("essential hypertension", "hypertension"),
        "ICD_10",
        "I10",
        "Essential (primary) hypertension",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "I10",
        ("essential hypertension", "hypertension"),
        "SNOMED_CT",
        "59621000",
        "Essential hypertension (disorder)",
        "SNOMED_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "E11.9",
        ("type 2 diabetes mellitus", "type 2 diabetes", "t2dm"),
        "ICD_10",
        "E11.9",
        "Type 2 diabetes mellitus without complications",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "E10.9",
        ("type 1 diabetes mellitus", "type 1 diabetes", "t1dm"),
        "ICD_10",
        "E10.9",
        "Type 1 diabetes mellitus without complications",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "44054006",
        ("type 2 diabetes mellitus", "type 2 diabetes", "t2dm"),
        "ICD_10",
        "E11.9",
        "Type 2 diabetes mellitus without complications",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "E11.9",
        ("type 2 diabetes mellitus", "type 2 diabetes", "t2dm"),
        "SNOMED_CT",
        "44054006",
        "Diabetes mellitus type 2 (disorder)",
        "SNOMED_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "I50.9",
        ("heart failure", "chronic heart failure", "congestive heart failure"),
        "ICD_10",
        "I50.9",
        "Heart failure, unspecified",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "84114007",
        ("heart failure", "chronic heart failure", "congestive heart failure"),
        "ICD_10",
        "I50.9",
        "Heart failure, unspecified",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "I50.9",
        ("heart failure", "chronic heart failure", "congestive heart failure"),
        "SNOMED_CT",
        "84114007",
        "Heart failure (disorder)",
        "SNOMED_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "J44.9",
        ("copd", "chronic obstructive pulmonary disease"),
        "ICD_10",
        "J44.9",
        "Chronic obstructive pulmonary disease, unspecified",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "J18.9",
        ("pneumonia", "community acquired pneumonia"),
        "ICD_10",
        "J18.9",
        "Pneumonia, unspecified organism",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "A41.9",
        ("sepsis", "septicemia"),
        "ICD_10",
        "A41.9",
        "Sepsis, unspecified organism",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "N18.9",
        ("chronic kidney disease", "ckd"),
        "ICD_10",
        "N18.9",
        "Chronic kidney disease, unspecified",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "I48.91",
        ("atrial fibrillation", "afib"),
        "ICD_10",
        "I48.91",
        "Unspecified atrial fibrillation",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_CONDITION",
        "J45.909",
        ("asthma", "bronchial asthma"),
        "ICD_10",
        "J45.909",
        "Unspecified asthma, uncomplicated",
        "WHO_ICD10_CURATED_SUBSET",
    ),
    # --- Allergies & Procedures & Medications (curated SNOMED CT subset) ---
    CrosswalkEntry(
        "LOCAL_ALLERGY",
        "penicillin",
        ("penicillin", "penicillin allergy"),
        "SNOMED_CT",
        "91936005",
        "Allergy to penicillin (finding)",
        "SNOMED_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_PROCEDURE",
        "appendectomy",
        ("appendectomy", "laparoscopic appendectomy"),
        "SNOMED_CT",
        "80146002",
        "Excision of appendix (procedure)",
        "SNOMED_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_PROCEDURE",
        "cholecystectomy",
        ("cholecystectomy", "laparoscopic cholecystectomy"),
        "SNOMED_CT",
        "38102005",
        "Cholecystectomy (procedure)",
        "SNOMED_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_MEDICATION",
        "metformin",
        ("metformin", "metformin hydrochloride"),
        "SNOMED_CT",
        "109081006",
        "Metformin (substance)",
        "SNOMED_CURATED_SUBSET",
    ),
    CrosswalkEntry(
        "LOCAL_MEDICATION",
        "lisinopril",
        ("lisinopril",),
        "SNOMED_CT",
        "386873009",
        "Lisinopril (substance)",
        "SNOMED_CURATED_SUBSET",
    ),
)

# Explicit ambiguous source texts where forcing a single clinical code is unsafe
_AMBIGUOUS_CONCEPT_ALIASES: Dict[Tuple[str, str], List[Dict[str, str]]] = {
    ("ICD_10", "diabetes"): [
        {"code": "E10.9", "display": "Type 1 diabetes mellitus without complications"},
        {"code": "E11.9", "display": "Type 2 diabetes mellitus without complications"},
    ],
    ("ICD_10", "diabetes mellitus"): [
        {"code": "E10.9", "display": "Type 1 diabetes mellitus without complications"},
        {"code": "E11.9", "display": "Type 2 diabetes mellitus without complications"},
    ],
    ("ICD_10", "chest pain"): [
        {"code": "R07.9", "display": "Chest pain, unspecified"},
        {"code": "I20.9", "display": "Angina pectoris, unspecified"},
    ],
    ("LOINC", "bp"): [
        {"code": "8480-6", "display": "Systolic blood pressure"},
        {"code": "8462-4", "display": "Diastolic blood pressure"},
    ],
    ("LOINC", "blood pressure"): [
        {"code": "8480-6", "display": "Systolic blood pressure"},
        {"code": "8462-4", "display": "Diastolic blood pressure"},
    ],
}


def _norm(value: Optional[str]) -> str:
    if not value:
        return ""
    return " ".join(str(value).strip().lower().split())


def map_clinical_code(
    source_system: str,
    source_code: Optional[str],
    source_display: Optional[str],
    target_system: str,
) -> Dict[str, Any]:
    """
    Map a clinical concept deterministically against the curated reference crosswalk.

    - Preserves `original_code` and `original_text` unconditionally.
    - Returns `mapping_status="UNMAPPED"` for unknown codes/terms (never invents codes).
    - Returns `mapping_status="AMBIGUOUS"` with `alternatives` when source text matches
      multiple clinical concepts (never force-picks one).
    """
    norm_target = (target_system or "LOINC").strip().upper()
    norm_src_sys = (source_system or "LOCAL").strip().upper()
    effective_target = "SNOMED_CT" if norm_target == "ABDM_SNOMED" else norm_target
    system_uri, license_notice = TARGET_SYSTEM_META.get(
        norm_target,
        (f"urn:medivora:terminology:{norm_target.lower()}", "Unrecognized target code system"),
    )

    norm_code = _norm(source_code)
    norm_disp = _norm(source_display)

    # 1. Exact code match within target system (e.g., already ICD-10 / LOINC / SNOMED)
    if norm_code:
        code_matches = [
            entry
            for entry in CURATED_CROSSWALK
            if entry.target_system == effective_target
            and (
                _norm(entry.source_code) == norm_code
                or _norm(entry.target_code) == norm_code
            )
            and (
                norm_src_sys in {"", "LOCAL", "ANY"}
                or entry.source_system == norm_src_sys
                or _norm(entry.target_code) == norm_code
            )
        ]
        # Deduplicate by target_code
        unique_by_code = {m.target_code: m for m in code_matches}
        if len(unique_by_code) == 1:
            match = next(iter(unique_by_code.values()))
            return {
                "source_system": source_system,
                "target_system": norm_target,
                "system": system_uri,
                "code": match.target_code,
                "display": match.target_display,
                "target_code": match.target_code,
                "target_display": match.target_display,
                "mapping_status": "MAPPED",
                "provenance_source": match.provenance_source,
                "license_notice": license_notice,
                "confidence": match.confidence,
                "original_code": source_code,
                "original_text": source_display,
                "alternatives": [],
            }
        if len(unique_by_code) > 1:
            return {
                "source_system": source_system,
                "target_system": norm_target,
                "system": None,
                "code": None,
                "display": None,
                "target_code": None,
                "target_display": None,
                "mapping_status": "AMBIGUOUS",
                "provenance_source": "CURATED_CROSSWALK_MULTI_MATCH",
                "license_notice": license_notice,
                "confidence": 0.0,
                "original_code": source_code,
                "original_text": source_display,
                "alternatives": [
                    {"code": m.target_code, "display": m.target_display}
                    for m in unique_by_code.values()
                ],
            }

    # 2. Explicit ambiguity guard on underspecified display text
    if norm_disp and (effective_target, norm_disp) in _AMBIGUOUS_CONCEPT_ALIASES:
        return {
            "source_system": source_system,
            "target_system": norm_target,
            "system": None,
            "code": None,
            "display": None,
            "target_code": None,
            "target_display": None,
            "mapping_status": "AMBIGUOUS",
            "provenance_source": "CURATED_CROSSWALK_AMBIGUITY_GUARD",
            "license_notice": license_notice,
            "confidence": 0.0,
            "original_code": source_code,
            "original_text": source_display,
            "alternatives": _AMBIGUOUS_CONCEPT_ALIASES[(effective_target, norm_disp)],
        }

    # 3. Alias / display match (only when unambiguous!)
    if norm_disp:
        disp_matches = [
            entry
            for entry in CURATED_CROSSWALK
            if entry.target_system == effective_target
            and norm_disp in entry.aliases
            and (norm_src_sys in {"", "LOCAL", "ANY"} or entry.source_system == norm_src_sys)
        ]
        if not disp_matches:
            # Fallback across source_system only when target_system matches and alias is exact
            disp_matches = [
                entry
                for entry in CURATED_CROSSWALK
                if entry.target_system == effective_target and norm_disp in entry.aliases
            ]
        unique_by_code = {m.target_code: m for m in disp_matches}
        if len(unique_by_code) == 1:
            match = next(iter(unique_by_code.values()))
            return {
                "source_system": source_system,
                "target_system": norm_target,
                "system": system_uri,
                "code": match.target_code,
                "display": match.target_display,
                "target_code": match.target_code,
                "target_display": match.target_display,
                "mapping_status": "MAPPED",
                "provenance_source": match.provenance_source,
                "license_notice": license_notice,
                "confidence": match.confidence,
                "original_code": source_code,
                "original_text": source_display,
                "alternatives": [],
            }
        if len(unique_by_code) > 1:
            return {
                "source_system": source_system,
                "target_system": norm_target,
                "system": None,
                "code": None,
                "display": None,
                "target_code": None,
                "target_display": None,
                "mapping_status": "AMBIGUOUS",
                "provenance_source": "CURATED_CROSSWALK_MULTI_MATCH",
                "license_notice": license_notice,
                "confidence": 0.0,
                "original_code": source_code,
                "original_text": source_display,
                "alternatives": [
                    {"code": m.target_code, "display": m.target_display}
                    for m in unique_by_code.values()
                ],
            }

    # 4. Unmapped fail-honest return
    return {
        "source_system": source_system,
        "target_system": norm_target,
        "system": None,
        "code": None,
        "display": None,
        "target_code": None,
        "target_display": None,
        "mapping_status": "UNMAPPED",
        "provenance_source": "CURATED_CROSSWALK_NO_MATCH",
        "license_notice": license_notice,
        "confidence": 0.0,
        "original_code": source_code,
        "original_text": source_display,
        "alternatives": [],
    }
