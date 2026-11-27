export type Role = 'ADMIN' | 'DOCTOR' | 'NURSE' | 'LAB_TECH' | 'PATIENT' | 'CAREGIVER';

export type AllergyStatus = 'KNOWN_ALLERGY' | 'NO_KNOWN_ALLERGIES' | 'UNKNOWN' | 'NOT_RECORDED';

export interface User {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  full_name?: string;
  role: Role;
  specialization?: string;
  organization_id: string;
}

export interface Allergy {
  id?: string;
  allergen: string;
  allergy_type: string;
  severity: 'MILD' | 'MODERATE' | 'SEVERE' | string;
  reaction?: string;
}

export interface Patient {
  id: string;
  mrn: string;
  first_name: string;
  last_name: string;
  date_of_birth: string;
  gender: string;
  blood_group?: string;
  phone?: string;
  email?: string;
  allergy_status: AllergyStatus;
  created_at?: string;
  allergies?: Allergy[];
}

export interface VitalSign {
  id: string;
  patient_id: string;
  encounter_id?: string;
  systolic_bp?: number;
  diastolic_bp?: number;
  heart_rate?: number;
  respiratory_rate?: number;
  temperature_c?: number;
  oxygen_saturation?: number;
  blood_glucose?: number;
  bmi?: number;
  quality_flags?: string;
  recorded_at: string;
}

export interface Condition {
  id: string;
  patient_id: string;
  encounter_id?: string;
  code?: string;
  description: string;
  clinical_status: 'ACTIVE' | 'RESOLVED' | 'CHRONIC' | string;
  onset_date?: string;
  recorded_at: string;
}

export interface ClinicalNote {
  id?: string;
  encounter_id?: string;
  subjective?: string;
  objective?: string;
  assessment?: string;
  plan?: string;
  updated_at?: string;
}

export interface EncounterSummary {
  id: string;
  organization_id: string;
  patient_id: string;
  doctor_id: string;
  encounter_type: 'OUTPATIENT' | 'INPATIENT' | 'EMERGENCY' | 'TELEHEALTH';
  status: 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED';
  chief_complaint?: string;
  started_at: string;
  ended_at?: string;
}

export interface EncounterDetail extends EncounterSummary {
  notes?: ClinicalNote;
  vitals: VitalSign[];
  conditions: Condition[];
}

export interface LongitudinalPatientChart {
  patient: Patient;
  encounters: EncounterDetail[];
  vitals_history: VitalSign[];
  active_allergies: Allergy[];
  conditions: Condition[];
  total_encounters: number;
}

export interface LabCatalogItem {
  id: string;
  test_code: string;
  test_name: string;
  category: string;
  specimen: string;
  unit?: string;
  ref_low?: number;
  ref_high?: number;
  critical_low?: number;
  critical_high?: number;
  description?: string;
}

export interface LabTestItem {
  test_name: string;
  category?: string;
  unit?: string;
  ref_low?: number;
  ref_high?: number;
}

export interface LabResult {
  id?: string;
  order_id?: string;
  test_name: string;
  category?: string;
  result_value: string;
  unit?: string;
  ref_low?: number;
  ref_high?: number;
  is_abnormal?: boolean;
  is_critical?: boolean;
  verified_by?: string;
  verified_at?: string;
}

export interface LabOrder {
  id: string;
  organization_id: string;
  encounter_id: string;
  patient_id: string;
  ordered_by: string;
  status: 'PENDING' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED';
  specimen_type: string;
  priority: 'ROUTINE' | 'URGENT' | 'STAT';
  collected_at?: string;
  order_date: string;
  results: LabResult[];
  patient?: Patient;
}

export interface MetricCard {
  title: string;
  value: string;
  change: string;
  trend: 'up' | 'down' | 'neutral';
  icon: string;
}

export interface AlertItem {
  id: string;
  alert_type: string;
  severity: 'INFO' | 'WARNING' | 'CRITICAL';
  message: string;
  patient_name?: string;
  created_at: string;
}

export interface ActivityItem {
  id: number;
  user_name: string;
  action: string;
  resource: string;
  details?: string;
  timestamp: string;
}

export interface ConditionDistributionItem {
  condition_name: string;
  count: number;
  percentage: number;
}

export interface DashboardMetrics {
  total_patients: number;
  active_appointments_today: number;
  critical_alerts: number;
  completed_consultations: number;
  metrics_cards: MetricCard[];
  recent_alerts: AlertItem[];
  recent_activity: ActivityItem[];
  top_conditions: ConditionDistributionItem[];
}

export interface Appointment {
  id: string;
  patient_name: string;
  patient_id: string;
  doctor_name: string;
  scheduled_time: string;
  type: string;
  status: 'SCHEDULED' | 'CONFIRMED' | 'IN_CONSULTATION' | 'COMPLETED' | 'CANCELLED';
  reason?: string;
}

// ============================================================================
// MEDIVORA SENTINEL: HOSPITAL OPERATIONS & READINESS TYPES
// ============================================================================

