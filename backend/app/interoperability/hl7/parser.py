"""
Pure-Python HL7 v2 ER7 Parser, Structural Validator & ACK Builder (Phase 6E).

Supports:
  - CR / LF / CRLF segment splitting (`MSH`, `EVN`, `PID`, `PV1`, `ORC`, `OBR`, `OBX`, `NTE`)
  - Encoding characters (`MSH-1` field separator, `MSH-2` component/repetition/escape/subcomponent)
  - `MSH-9` message types: `ADT^A01`, `ADT^A02`, `ADT^A03`, `ADT^A04`, `ADT^A08`, `ORU^R01`
  - `MSH-10` message control ID
  - `PID-3` (MRN / external ID + assigning authority system), `PID-5`, `PID-7`, `PID-8`
  - `PV1-2`, `PV1-3`, `PV1-19`, `PV1-44`, `PV1-45`
  - `ORC`, `OBR-4`, `OBR-16`, `OBR-25`
  - `OBX-2`, `OBX-3`, `OBX-5`, `OBX-6`, `OBX-7`, `OBX-8`, `OBX-11` (abnormal flags & units)
  - Compliant HL7 v2 ACK generation (`MSH|...|ACK^...`, `MSA|AA/AE/AR`, `ERR`)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Dict, List, Optional, Tuple

SUPPORTED_HL7_MESSAGE_TYPES = {
    "ADT^A01",
    "ADT^A02",
    "ADT^A03",
    "ADT^A04",
    "ADT^A08",
    "ORU^R01",
}

_ABNORMAL_FLAG_MAP = {"H", "L", "HH", "LL", "A", "AA", ">", "<"}
_CRITICAL_FLAG_MAP = {"HH", "LL", "AA", "CRITICAL"}


@dataclass
class Hl7PatientInfo:
    external_id: str
    identifier_system: str
    last_name: str
    first_name: str
    date_of_birth: str
    gender: str
    phone: Optional[str] = None


@dataclass
class Hl7VisitInfo:
    patient_class: str = "OUTPATIENT"
    assigned_location: Optional[str] = None
    visit_number: Optional[str] = None
    admit_datetime: Optional[datetime] = None
    discharge_datetime: Optional[datetime] = None


@dataclass
class Hl7Order:
    placer_order_number: Optional[str] = None
    filler_order_number: Optional[str] = None
    service_code: Optional[str] = None
    service_text: Optional[str] = None
    service_system: Optional[str] = None
    ordering_provider: Optional[str] = None
    result_status: Optional[str] = None
    observation_datetime: Optional[datetime] = None


@dataclass
class Hl7Observation:
    value_type: str
    code: Optional[str]
    text: str
    coding_system: Optional[str]
    value: str
    numeric_value: Optional[float] = None
    unit: Optional[str] = None
    reference_range: Optional[str] = None
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    abnormal_flags: Optional[str] = None
    is_abnormal: bool = False
    is_critical: bool = False
    result_status: Optional[str] = None
    notes: List[str] = field(default_factory=list)


@dataclass
class Hl7Message:
    raw_message: str
    field_sep: str = "|"
    encoding_chars: str = "^~\\&"
    sending_application: str = ""
    sending_facility: str = ""
    receiving_application: str = ""
    receiving_facility: str = ""
    message_datetime: Optional[datetime] = None
    message_type: str = "UNKNOWN"
    message_control_id: Optional[str] = None
    version_id: str = "2.5.1"
    patient: Optional[Hl7PatientInfo] = None
    visit: Optional[Hl7VisitInfo] = None
    orders: List[Hl7Order] = field(default_factory=list)
    observations: List[Hl7Observation] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    validation_errors: List[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.validation_errors) == 0


def _split_components(value: str, comp_sep: str) -> List[str]:
    return value.split(comp_sep) if value else []


def _parse_hl7_datetime(raw: str) -> Optional[datetime]:
    cleaned = raw.strip()
    if not cleaned:
        return None
    # Strip timezone suffix like +0530 / -0500 / Z if present
    cleaned = re.sub(r"([+-]\d{4}|Z)$", "", cleaned)
    for fmt, length in (
        ("%Y%m%d%H%M%S", 14),
        ("%Y%m%d%H%M", 12),
        ("%Y%m%d", 8),
    ):
        if len(cleaned) >= length and cleaned[:length].isdigit():
            try:
                return datetime.strptime(cleaned[:length], fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                return None
    return None


def _parse_dob(raw: str) -> Tuple[Optional[str], Optional[str]]:
    cleaned = raw.strip()
    if not cleaned:
        return "1970-01-01", None
    if len(cleaned) >= 8 and cleaned[:8].isdigit():
        try:
            dt = datetime.strptime(cleaned[:8], "%Y%m%d")
            return dt.strftime("%Y-%m-%d"), None
        except ValueError:
            return None, f"Invalid PID-7 date_of_birth '{raw}'."
    return None, f"Malformed PID-7 date_of_birth '{raw}'; expected YYYYMMDD."


def _normalize_gender(raw: str) -> str:
    val = raw.strip().upper()
    if val in {"M", "MALE"}:
        return "MALE"
    if val in {"F", "FEMALE"}:
        return "FEMALE"
    return "OTHER"


def _normalize_patient_class(raw: str) -> str:
    val = raw.strip().upper()
    mapping: Dict[str, str] = {
        "I": "INPATIENT",
        "INPATIENT": "INPATIENT",
        "O": "OUTPATIENT",
        "OUTPATIENT": "OUTPATIENT",
        "E": "EMERGENCY",
        "EMERGENCY": "EMERGENCY",
    }
    return mapping.get(val, "OUTPATIENT")


def _parse_reference_range(raw: str) -> Tuple[Optional[float], Optional[float]]:
    text = raw.strip()
    if not text:
        return None, None
    match = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[-–]\s*(-?\d+(?:\.\d+)?)\s*$", text)
    if match:
        return float(match.group(1)), float(match.group(2))
    lt_match = re.match(r"^\s*<\s*=?\s*(-?\d+(?:\.\d+)?)\s*$", text)
    if lt_match:
        return None, float(lt_match.group(1))
    gt_match = re.match(r"^\s*>\s*=?\s*(-?\d+(?:\.\d+)?)\s*$", text)
    if gt_match:
        return float(gt_match.group(1)), None
    return None, None


def _safe_field(fields: List[str], index_1_based: int) -> str:
    if index_1_based < len(fields):
        return fields[index_1_based]
    return ""


def parse_hl7_message(raw_message: str) -> Hl7Message:
    """Parse an HL7 v2 ER7 string and collect structured validation errors without raising."""
    msg = Hl7Message(raw_message=raw_message)
    if not raw_message or not raw_message.strip():
        msg.validation_errors.append("Empty HL7 v2 payload.")
        return msg

    normalized = raw_message.replace("\r\n", "\r").replace("\n", "\r")
    lines = [line for line in normalized.split("\r") if line.strip()]
    if not lines:
        msg.validation_errors.append("No HL7 segments found.")
        return msg

    msh_line = lines[0].strip()
    if not msh_line.startswith("MSH") or len(msh_line) < 9:
        msg.validation_errors.append("Message must begin with a valid MSH segment.")
        return msg

    field_sep = msh_line[3]
    msg.field_sep = field_sep
    msh_parts = msh_line.split(field_sep)
    if len(msh_parts) < 2 or len(msh_parts[1]) < 4:
        msg.validation_errors.append("Invalid MSH-2 encoding characters.")
        return msg

    enc_chars = msh_parts[1]
    msg.encoding_chars = enc_chars
    comp_sep = enc_chars[0]
    rep_sep = enc_chars[1]

    # On MSH, msh_parts[1] is MSH-2, so MSH-N maps to msh_parts[N - 1]
    def _msh(idx: int) -> str:
        arr_idx = idx - 1
        return msh_parts[arr_idx].strip() if 0 <= arr_idx < len(msh_parts) else ""

    msg.sending_application = _msh(3)
    msg.sending_facility = _msh(4)
    msg.receiving_application = _msh(5)
    msg.receiving_facility = _msh(6)
    msg.message_datetime = _parse_hl7_datetime(_msh(7))

    raw_msh9 = _msh(9)
    msh9_comps = _split_components(raw_msh9, comp_sep)
    if len(msh9_comps) >= 2 and msh9_comps[0] and msh9_comps[1]:
        msg.message_type = f"{msh9_comps[0].strip().upper()}^{msh9_comps[1].strip().upper()}"
    else:
        msg.message_type = raw_msh9.strip().upper() or "UNKNOWN"
        msg.validation_errors.append("Missing or malformed MSH-9 message type (expected CODE^TRIGGER).")

    if msg.message_type not in SUPPORTED_HL7_MESSAGE_TYPES and not msg.validation_errors:
        msg.validation_errors.append(
            f"Unsupported HL7 message type '{msg.message_type}'. Supported: {sorted(SUPPORTED_HL7_MESSAGE_TYPES)}."
        )

    control_id = _msh(10)
    if not control_id:
        msg.validation_errors.append("Missing required MSH-10 message control ID.")
    else:
        msg.message_control_id = control_id

    if _msh(12):
        msg.version_id = _msh(12)

    pid_seen = False
    pv1_seen = False
    evn_ts: Optional[datetime] = None
    last_order: Optional[Hl7Order] = None
    last_obs: Optional[Hl7Observation] = None

    for seg_line in lines[1:]:
        parts = seg_line.split(field_sep)
        seg_name = parts[0].strip().upper()

        if seg_name == "EVN":
            evn_ts = _parse_hl7_datetime(_safe_field(parts, 2)) or _parse_hl7_datetime(_safe_field(parts, 6))

        elif seg_name == "PID":
            pid_seen = True
            pid3_raw = _safe_field(parts, 3).strip()
            pid3_reps = [r for r in pid3_raw.split(rep_sep) if r.strip()] if pid3_raw else []
            ext_id = ""
            ext_system = "urn:medivora:hl7:mrn"
            if pid3_reps:
                pid3_comps = _split_components(pid3_reps[0], comp_sep)
                ext_id = pid3_comps[0].strip() if pid3_comps else ""
                if len(pid3_comps) >= 4 and pid3_comps[3].strip():
                    ext_system = f"urn:hl7:assigning-authority:{pid3_comps[3].strip()}"
                elif len(pid3_comps) >= 5 and pid3_comps[4].strip():
                    ext_system = f"urn:hl7:id-type:{pid3_comps[4].strip()}"

            if not ext_id:
                msg.validation_errors.append("Missing required PID-3 patient identifier (MRN).")

            pid5_raw = _safe_field(parts, 5).strip()
            pid5_comps = _split_components(pid5_raw, comp_sep)
            last_name = pid5_comps[0].strip() if len(pid5_comps) >= 1 else ""
            first_name = pid5_comps[1].strip() if len(pid5_comps) >= 2 else ""
            if not last_name and not first_name:
                msg.validation_errors.append("Missing required PID-5 patient name.")
            if not first_name:
                first_name = "Unknown"
            if not last_name:
                last_name = "Unknown"

            dob_str, dob_err = _parse_dob(_safe_field(parts, 7))
            if dob_err:
                msg.validation_errors.append(dob_err)

            gender = _normalize_gender(_safe_field(parts, 8))
            phone = _safe_field(parts, 13).strip() or None
            if ext_id:
                msg.patient = Hl7PatientInfo(
                    external_id=ext_id,
                    identifier_system=ext_system,
                    last_name=last_name,
                    first_name=first_name,
                    date_of_birth=dob_str or "1970-01-01",
                    gender=gender,
                    phone=phone,
                )

        elif seg_name == "PV1":
            pv1_seen = True
            pv1_2 = _normalize_patient_class(_safe_field(parts, 2))
            pv1_3 = _safe_field(parts, 3).strip() or None
            pv1_19_raw = _safe_field(parts, 19).strip()
            pv1_19 = _split_components(pv1_19_raw, comp_sep)[0].strip() if pv1_19_raw else None
            admit_dt = _parse_hl7_datetime(_safe_field(parts, 44))
            discharge_dt = _parse_hl7_datetime(_safe_field(parts, 45))
            msg.visit = Hl7VisitInfo(
                patient_class=pv1_2,
                assigned_location=pv1_3,
                visit_number=pv1_19 or None,
                admit_datetime=admit_dt,
                discharge_datetime=discharge_dt,
            )

        elif seg_name == "ORC":
            placer = _safe_field(parts, 2).strip() or None
            filler = _safe_field(parts, 3).strip() or None
            if last_order is None or last_order.service_code is not None:
                last_order = Hl7Order(placer_order_number=placer, filler_order_number=filler)
                msg.orders.append(last_order)
            else:
                last_order.placer_order_number = last_order.placer_order_number or placer
                last_order.filler_order_number = last_order.filler_order_number or filler

        elif seg_name == "OBR":
            obr4_comps = _split_components(_safe_field(parts, 4).strip(), comp_sep)
            svc_code = obr4_comps[0].strip() if len(obr4_comps) >= 1 and obr4_comps[0].strip() else None
            svc_text = obr4_comps[1].strip() if len(obr4_comps) >= 2 and obr4_comps[1].strip() else svc_code
            svc_sys = obr4_comps[2].strip() if len(obr4_comps) >= 3 and obr4_comps[2].strip() else None
            if not svc_code and not svc_text:
                msg.validation_errors.append("OBR-4 universal service identifier is empty.")

            order_obj = last_order if (last_order is not None and last_order.service_code is None) else Hl7Order()
            if order_obj not in msg.orders:
                msg.orders.append(order_obj)
            order_obj.placer_order_number = order_obj.placer_order_number or (_safe_field(parts, 2).strip() or None)
            order_obj.filler_order_number = order_obj.filler_order_number or (_safe_field(parts, 3).strip() or None)
            order_obj.service_code = svc_code
            order_obj.service_text = svc_text
            order_obj.service_system = svc_sys
            order_obj.observation_datetime = _parse_hl7_datetime(_safe_field(parts, 7))
            order_obj.ordering_provider = _safe_field(parts, 16).strip() or None
            order_obj.result_status = _safe_field(parts, 25).strip() or None
            last_order = order_obj
            last_obs = None

        elif seg_name == "OBX":
            val_type = (_safe_field(parts, 2).strip() or "ST").upper()
            obx3_comps = _split_components(_safe_field(parts, 3).strip(), comp_sep)
            obs_code = obx3_comps[0].strip() if len(obx3_comps) >= 1 and obx3_comps[0].strip() else None
            obs_text = obx3_comps[1].strip() if len(obx3_comps) >= 2 and obx3_comps[1].strip() else (obs_code or "")
            obs_sys = obx3_comps[2].strip() if len(obx3_comps) >= 3 and obx3_comps[2].strip() else None
            if not obs_code and not obs_text:
                msg.validation_errors.append("OBX-3 observation identifier is required.")

            raw_val = _safe_field(parts, 5).strip()
            if not raw_val:
                msg.validation_errors.append(f"OBX-5 observation value missing for '{obs_text or obs_code}'.")

            numeric_val: Optional[float] = None
            if val_type == "NM" and raw_val:
                try:
                    numeric_val = float(raw_val)
                except ValueError:
                    msg.validation_errors.append(
                        f"OBX-5 value '{raw_val}' is not numeric for NM observation '{obs_text or obs_code}'."
                    )

            unit_comps = _split_components(_safe_field(parts, 6).strip(), comp_sep)
            unit = unit_comps[0].strip() if unit_comps and unit_comps[0].strip() else None
            ref_range = _safe_field(parts, 7).strip() or None
            ref_low, ref_high = _parse_reference_range(ref_range or "")
            abn_raw = _safe_field(parts, 8).strip().upper()
            abn_flags = abn_raw or None
            res_status = _safe_field(parts, 11).strip().upper() or "F"

            is_abn = False
            is_crit = False
            if abn_raw:
                tokens = {tok.strip() for tok in abn_raw.split(comp_sep) if tok.strip()}
                is_abn = bool(tokens & _ABNORMAL_FLAG_MAP)
                is_crit = bool(tokens & _CRITICAL_FLAG_MAP)
            if numeric_val is not None:
                if ref_low is not None and numeric_val < ref_low:
                    is_abn = True
                if ref_high is not None and numeric_val > ref_high:
                    is_abn = True

            obs = Hl7Observation(
                value_type=val_type,
                code=obs_code,
                text=obs_text or obs_code or "Observation",
                coding_system=obs_sys,
                value=raw_val,
                numeric_value=numeric_val,
                unit=unit,
                reference_range=ref_range,
                ref_low=ref_low,
                ref_high=ref_high,
                abnormal_flags=abn_flags,
                is_abnormal=is_abn,
                is_critical=is_crit,
                result_status=res_status,
            )
            msg.observations.append(obs)
            last_obs = obs

        elif seg_name == "NTE":
            comment = _safe_field(parts, 3).strip()
            if comment:
                if last_obs is not None:
                    last_obs.notes.append(comment)
                else:
                    msg.notes.append(comment)

    if not pid_seen:
        msg.validation_errors.append("Missing required PID segment.")

    if msg.message_type.startswith("ADT^"):
        if msg.message_type == "ADT^A03" and msg.visit is None and evn_ts is None:
            msg.validation_errors.append("ADT^A03 discharge requires PV1 or EVN timestamp.")
        if msg.visit is None and pv1_seen is False and msg.message_type in {"ADT^A01", "ADT^A04"}:
            msg.visit = Hl7VisitInfo(
                patient_class="INPATIENT" if msg.message_type == "ADT^A01" else "OUTPATIENT",
                admit_datetime=evn_ts or msg.message_datetime,
            )
        elif msg.visit is not None and msg.visit.admit_datetime is None:
            msg.visit.admit_datetime = evn_ts or msg.message_datetime
        if msg.message_type == "ADT^A03" and msg.visit is not None and msg.visit.discharge_datetime is None:
            msg.visit.discharge_datetime = evn_ts or msg.message_datetime

    if msg.message_type == "ORU^R01":
        if not msg.orders:
            msg.validation_errors.append("ORU^R01 requires at least one OBR segment.")
        if not msg.observations:
            msg.validation_errors.append("ORU^R01 requires at least one OBX observation segment.")

    return msg


def build_hl7_ack(
    parsed: Optional[Hl7Message] = None,
    *,
    ack_code: str = "AA",
    error_message: Optional[str] = None,
    error_code: str = "207",
    control_id_override: Optional[str] = None,
) -> str:
    """Build an HL7 v2 ER7 ACK response (`MSH|...|ACK^...`, `MSA`, optional `ERR`)."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    ctrl_id = control_id_override or (parsed.message_control_id if parsed and parsed.message_control_id else "UNKNOWN")
    send_app = parsed.sending_application if parsed else "EXTERNAL"
    send_fac = parsed.sending_facility if parsed else "EXTERNAL_FAC"
    trigger = "A01"
    if parsed and "^" in parsed.message_type:
        trigger = parsed.message_type.split("^", 1)[1]
    ver = parsed.version_id if parsed else "2.5.1"

    msh = f"MSH|^~\\&|MEDIVORA|MEDIVORA_CORE|{send_app}|{send_fac}|{ts}||ACK^{trigger}|ACK-{ctrl_id}|P|{ver}"
    msa_text = error_message or ("Message accepted and processed" if ack_code == "AA" else "HL7 processing error")
    msa = f"MSA|{ack_code}|{ctrl_id}|{msa_text}"
    segments = [msh, msa]
    if ack_code in {"AE", "AR"} and error_message:
        safe_err = error_message.replace("\r", " ").replace("\n", " ").replace("|", "/")
        segments.append(f"ERR|||{error_code}|E|||{safe_err}")
    return "\r".join(segments)