export interface DepartmentSummary {
  id: string;
  department_id?: string;
  name: string;
  code: string;
  department_type: string;
  floor?: string;
  total_capacity: number;
  occupied_beds: number;
  available_beds: number;
  cleaning_beds: number;
  reserved_beds: number;
  maintenance_beds: number;
  occupancy_rate: number;
}

export interface HospitalBedSummary {
  id: string;
  department_id: string;
  department_name: string;
  department_code: string;
  bed_number: string;
  bed_type: string;
  current_status: 'AVAILABLE' | 'OCCUPIED' | 'DISCHARGED_CLEANING' | 'CLEANED_READY' | 'RESERVED' | 'MAINTENANCE';
  status?: string;
  current_patient_id?: string;
  patient_name?: string;
  current_patient_name?: string;
  patient_mrn?: string;
  last_cleaned_at?: string;
  notes?: string;
  updated_at: string;
}

export interface BottleneckNode {
  task_id: string;
  workflow_type: string;
  stage: string;
  title: string;
  task_title?: string;
  blocking_reason: string;
  assigned_department: string;
  department_name?: string;
  assigned_role: string;
  assigned_user?: string;
  overdue_minutes: number;
  impact_level: 'CRITICAL' | 'HIGH' | 'MEDIUM';
  downstream_blocked_workflows: string[];
  suggested_resolution_action: string;
}

export interface WorkflowTaskSummary {
  id: string;
  workflow_type: string;
  stage: string;
  title: string;
  status: 'PENDING' | 'IN_PROGRESS' | 'BLOCKED' | 'COMPLETED' | 'ESCALATED' | 'CANCELLED';
  blocking_reason?: string;
  root_dependency_task_id?: string;
  patient_id?: string;
  patient_name?: string;
  assigned_department_id?: string;
  assigned_department_name?: string;
  assigned_role: string;
  assigned_user_id?: string;
  assigned_user_name?: string;
  due_at?: string;
  sla_minutes: number;
  is_overdue: boolean;
  overdue_minutes: number;
  created_at: string;
  completed_at?: string;
}

export interface SafetySurveillanceAlertSummary {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_mrn: string;
  alert_category: string;
  risk_score?: number;
  severity: 'INFO' | 'WARNING' | 'CRITICAL';
  trigger_features: Record<string, any>;
  status: 'ACTIVE' | 'ACKNOWLEDGED' | 'ESCALATED' | 'RESOLVED';
  assigned_clinician_id?: string;
  assigned_clinician_name?: string;
  created_at: string;
  acknowledged_at?: string;
  action_taken?: string;
}

export interface SurgicalCaseSummary {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_mrn: string;
  procedure_name: string;
  theatre_number: string;
  scheduled_start: string;
  scheduled_end: string;
  lead_surgeon_id: string;
  lead_surgeon_name: string;
  anesthesiologist_id?: string;
  anesthesiologist_name?: string;
  status: 'SCHEDULED' | 'READY_FOR_THEATRE' | 'IN_PROGRESS' | 'PACU_RECOVERY' | 'COMPLETED' | 'DELAYED' | 'CANCELLED';
  delay_reason?: string;
  consent_verified: boolean;
  preop_labs_verified: boolean;
  anesthesia_cleared: boolean;
  equipment_sterilized: boolean;
  postop_pacu_bed_reserved: boolean;
  readiness_percentage: number;
  is_ready_for_wheel_in: boolean;
  missing_dependencies: string[];
}

export interface DischargePipelineSummary {
  patient_id: string;
  patient_name: string;
  mrn: string;
  bed_number: string;
  department_name: string;
  discharge_status: 'NOT_DISCHARGING' | 'IN_PIPELINE' | 'READY_FOR_DEPARTURE' | 'COMPLETED';
  doctor_approval_done: boolean;
  med_reconciliation_done: boolean;
  pharmacy_dispense_done: boolean;
  documentation_cleared: boolean;
  instructions_acknowledged: boolean;
  bed_cleaning_dispatched: boolean;
  blocking_stage?: string;
  pending_results_after_discharge_count: number;
  pipeline_started_at?: string;
}

export interface RevenueIntegritySummary {
  id: string;
  patient_id: string;
  patient_name: string;
  encounter_id: string;
  insurance_provider?: string;
  preauth_status: string;
  documentation_status: string;
  estimated_amount: number;
  flagged_issues: string[];
  created_at: string;
  resolved_at?: string;
}

export interface HospitalOperationsCommandSummary {
  total_beds: number;
  occupied_beds: number;
  available_beds: number;
  cleaning_beds: number;
  reserved_beds: number;
  occupancy_rate: number;
  ed_admissions_pending_bed: number;
  critical_unacknowledged_alerts: number;
  high_deterioration_patients: number;
  delayed_surgeries_count: number;
  blocked_discharges_count: number;
  revenue_documentation_gaps_count: number;
  departments: DepartmentSummary[];
  top_bottlenecks: BottleneckNode[];
  active_safety_alerts: SafetySurveillanceAlertSummary[];
}

// ============================================================================
// MEDIVORA PATIENT: JOURNEY & EXPERIENCE TYPES
// ============================================================================

export interface JourneyTimelineStep {
  step_id: string;
  stage_name: string;
  title: string;
  department: string;
  status: 'COMPLETED' | 'IN_PROGRESS' | 'AWAITING_ACTION' | 'UPCOMING' | 'CANCELLED' | 'DELAYED';
  timestamp?: string;
  display_time: string;
  details: string;
  action_required_by_patient?: string;
  next_step_preview?: string;
}

export interface PatientJourneyTimeline {
  patient_id: string;
  patient_name: string;
  mrn: string;
  current_status: string;
  current_department?: string;
  attending_doctor_name?: string;
  steps: JourneyTimelineStep[];
  what_happens_next_summary: string;
  last_updated: string;
}

export interface CompanionQueryResponse {
  query: string;
  answer: string;
  source_category: string;
  action_link?: string;
  safety_disclaimer: string;
  is_emergency_routed: boolean;
}

export interface MedicationScheduleItem {
  medication_name: string;
  dosage: string;
  timing: string;
  purpose_plain_language: string;
  duration_days: number;
  precautions?: string;
}

export interface PatientDischargeInstructionSummary {
  id: string;
  patient_id: string;
  patient_name: string;
  encounter_id: string;
  condition_summary_plain: string;
  warning_signs: string[];
  medications: MedicationScheduleItem[];
  follow_up_instructions: string;
  emergency_contact_info: string;
  patient_understood: boolean;
  patient_signature_date?: string;
  created_at: string;
}

export interface ChargeItem {
  item_name: string;
  category: string;
  amount: number;
}

export interface TreatmentCostEstimateSummary {
  id: string;
  patient_id: string;
  encounter_id?: string;
  service_category: string;
  estimated_total: number;
  insurance_covered_estimate: number;
  patient_estimated_share: number;
  actual_billed_amount?: number;
  cost_variance?: number;
  insurance_preauth_status: string;
  cost_variance_notified: boolean;
  dispute_status: 'NONE' | 'DISPUTED' | 'RESOLVED';
  dispute_reason?: string;
  itemized_charges: ChargeItem[];
  created_at: string;
}

export interface PatientServiceTicketSummary {
  id: string;
  patient_id: string;
  patient_name: string;
  category: string;
  priority: string;
  description: string;
  department_name?: string;
  assigned_staff_name?: string;
  status: 'OPEN' | 'INVESTIGATING' | 'RESOLVED' | 'CLOSED';
  sla_hours: number;
  hours_open: number;
  resolution_summary?: string;
  patient_satisfied?: boolean;
  created_at: string;
  resolved_at?: string;
}

export interface MedicalPassportSummary {
  passport_id: string;
  patient_id: string;
  patient_name: string;
  mrn: string;
  date_of_birth: string;
  blood_group?: string;
  allergies: string[];
  active_conditions: string[];
  current_prescriptions: Array<Record<string, any>>;
  recent_vitals?: Record<string, any>;
  recent_lab_results: Array<Record<string, any>>;
  active_care_commitments: string[];
  authorized_caregivers: string[];
  generated_at: string;
  digital_signature: string;
}

export interface PendingResultFollowUpSummary {
  id: string;
  lab_order_id: string;
  patient_id: string;
  patient_name: string;
  test_name: string;
  ordering_doctor_name: string;
  status: string;
  urgency: string;
  patient_notified: boolean;
  patient_contacted_at?: string;
  clinician_action_note?: string;
  physician_review_note?: string;
  created_at: string;
  ordered_at?: string;
  closed_at?: string;
  days_pending: number;
}

export interface CaregiverAuthorizationSummary {
  id: string;
  patient_id: string;
  caregiver_user_id: string;
  caregiver_name: string;
  caregiver_email: string;
  relationship_type: string;
  permissions: string;
  is_active: boolean;
  authorized_at: string;
}

export interface ConsentRecordSummary {
  id: string;
  patient_id: string;
  consent_type: string;
  granted: boolean;
  granted_at: string;
  revoked_at?: string;
  notes?: string;
}

/* =============================================================================
   CARE COMPANION GOVERNANCE TYPES (Phase 4B.1)
============================================================================= */

export interface InstructionItem {
  id?: string;
  sequence_number?: number;
  item_type: 'ACTIVITY' | 'MEDICATION' | 'WOUND_CARE' | 'DIET' | 'FOLLOW_UP' | 'WARNING_SIGN' | string;
  title: string;
  instruction_body: string;
  plain_language_text?: string;
  frequency_schedule?: string;
  priority_rank?: number;
  prescription_item_id?: string;
}

export interface PatientInstruction {
  id: string;
  organization_id: string;
  patient_id: string;
  encounter_id?: string;
  instruction_series_id: string;
  version_number: number;
  status: 'DRAFT' | 'ACTIVE' | 'SUPERSEDED';
  clinical_status?: string;
  source_content_hash?: string;
  content_hash?: string;
  content_sha256?: string;
  title: string;
  clinical_summary_plain: string;
  condition_summary_plain?: string;
  follow_up_summary?: string;
  structured_action_plan_json?: Record<string, any>;
  red_flag_warnings_json?: Record<string, any>;
  warning_signs_json?: Record<string, any>;
  emergency_instructions_plain: string;
  language_code: string;
  instruction_scope?: string;
  author_user_id?: string;
  approved_by_user_id?: string;
  approved_by_role?: string;
  approved_at?: string;
  effective_at?: string;
  revision_reason?: string;
  created_at: string;
  items?: InstructionItem[];
}

export interface InstructionCreatePayload {
  encounter_id?: string;
  instruction_series_id?: string;
  title: string;
  clinical_summary_plain: string;
  structured_action_plan_json?: Record<string, any>;
  red_flag_warnings_json?: Record<string, any>;
  emergency_instructions_plain: string;
  language_code?: string;
  items?: InstructionItem[];
}

export interface InstructionTranslation {
  id: string;
  organization_id: string;
  patient_instruction_id?: string;
  instruction_id?: string;
  target_language: string;
  translated_title: string;
  translated_summary?: string;
  condition_summary_translated?: string;
  emergency_instructions_translated?: string;
  translated_items?: Array<{ title: string; instruction_body: string }>;
  translated_content_json?: Record<string, any>;
  content_sha256?: string;
  review_status: string;
  translation_status?: string;
  authored_by_user_id?: string;
  author_user_id?: string;
  clinically_approved_by_user_id?: string;
  approved_by_user_id?: string;
  clinically_approved_at?: string;
  approved_at?: string;
  created_at: string;
  dual_meaning_review_confirmed?: boolean;
}

export interface TranslationCreatePayload {
  target_language: string;
  translated_title: string;
  translated_content_json: Record<string, any>;
  translation_engine?: string;
  qualification_credentials?: string;
  clinical_governance_policy_id?: string;
}

export interface TranslationApprovalPayload {
  clinical_governance_policy_id: string;
  qualification_credentials: string;
  review_notes?: string;
}

export interface HospitalEmergencyProfile {
  id: string;
  organization_id: string;
  department_id?: string;
  jurisdiction_code: string;
  primary_emergency_number?: string | null;
  ambulance_dispatch_number?: string | null;
  hospital_ed_hotline?: string | null;
  er_routing_path: string;
  localized_emergency_banners_json: Record<string, string>;
  emergency_trigger_keywords_json?: string[];
  is_active: boolean;
  operating_mode?: 'CONFIGURED' | 'UNCONFIGURED_FALLBACK' | 'DEGRADED_SERVICE_FALLBACK';
  updated_at?: string;
}

export interface EmergencyProfileUpdatePayload {
  jurisdiction_code?: string;
  primary_emergency_number?: string;
  ambulance_dispatch_number?: string;
  hospital_ed_hotline?: string;
  er_routing_path?: string;
  localized_emergency_banners_json?: Record<string, string>;
  emergency_trigger_keywords_json?: string[];
  is_active?: boolean;
}

export interface CareEscalation {
  id: string;
  organization_id: string;
  patient_id: string;
  patient_instruction_id?: string;
  understanding_check_id?: string;
  pending_result_followup_id?: string;
  linked_workflow_task_id?: string;
  linked_service_ticket_id?: string;
  escalation_type: string;
  severity: string;
  status: string;
  reason_summary: string;
  assigned_role?: string;
  assigned_user_id?: string;
  created_at: string;
  resolved_at?: string;
  hospital_emergency_profile_id?: string;
}

export interface PatientContactOutreachLog {
  id: string;
  organization_id: string;
  patient_id: string;
  care_escalation_id?: string;
  outbox_id?: string;
  channel: string;
  caller_user_id: string;
  caller_role: string;
  recipient_type: string;
  recipient_user_id: string;
  verification_method: string;
  spoken_language: string;
  outcome: string;
  summary_note: string;
  contacted_at: string;
  created_at: string;
  escalation_resolved?: boolean;
}

export interface PatientContactOutreachCreate {
  patient_id: string;
  care_escalation_id?: string;
  outbox_id?: string;
  channel?: string;
  recipient_type?: string;
  recipient_user_id?: string;
  verification_method: string;
  spoken_language?: string;
  outcome: string;
  summary_note: string;
  resolve_escalation?: boolean;
}

export interface NotificationOutboxRetryResponse {
  id: string;
  status: string;
  attempt_count: number;
  next_attempt_at: string;
  message: string;
}

export interface NotificationOutboxItem {
  id: string;
  organization_id: string;
  patient_id?: string;
  channel: string;
  provider_name: string;
  provider_account_id: string;
  provider_idempotency_key: string;
  message_type?: string;
  destination?: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  created_at: string;
  sent_at?: string;
}

export interface GovernanceDashboardCounts {
  draft_instructions: number;
  pending_approvals: number;
  active_instructions: number;
  superseded_instructions: number;
  rejected_instructions: number;
  pending_translations: number;
  failed_notifications: number;
  open_escalations: number;
}

export interface GovernanceDashboardData {
  counts: GovernanceDashboardCounts;
  pending_approvals: PatientInstruction[];
  pending_translations: InstructionTranslation[];
  failed_notifications: NotificationOutboxItem[];
  open_escalations: CareEscalation[];
}

export interface MedicationReminderSchedule {
  id: string;
  organization_id: string;
  patient_id: string;
  prescription_item_id: string;
  schedule_cron?: string;
  reminder_times?: string[];
  reminder_times_json?: string[];
  dose_quantity?: number;
  dose_unit?: string;
  instructions?: string;
  is_active: boolean;
  created_at: string;
}

export interface MedicationDoseLog {
  id: string;
  organization_id: string;
  patient_id: string;
  prescription_item_id: string;
  reminder_schedule_id?: string;
  schedule_id?: string;
  status?: string;
  action?: string;
  attribution_source?: string;
  scheduled_for?: string;
  scheduled_dose_time?: string;
  taken_at?: string;
  concern_note?: string;
  action_reason?: string;
  logged_at: string;
}

export interface MedicationAdherenceSummary {
  patient_id: string;
  total_doses: number;
  taken_doses: number;
  missed_doses: number;
  skipped_doses: number;
  adherence_percentage: number;
}

export interface PatientUnderstandingCheck {
  id: string;
  organization_id: string;
  patient_id: string;
  patient_instruction_id?: string;
  instruction_id?: string;
  check_type?: string;
  overall_status?: string;
  status?: string;
  comprehension_score?: number;
  clarification_needed?: boolean;
  clarification_notes?: string;
  created_at?: string;
  evaluated_at?: string;
}

export interface RecoveryAssignment {
  id: string;
  organization_id: string;
  patient_id: string;
  template_id: string;
  template_title?: string;
  questions_json?: Record<string, any>;
  status: string;
  created_at: string;
  next_due_at?: string;
  due_at?: string;
}

export interface RecoverySubmissionPayload {
  responses_json: Record<string, any>;
  symptom_severity_score: number;
  free_text_notes?: string;
}

export interface RecoverySubmissionResponse {
  id: string;
  organization_id: string;
  patient_id: string;
  assignment_id: string;
  triage_outcome?: string;
  triage_level?: string;
  emergency_triggered?: boolean;
  emergency_detected?: boolean;
  symptom_severity_score?: number;
  submitted_at: string;
}

/* =============================================================================
   CAREGIVER & FAMILY ACCESS ECOSYSTEM TYPES (Phase 4 Task 3)
============================================================================= */

export interface AssignedPatient {
  patient_id: string;
  patient_name?: string;
  first_name?: string;
  last_name?: string;
  mrn?: string;
  date_of_birth?: string;
  relationship_type: string;
  permissions: 'APPOINTMENTS_ONLY' | 'VIEW_TIMELINE' | 'FULL_CARE_DELEGATE' | string;
  is_active: boolean;
  expires_at?: string;
  created_at: string;
  legal_authority_verified?: boolean;
}

export interface CaregiverInviteCreate {
  email: string;
  full_name: string;
  relationship_type: string;
  permissions?: 'APPOINTMENTS_ONLY' | 'VIEW_TIMELINE' | 'FULL_CARE_DELEGATE';
  expires_at?: string;
  notes?: string;
}

export interface CaregiverListItem {
  id: string;
  caregiver_user_id: string;
  caregiver_name: string;
  caregiver_email: string;
  relationship_type: string;
  permissions: string;
  is_active: boolean;
  expires_at?: string;
  created_at: string;
  legal_authority_verified?: boolean;
  invitation_status?: string;
}

export interface CaregiverPatientSummary {
  patient_id: string;
  patient_name: string;
  mrn?: string;
  date_of_birth?: string;
  relationship_type?: string;
  permissions: string;
  is_active: boolean;
  expires_at?: string;
  is_expired?: boolean;
  consent_active: boolean;
  legal_authority_verified?: boolean;
  instructions: PatientInstruction[];
  reminders: MedicationReminderSchedule[];
  upcoming_appointments: Array<{
    id: string;
    scheduled_start_time: string;
    appointment_type: string;
    status: string;
    provider_name?: string;
  }>;
  emergency_guidance: HospitalEmergencyProfile | null;
}

/* =============================================================================
   PHASE 5 PREDICTIVE INTELLIGENCE, GOVERNANCE & MONITORING TYPES
============================================================================= */

export interface ShapFactor {
  feature_name: string;
  feature_value: number | null;
  imputed_value?: number | null;
  shap_contribution: number;
  direction: 'INCREASES_RISK' | 'DECREASES_RISK' | 'NEUTRAL' | string;
}

export interface PredictionReviewItem {
  id: string;
  reviewing_user_id: string;
  reviewed_at: string | null;
  disposition: string;
  override_risk: string;
  clinical_notes?: string | null;
  override_rationale?: string | null;
}

export interface GovernedPredictionLog {
  id: string;
  organization_id: string;
  patient_id: string;
  patient_name: string;
  encounter_id: string;
  model_version_id: string;
  prediction_endpoint: string;
  prediction_index_timestamp: string | null;
  feature_availability_timestamp: string | null;
  inference_timestamp: string | null;
  input_snapshot_digest: string;
  feature_snapshot_encrypted: boolean;
  feature_snapshot_key_id?: string | null;
  feature_set_version: string;
  model_artifact_sha256: string;
  raw_score: number | null;
  calibrated_probability: number | null;
  risk_tier: 'LOW' | 'MODERATE' | 'HIGH' | 'CRITICAL' | 'UNASSESSED_INSUFFICIENT_DATA' | string | null;
  feature_completeness_score: number;
  top_shap_factors: ShapFactor[];
  status: 'SUCCESS' | 'DEGRADED_FALLBACK' | 'INSUFFICIENT_DATA' | 'FAILED' | string;
  deployment_role?: 'CHAMPION' | 'SHADOW' | 'CANARY' | string;
  inference_latency_ms?: number | null;
  cache_hit?: boolean;
  shadow_parent_prediction_id?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  reviews: PredictionReviewItem[];
}

export interface GovernedModelVersion {
  id: string;
  model_id: string;
  model_name?: string | null;
  clinical_domain?: string | null;
  version: string;
  model_purpose: string;
  target_endpoint: string;
  target_definition: string;
  intended_use_specification: string;
  prohibited_use_limitations: string;
  artifact_uri: string;
  artifact_sha256: string;
  feature_set_version: string;
  status: string;
  deployment_stage?: 'NONE' | 'SHADOW' | 'CANARY' | 'CHAMPION' | string;
  traffic_split_pct?: number;
  mlflow_run_id?: string | null;
  mlflow_model_uri?: string | null;
  manifest_signature?: string | null;
  dataset_lineage?: Record<string, any>;
  fairness_summary?: Record<string, any>;
  evaluation_metrics: Record<string, any>;
  hyperparameters: Record<string, any>;
  training_dataset_summary: Record<string, any>;
  registered_at?: string | null;
  created_at?: string | null;
  approvals: Array<{
    id: string;
    event_sequence: number;
    event_type: string;
    actor_user_id: string;
    actor_role: string;
    review_decision: string;
    review_notes: string;
    ethical_bias_attestation?: string | null;
    assertion_receipt: string;
    created_at?: string | null;
  }>;
}

export interface GovernedFeatureDef {
  id: string;
  feature_name: string;
  feature_version: string;
  feature_group: string;
  data_type: string;
  unit_of_measure?: string | null;
  source_table: string;
  source_column: string;
  temporal_window_hours: number;
  lookahead_restriction_hours: number;
  imputation_strategy: string;
  clinical_rationale: string;
}

export interface CalibrationBinItem {
  bin_index?: number;
  bin_label?: string;
  bin_lower?: number;
  bin_upper?: number;
  mean_predicted?: number;
  observed_rate?: number;
  predicted_prob?: number;
  observed_freq?: number;
  count?: number;
}

export interface MLDriftMetricItem {
  id: string;
  model_version_id: string;
  drift_type: string;
  metric_definition?: string;
  psi_warning_threshold?: number;
  psi_critical_threshold?: number;
  window_start: string | null;
  window_end: string | null;
  population_stability_index: number;
  max_feature_psi: number | null;
  feature_drift_details: Record<string, number>;
  expected_calibration_error: number | null;
  brier_score: number | null;
  observed_to_expected_ratio: number | null;
  missingness_rates: Record<string, number>;
  decryption_error_count?: number;
  calibration_bins?: CalibrationBinItem[];
  subgroup_fairness_metrics?: Record<string, any>;
  missingness_drift_details?: Record<string, any>;
  alert_dispatched?: boolean;
  drift_alert_level: string;
  review_status: string;
  reviewed_by_user_id?: string | null;
  review_notes?: string | null;
  computed_at: string | null;
}

export interface ShadowComparisonItem {
  champion_prediction_id: string;
  shadow_prediction_id: string;
  patient_id: string;
  target_endpoint: string;
  champion_version: string;
  shadow_version: string;
  champion_prob: number | null;
  shadow_prob: number | null;
  champion_tier: string | null;
  shadow_tier: string | null;
  tier_disagreement: boolean;
  abs_prob_delta: number | null;
  shadow_latency_ms: number | null;
  inference_timestamp: string | null;
}

export interface InferenceTelemetryResponse {
  window_days: number;
  target_endpoint: string;
  total_predictions: number;
  champion_predictions: number;
  shadow_predictions: number;
  cache_hits: number;
  cache_hit_rate: number;
  abstention_count: number;
  abstention_rate: number;
  degraded_fallback_count: number;
  failed_count: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  latency_mean_ms: number;
  shadow_paired_count: number;
  shadow_disagreement_count: number;
  shadow_disagreement_rate: number;
  mean_abs_prob_delta: number;
  recent_shadow_comparisons: ShadowComparisonItem[];
  validation_scope: string;
}

export interface SentinelPredictiveOverview {
  total_predictions_scanned: number;
  high_risk_count: number;
  critical_risk_count: number;
  unreviewed_high_critical_count: number;
  clinician_agreed_count: number;
  clinician_dismissed_count: number;
  autonomous_actions_executed: number;
  active_safety_alerts: Array<{
    id: string;
    patient_id: string;
    alert_category: string;
    risk_score: number | null;
    severity: string;
    status: string;
    trigger_features: Record<string, any>;
    created_at: string | null;
  }>;
  recent_notifications: Array<{
    id: string;
    patient_id: string | null;
    severity: string;
    message: string;
    is_read: boolean;
    created_at: string | null;
  }>;
}

export interface EligibleEncounterItem {
  encounter_id: string;
  patient_id: string;
  patient_name: string;
  mrn: string;
  encounter_type: string;
  started_at: string | null;
  ended_at: string | null;
  chief_complaint?: string | null;
}

export interface CareGapItem {
  gap_id: string;
  patient_id: string;
  patient_name: string;
  mrn: string;
  gap_category: string;
  severity: 'CRITICAL' | 'HIGH' | 'MODERATE' | string;
  title: string;
  detail: string;
  recommended_action: string;
  source_record_id: string;
  detected_at: string;
  ml_readmission_risk: number;
  priority_score: number;
  navigator_status: string;
  workflow_task_id?: string | null;
}

export interface CareGapSummaryResponse {
  total_gaps: number;
  critical_count: number;
  high_count: number;
  moderate_count?: number;
  gaps: CareGapItem[];
}

export interface DepartmentCapacityForecastItem {
  department_id: string;
  department_name: string;
  department_code: string;
  department_type: string;
  total_capacity: number;
  occupied_beds: number;
  available_beds: number;
  cleaning_beds: number;
  current_occupancy_pct: number;
  projected_24h_pct: number;
  projected_48h_pct: number;
  projected_7d_pct: number;
  surge_risk_level: 'NORMAL' | 'WARNING_ELEVATED' | 'CRITICAL_SURGE' | string;
}

export interface LOSBottleneckItem {
  encounter_id: string;
  patient_id: string;
  patient_name: string;
  mrn: string;
  encounter_status: string;
  actual_los_hours: number;
  expected_los_hours: number;
  los_variance_hours: number;
  active_discharge_blockers: string[];
  bottleneck_flagged: boolean;
}

export interface CapacityForecastResponse {
  generated_at: string;
  facility_current_occupancy_pct: number;
  departments_at_surge_risk: number;
  flagged_discharge_bottlenecks: number;
  department_forecasts: DepartmentCapacityForecastItem[];
  los_bottlenecks: LOSBottleneckItem[];
}

export interface PatientPredictiveSummaryResponse {
  patient_id: string;
  patient_name: string;
  predictions: GovernedPredictionLog[];
  recent_encounters: Array<{
    encounter_id: string;
    encounter_type: string;
    status: string;
    started_at: string | null;
    ended_at: string | null;
  }>;
  care_gaps: CareGapSummaryResponse;
}

export interface WorkforceCapacityResponse {
  generated_at: string;
  methodology: string;
  data_preparation: {
    sources_combined: string[];
    records_profiled: number;
    anomalies_corrected: number;
    outlier_upper_fence: number;
    median_baseline: number;
    assumption_notes: string;
  };
  historical_reconciliation: Array<{
    period_label: string;
    raw_demand: number;
    reconciled_demand: number;
    outlier_flagged: boolean;
  }>;
  rolling_quarters: Array<{
    horizon: string;
    quarter_code: string;
    scenario_type: string;
    confidence_pct: number;
    projected_demand_units: number;
    projected_supply_units: number;
    best_case_demand_units: number;
    net_gap_units: number;
  }>;
  practice_roles: Array<{
    practice_area: string;
    role_name: string;
    supply_fte: number;
    demand_fte: number;
    bench_buffer_fte: number;
    net_fte_gap: number;
    utilization_pct: number;
    recommended_action: 'IN_HOUSE_HIRING' | 'CROSS_SKILL_INTERNAL' | 'BALANCED_BENCH_OK' | string;
    action_rationale: string;
  }>;
  forecast_accuracy: {
    mean_abs_pct_error_mape: number;
    mean_forecast_bias_pct: number;
    cycles: Array<{
      cycle: string;
      actual_demand: number;
      forecast_demand: number;
      abs_pct_error: number;
      bias_pct: number;
    }>;
  };
}

export interface WorkforceCapacityScenarioItem {
  id: string;
  organization_id: string;
  created_by_user_id: string;
  scenario_name: string;
  practice_area: string;
  demand_growth_pct: number;
  best_case_upside_pct: number;
  notes?: string | null;
  forecast_snapshot: {
    hiring_signals?: number;
    cross_skill_signals?: number;
    mape?: number;
    anomalies_corrected?: number;
  };
  created_at: string | null;
  updated_at: string | null;
}

// ============================================================================
// Phase 6E: FHIR R4 & Healthcare Interoperability Control Plane Types
// ============================================================================

export interface FhirCapabilityStatement {
  resourceType: 'CapabilityStatement' | string;
  status?: string;
  fhirVersion?: string;
  kind?: string;
  date?: string;
  software?: {
    name?: string;
    version?: string;
    [key: string]: any;
  };
  implementation?: {
    description?: string;
    url?: string;
    [key: string]: any;
  };
  rest?: Array<{
    mode?: string;
    resource?: Array<{
      type: string;
      interaction?: Array<{ code: string }>;
      searchParam?: Array<{ name: string; type?: string }>;
    }>;
  }>;
  [key: string]: any;
}

export interface FhirBundleEntry {
  fullUrl?: string;
  resource?: Record<string, any>;
  request?: {
    method?: string;
    url?: string;
  };
  response?: {
    status?: string;
    location?: string;
    etag?: string;
    outcome?: Record<string, any>;
  };
}

export interface FhirBundle {
  resourceType: 'Bundle' | string;
  id?: string;
  type: string;
  total?: number;
  identifier?: Record<string, any>;
  entry?: FhirBundleEntry[];
  [key: string]: any;
}

export interface FhirOperationOutcome {
  resourceType: 'OperationOutcome' | string;
  issue?: Array<{
    severity: 'fatal' | 'error' | 'warning' | 'information' | string;
    code: string;
    diagnostics?: string;
    expression?: string[];
  }>;
}

export interface InteroperabilitySummary {
  total_endpoints: number;
  healthy_endpoints: number;
  processed_events: number;
  duplicate_skipped: number;
  failed_events: number;
  dead_letter_events: number;
  replayed_events: number;
  mapped_terminology_count: number;
  unmapped_terminology_count: number;
  synthetic_boundary_notice: string;
}

export interface IntegrationEndpointItem {
  id: string;
  organization_id?: string;
  name: string;
  system_type: 'FHIR_R4' | 'HL7_V2' | 'ABDM_GATEWAY' | string;
  base_url: string;
  auth_type: string;
  smart_scopes: string[];
  is_active: boolean;
  health_status: string;
  last_heartbeat_at?: string | null;
  metadata_json?: Record<string, any>;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface IntegrationEndpointCreatePayload {
  name: string;
  system_type: 'FHIR_R4' | 'HL7_V2' | 'ABDM_GATEWAY';
  base_url: string;
  auth_type?: string;
  smart_scopes?: string[];
  is_active?: boolean;
  health_status?: string;
  metadata_json?: Record<string, any>;
}

export interface Hl7IngestResponse {
  event_id: string;
  message_type: string;
  external_message_id?: string | null;
  ack_code: 'AA' | 'AE' | 'AR' | string;
  ack_payload: string;
  status: string;
  validation_errors: Array<string | Record<string, any>>;
  mapped_resource_refs: Array<string | Record<string, any>>;
}

export interface InteroperabilityEventItem {
  id: string;
  endpoint_id?: string | null;
  protocol: string;
  message_type: string;
  external_message_id?: string | null;
  payload_sha256: string;
  raw_payload?: string;
  ack_code: string;
  ack_payload?: string | null;
  status: 'PROCESSED' | 'DUPLICATE_SKIPPED' | 'FAILED' | 'DEAD_LETTER' | 'REPLAYED' | string;
  retry_count: number;
  max_retries?: number;
  validation_errors: Array<string | Record<string, any>>;
  mapped_resource_refs: Array<string | Record<string, any>>;
  error_message?: string | null;
  replayed_from_event_id?: string | null;
  processed_at?: string | null;
  created_at?: string | null;
}

export interface TerminologyMappingItem {
  id: string;
  source_system: string;
  source_code?: string | null;
  source_display?: string | null;
  target_system: 'LOINC' | 'SNOMED_CT' | 'ICD_10' | 'ABDM_SNOMED' | string;
  target_code?: string | null;
  target_display?: string | null;
  mapping_status: 'MAPPED' | 'UNMAPPED' | 'AMBIGUOUS' | string;
  provenance_source: string;
  license_notice: string;
  confidence: number;
  created_at?: string | null;
}

export interface AbdmAssessmentResponse {
  synthetic_boundary_notice?: string;
  abdm_live_connected?: boolean;
  readiness_score_pct?: number;
  fhir_r4_compliance_pct?: number;
  consent_manager_ready?: boolean;
  sandbox_mode?: string;
  capabilities?: Array<{
    capability: string;
    status: string;
    notes?: string;
  }>;
  gaps?: Array<{
    gap_id?: string;
    area: string;
    severity?: string;
    recommendation: string;
  }>;
  [key: string]: any;
}



