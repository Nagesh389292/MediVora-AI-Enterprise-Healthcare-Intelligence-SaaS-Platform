import axios, { AxiosError } from 'axios';
import {
  User,
  Patient,
  VitalSign,
  LongitudinalPatientChart,
  LabCatalogItem,
  LabOrder,
  LabResult,
  DashboardMetrics,
  EncounterDetail,
  HospitalOperationsCommandSummary,
  DepartmentSummary,
  HospitalBedSummary,
  BottleneckNode,
  WorkflowTaskSummary,
  SafetySurveillanceAlertSummary,
  SurgicalCaseSummary,
  DischargePipelineSummary,
  RevenueIntegritySummary,
  PatientJourneyTimeline,
  CompanionQueryResponse,
  PendingResultFollowUpSummary,
  PatientDischargeInstructionSummary,
  TreatmentCostEstimateSummary,
  PatientServiceTicketSummary,
  CaregiverAuthorizationSummary,
  ConsentRecordSummary,
  MedicalPassportSummary,
  PatientInstruction,
  InstructionCreatePayload,
  InstructionTranslation,
  TranslationCreatePayload,
  TranslationApprovalPayload,
  HospitalEmergencyProfile,
  EmergencyProfileUpdatePayload,
  CareEscalation,
  NotificationOutboxItem,
  GovernanceDashboardData,
  MedicationReminderSchedule,
  MedicationDoseLog,
  MedicationAdherenceSummary,
  PatientUnderstandingCheck,
  RecoveryAssignment,
  RecoverySubmissionPayload,
  RecoverySubmissionResponse,
  AssignedPatient,
  CaregiverInviteCreate,
  CaregiverListItem,
  CaregiverPatientSummary,
  PatientContactOutreachLog,
  PatientContactOutreachCreate,
  NotificationOutboxRetryResponse,
  GovernedPredictionLog,
  GovernedModelVersion,
  GovernedFeatureDef,
  MLDriftMetricItem,
  InferenceTelemetryResponse,
  SentinelPredictiveOverview,
  EligibleEncounterItem,
  CareGapSummaryResponse,
  CapacityForecastResponse,
  PatientPredictiveSummaryResponse,
  WorkforceCapacityResponse,
  FhirCapabilityStatement,
  FhirBundle,
  InteroperabilitySummary,
  IntegrationEndpointItem,
  IntegrationEndpointCreatePayload,
  Hl7IngestResponse,
  InteroperabilityEventItem,
  TerminologyMappingItem,
  AbdmAssessmentResponse,
} from '../types';

const API_BASE_URL =
  import.meta.env.VITE_API_URL ||
  (import.meta.env.PROD ? '/api/v1' : 'http://localhost:8000/api/v1');

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Interceptor to attach JWT token
apiClient.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('medivora_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Interceptor to handle 401 unauthorized
apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      // If unauthorized and not already on login, clear and redirect
      if (!window.location.pathname.includes('/login')) {
        console.warn('Session expired or unauthorized. Clearing credentials.');
        localStorage.removeItem('medivora_token');
        localStorage.removeItem('medivora_user');
      }
    }
    return Promise.reject(error);
  }
);

/* ------------------- AUTH APIS ------------------- */
export const authApi = {
  login: async (email: string, password: string) => {
    const response = await apiClient.post('/auth/login', { email, password });
    return response.data;
  },
  getCurrentUser: async (): Promise<User> => {
    const response = await apiClient.get('/auth/me');
    const data = response.data;
    const parts = (data.full_name || '').trim().split(/\s+/).filter(Boolean);
    return {
      ...data,
      first_name: data.first_name || parts[0] || '',
      last_name: data.last_name || parts.slice(1).join(' ') || '',
    };
  },
  logout: async () => {
    try {
      await apiClient.post('/auth/logout', {});
    } catch {
      // Ignore network errors on logout
    } finally {
      localStorage.removeItem('medivora_token');
      localStorage.removeItem('medivora_user');
    }
  },
};

/* ------------------- DASHBOARD APIS ------------------- */
export const dashboardApi = {
  getMetrics: async (): Promise<DashboardMetrics> => {
    const response = await apiClient.get<DashboardMetrics>('/dashboard/metrics');
    return response.data;
  },
};

/* ------------------- PATIENT APIS ------------------- */
export const patientApi = {
  getPatients: async (params?: { page?: number; page_size?: number; search?: string; gender?: string }) => {
    const response = await apiClient.get<{ total: number; items: Patient[]; page: number; page_size: number }>('/patients', {
      params,
    });
    return response.data;
  },
  getPatient: async (patientId: string): Promise<Patient> => {
    const response = await apiClient.get<Patient>(`/patients/${patientId}`);
    return response.data;
  },
  getPatientChart: async (patientId: string): Promise<LongitudinalPatientChart> => {
    const response = await apiClient.get<LongitudinalPatientChart>(`/patients/${patientId}/chart`);
    return response.data;
  },
  createPatient: async (patientData: Partial<Patient>): Promise<Patient> => {
    const response = await apiClient.post<Patient>('/patients', patientData);
    return response.data;
  },
};

/* ------------------- ENCOUNTER & CLINICAL EHR APIS ------------------- */
export const encounterApi = {
  createEncounter: async (data: {
    patient_id: string;
    encounter_type?: string;
    chief_complaint?: string;
    initial_notes?: {
      subjective?: string;
      objective?: string;
      assessment?: string;
      plan?: string;
    };
    diagnoses?: { code?: string; description: string; clinical_status?: string }[];
  }): Promise<EncounterDetail> => {
    const response = await apiClient.post<EncounterDetail>('/encounters', data);
    return response.data;
  },
  getEncounter: async (encounterId: string): Promise<EncounterDetail> => {
    const response = await apiClient.get<EncounterDetail>(`/encounters/${encounterId}`);
    return response.data;
  },
  getPatientEncounters: async (patientId: string): Promise<EncounterDetail[]> => {
    const response = await apiClient.get<EncounterDetail[]>(`/encounters/patient/${patientId}`);
    return response.data;
  },
  updateNotes: async (encounterId: string, notes: { subjective?: string; objective?: string; assessment?: string; plan?: string }) => {
    const response = await apiClient.put(`/encounters/${encounterId}/notes`, notes);
    return response.data;
  },
  addDiagnosis: async (encounterId: string, diagnosis: { code?: string; description: string; clinical_status?: string }) => {
    const response = await apiClient.post(`/encounters/${encounterId}/diagnoses`, diagnosis);
    return response.data;
  },
  completeEncounter: async (encounterId: string) => {
    const response = await apiClient.put(`/encounters/${encounterId}/complete`);
    return response.data;
  },
};

/* ------------------- VITALS APIS ------------------- */
export const vitalsApi = {
  getPatientVitals: async (patientId: string, limit = 50) => {
    const response = await apiClient.get<{ total: number; items: VitalSign[] }>(`/vitals/patient/${patientId}`, {
      params: { page_size: limit },
    });
    return response.data;
  },
  recordVitals: async (data: Partial<VitalSign> & { patient_id: string }): Promise<VitalSign> => {
    const response = await apiClient.post<VitalSign>('/vitals', data);
    return response.data;
  },
};

/* ------------------- DIAGNOSTICS & LABS APIS ------------------- */
export const labApi = {
  getCatalog: async (): Promise<LabCatalogItem[]> => {
    const response = await apiClient.get<LabCatalogItem[]>('/labs/catalog');
    return response.data;
  },
  getOrders: async (params?: { patient_id?: string; status?: string }): Promise<LabOrder[]> => {
    const response = await apiClient.get<LabOrder[]>('/labs/orders', { params });
    return response.data;
  },
  getOrder: async (orderId: string): Promise<LabOrder> => {
    const response = await apiClient.get<LabOrder>(`/labs/orders/${orderId}`);
    return response.data;
  },
  createOrder: async (data: {
    patient_id: string;
    encounter_id: string;
    specimen_type?: string;
    priority?: string;
    tests: { test_name: string; category?: string; unit?: string; ref_low?: number; ref_high?: number }[];
  }): Promise<LabOrder> => {
    const response = await apiClient.post<LabOrder>('/labs/orders', data);
    return response.data;
  },
  submitResults: async (orderId: string, results: LabResult[], order_status = 'COMPLETED'): Promise<LabOrder> => {
    const response = await apiClient.put<LabOrder>(`/labs/orders/${orderId}/results`, {
      results,
      order_status,
    });
    return response.data;
  },
};

/* ------------------- APPOINTMENT APIS ------------------- */
export const appointmentApi = {
  getAppointments: async (status?: string): Promise<any[]> => {
    const response = await apiClient.get<any[]>('/appointments', { params: { status } });
    return response.data;
  },
  createAppointment: async (data: {
    patient_id: string;
    doctor_id: string;
    scheduled_start: string;
    scheduled_end: string;
    status?: string;
    reason_for_visit?: string;
  }) => {
    const response = await apiClient.post('/appointments', data);
    return response.data;
  },
  updateStatus: async (appointmentId: string, new_status: string) => {
    const response = await apiClient.put(`/appointments/${appointmentId}/status`, null, {
      params: { new_status },
    });
    return response.data;
  },
};

/* ------------------- SENTINEL: HOSPITAL OPERATIONS APIS ------------------- */
export const sentinelApi = {
  seedDemoHospital: async (): Promise<{ status: string; total_capacity: number; beds_added: number }> => {
    const response = await apiClient.post('/sentinel/demo-seed');
    return response.data;
  },
  getOperationsSummary: async (): Promise<HospitalOperationsCommandSummary> => {
    const response = await apiClient.get<HospitalOperationsCommandSummary>('/sentinel/operations/summary');
    return response.data;
  },
  getCensus: async (): Promise<DepartmentSummary[]> => {
    const response = await apiClient.get<DepartmentSummary[]>('/sentinel/census');
    return response.data;
  },
  getBeds: async (params?: { department_id?: string; status?: string }): Promise<HospitalBedSummary[]> => {
    const response = await apiClient.get<HospitalBedSummary[]>('/sentinel/beds', { params });
    return response.data;
  },
  updateBedStatus: async (
    bedId: string,
    data: { new_status: string; patient_id?: string; notes?: string }
  ): Promise<HospitalBedSummary> => {
    const response = await apiClient.put<HospitalBedSummary>(`/sentinel/beds/${bedId}/status`, data);
    return response.data;
  },
  getTasks: async (params?: {
    status?: string;
    workflow_type?: string;
    assigned_role?: string;
    patient_id?: string;
  }): Promise<WorkflowTaskSummary[]> => {
    const response = await apiClient.get<WorkflowTaskSummary[]>('/sentinel/tasks', { params });
    return response.data;
  },
  createTask: async (data: {
    workflow_type: string;
    stage: string;
    title: string;
    assigned_role: string;
    patient_id?: string;
    assigned_department_id?: string;
    assigned_user_id?: string;
    sla_minutes?: number;
  }): Promise<WorkflowTaskSummary> => {
    const response = await apiClient.post<WorkflowTaskSummary>('/sentinel/tasks', data);
    return response.data;
  },
  assignTask: async (
    taskId: string,
    data: { assigned_user_id?: string; assigned_role?: string }
  ): Promise<WorkflowTaskSummary> => {
    const response = await apiClient.put<WorkflowTaskSummary>(`/sentinel/tasks/${taskId}/assign`, data);
    return response.data;
  },
  escalateTask: async (taskId: string, reason?: string): Promise<WorkflowTaskSummary> => {
    const response = await apiClient.post<WorkflowTaskSummary>(`/sentinel/tasks/${taskId}/escalate`, { reason });
    return response.data;
  },
  escalateOverdueTasks: async (): Promise<WorkflowTaskSummary[]> => {
    const response = await apiClient.post<WorkflowTaskSummary[]>('/sentinel/tasks/escalate-overdue');
    return response.data;
  },
  resolveTask: async (
    taskId: string,
    data: { action_note: string; proof_reference_id?: string }
  ): Promise<WorkflowTaskSummary> => {
    const response = await apiClient.post<WorkflowTaskSummary>(`/sentinel/tasks/${taskId}/resolve`, data);
    return response.data;
  },
  getBottlenecks: async (): Promise<BottleneckNode[]> => {
    const response = await apiClient.get<BottleneckNode[]>('/sentinel/bottlenecks');
    return response.data;
  },
  getSafetyAlerts: async (params?: { patient_id?: string; status?: string }): Promise<SafetySurveillanceAlertSummary[]> => {
    const response = await apiClient.get<SafetySurveillanceAlertSummary[]>('/sentinel/safety-alerts', { params });
    return response.data;
  },
  acknowledgeSafetyAlert: async (alertId: string, data: { action_taken: string }): Promise<{ status: string; alert_id: string }> => {
    const response = await apiClient.post(`/sentinel/safety-alerts/${alertId}/acknowledge`, {
      action_taken: data.action_taken,
    });
    return response.data;
  },
  getSurgeries: async (): Promise<SurgicalCaseSummary[]> => {
    const response = await apiClient.get<SurgicalCaseSummary[]>('/sentinel/surgeries');
    return response.data;
  },
  updateSurgicalChecklist: async (caseId: string, data: Partial<{
    consent_verified: boolean;
    preop_labs_verified: boolean;
    anesthesia_cleared: boolean;
    equipment_sterilized: boolean;
    postop_pacu_bed_reserved: boolean;
    delay_reason?: string;
  }>): Promise<SurgicalCaseSummary> => {
    const response = await apiClient.put<SurgicalCaseSummary>(`/sentinel/surgeries/${caseId}/checklist`, data);
    return response.data;
  },
  getDischargePipeline: async (): Promise<DischargePipelineSummary[]> => {
    const response = await apiClient.get<DischargePipelineSummary[]>('/sentinel/discharge/pipeline');
    return response.data;
  },
  getRevenueCases: async (): Promise<RevenueIntegritySummary[]> => {
    const response = await apiClient.get<RevenueIntegritySummary[]>('/sentinel/revenue/cases');
    return response.data;
  },
};

/* ------------------- PATIENT JOURNEY & EXPERIENCE APIS ------------------- */
export const patientJourneyApi = {
  getTimeline: async (patientId: string): Promise<PatientJourneyTimeline> => {
    const response = await apiClient.get<PatientJourneyTimeline>(`/patient-journey/timeline/${patientId}`);
    return response.data;
  },
  queryCompanion: async (patientId: string, query: string, language = 'en'): Promise<CompanionQueryResponse> => {
    const response = await apiClient.post<CompanionQueryResponse>(`/patient-journey/companion/${patientId}/query`, {
      query,
      language
    });
    return response.data;
  },
  getGuardianAll: async (): Promise<PendingResultFollowUpSummary[]> => {
    const response = await apiClient.get<PendingResultFollowUpSummary[]>('/patient-journey/guardian');
    return response.data;
  },
  getGuardianPatient: async (patientId: string): Promise<PendingResultFollowUpSummary[]> => {
    const response = await apiClient.get<PendingResultFollowUpSummary[]>(`/patient-journey/guardian/${patientId}`);
    return response.data;
  },
  actionGuardian: async (resultId: string, actionNote: string, notifyPatient = true): Promise<any> => {
    const response = await apiClient.post(`/patient-journey/guardian/${resultId}/action`, {
      action_note: actionNote,
      notify_patient: notifyPatient
    });
    return response.data;
  },
  getDischargePlan: async (patientId: string): Promise<PatientDischargeInstructionSummary | null> => {
    const response = await apiClient.get<PatientDischargeInstructionSummary | null>(`/patient-journey/discharge-plan/${patientId}`);
    return response.data;
  },
  acknowledgeDischargePlan: async (instructionId: string, confirmText?: string): Promise<any> => {
    const response = await apiClient.post(`/patient-journey/discharge-plan/${instructionId}/acknowledge`, {
      patient_understood: true,
      confirm_text: confirmText || 'I understand my care instructions and warning signs'
    });
    return response.data;
  },
  getFinancials: async (patientId: string): Promise<TreatmentCostEstimateSummary[]> => {
    const response = await apiClient.get<TreatmentCostEstimateSummary[]>(`/patient-journey/financials/${patientId}`);
    return response.data;
  },
  submitDispute: async (estimateId: string, disputeReason: string): Promise<any> => {
    const response = await apiClient.post(`/patient-journey/financials/${estimateId}/dispute`, {
      dispute_reason: disputeReason
    });
    return response.data;
  },
  getTickets: async (): Promise<PatientServiceTicketSummary[]> => {
    const response = await apiClient.get<PatientServiceTicketSummary[]>('/patient-journey/tickets');
    return response.data;
  },
  getPatientTickets: async (patientId: string): Promise<PatientServiceTicketSummary[]> => {
    const response = await apiClient.get<PatientServiceTicketSummary[]>(`/patient-journey/tickets/patient/${patientId}`);
    return response.data;
  },
  createTicket: async (patientId: string, data: { category: string; description: string; department_code?: string }): Promise<any> => {
    const response = await apiClient.post(`/patient-journey/tickets/${patientId}`, data);
    return response.data;
  },
  resolveTicket: async (ticketId: string, data: { resolution_summary: string; patient_satisfied?: boolean }): Promise<any> => {
    const response = await apiClient.post(`/patient-journey/tickets/${ticketId}/resolve`, data);
    return response.data;
  },
  getCaregivers: async (patientId: string): Promise<CaregiverAuthorizationSummary[]> => {
    const response = await apiClient.get<CaregiverAuthorizationSummary[]>(`/patient-journey/caregivers/${patientId}`);
    return response.data;
  },
  grantCaregiver: async (
    patientId: string,
    data: { caregiver_email: string; relationship_type: string; permissions: string }
  ): Promise<CaregiverAuthorizationSummary> => {
    const response = await apiClient.post<CaregiverAuthorizationSummary>(`/patient-journey/caregivers/${patientId}`, data);
    return response.data;
  },
  revokeCaregiver: async (patientId: string, authId: string): Promise<CaregiverAuthorizationSummary> => {
    const response = await apiClient.delete<CaregiverAuthorizationSummary>(`/patient-journey/caregivers/${patientId}/${authId}`);
    return response.data;
  },
  getConsents: async (patientId: string): Promise<ConsentRecordSummary[]> => {
    const response = await apiClient.get<ConsentRecordSummary[]>(`/patient-journey/consent/${patientId}`);
    return response.data;
  },
  recordConsent: async (
    patientId: string,
    data: { consent_type: string; granted: boolean; notes?: string }
  ): Promise<ConsentRecordSummary> => {
    const response = await apiClient.post<ConsentRecordSummary>(`/patient-journey/consent/${patientId}`, data);
    return response.data;
  },
  getPassport: async (patientId: string): Promise<MedicalPassportSummary> => {
    const response = await apiClient.get<MedicalPassportSummary>(`/patient-journey/passport/${patientId}`);
    return response.data;
  },
};

/* ------------------- CARE COMPANION GOVERNANCE APIS (Phase 4B.1) ------------------- */
export const careCompanionApi = {
  getGovernanceDashboard: async (): Promise<GovernanceDashboardData> => {
    const response = await apiClient.get<GovernanceDashboardData>('/care-companion/governance/dashboard');
    return response.data;
  },
  getInstructions: async (params?: {
    patient_id?: string;
    status?: string;
    series_id?: string;
  }): Promise<PatientInstruction[]> => {
    const response = await apiClient.get<PatientInstruction[]>('/care-companion/instructions', { params });
    return response.data;
  },
  getInstructionById: async (instructionId: string): Promise<PatientInstruction> => {
    const response = await apiClient.get<PatientInstruction>(`/care-companion/instructions/${instructionId}`);
    return response.data;
  },
  createInstruction: async (
    patientId: string,
    payload: InstructionCreatePayload
  ): Promise<PatientInstruction> => {
    const response = await apiClient.post<PatientInstruction>(`/care-companion/instructions/${patientId}`, payload);
    return response.data;
  },
  approveInstruction: async (instructionId: string): Promise<PatientInstruction> => {
    const response = await apiClient.post<PatientInstruction>(`/care-companion/instructions/${instructionId}/approve`);
    return response.data;
  },
  rejectInstruction: async (
    instructionId: string,
    rejectionReason: string
  ): Promise<PatientInstruction> => {
    const response = await apiClient.post<PatientInstruction>(`/care-companion/instructions/${instructionId}/reject`, {
      rejection_reason: rejectionReason,
    });
    return response.data;
  },
  getTranslations: async (params?: {
    instruction_id?: string;
    target_language?: string;
    review_status?: string;
  }): Promise<InstructionTranslation[]> => {
    const response = await apiClient.get<InstructionTranslation[]>('/care-companion/translations', { params });
    return response.data;
  },
  requestTranslation: async (
    instructionId: string,
    payload: TranslationCreatePayload
  ): Promise<InstructionTranslation> => {
    const response = await apiClient.post<InstructionTranslation>(
      `/care-companion/instructions/${instructionId}/translations`,
      payload
    );
    return response.data;
  },
  approveTranslation: async (
    translationId: string,
    payload: TranslationApprovalPayload
  ): Promise<InstructionTranslation> => {
    const response = await apiClient.post<InstructionTranslation>(
      `/care-companion/translations/${translationId}/approve`,
      payload
    );
    return response.data;
  },
  rejectTranslation: async (
    translationId: string,
    rejectionReason: string
  ): Promise<InstructionTranslation> => {
    const response = await apiClient.post<InstructionTranslation>(
      `/care-companion/translations/${translationId}/reject`,
      { rejection_reason: rejectionReason }
    );
    return response.data;
  },
  getEmergencyProfile: async (): Promise<HospitalEmergencyProfile> => {
    const response = await apiClient.get<HospitalEmergencyProfile>('/care-companion/emergency-profile');
    return response.data;
  },
  updateEmergencyProfile: async (
    payload: EmergencyProfileUpdatePayload
  ): Promise<HospitalEmergencyProfile> => {
    const response = await apiClient.put<HospitalEmergencyProfile>('/care-companion/emergency-profile', payload);
    return response.data;
  },
  getFailedNotifications: async (): Promise<NotificationOutboxItem[]> => {
    const response = await apiClient.get<NotificationOutboxItem[]>('/care-companion/notifications/failed');
    return response.data;
  },
  getCareEscalations: async (status?: string): Promise<CareEscalation[]> => {
    const response = await apiClient.get<CareEscalation[]>('/care-companion/escalations', {
      params: status ? { status } : undefined,
    });
    return response.data;
  },
  acknowledgeCareEscalation: async (escalationId: string, payload?: { note?: string }): Promise<CareEscalation> => {
    const response = await apiClient.post<CareEscalation>(`/care-companion/escalations/${escalationId}/acknowledge`, payload);
    return response.data;
  },
  resolveCareEscalation: async (escalationId: string, payload: { resolution_note: string; outreach_log_id?: string }): Promise<CareEscalation> => {
    const response = await apiClient.post<CareEscalation>(`/care-companion/escalations/${escalationId}/resolve`, payload);
    return response.data;
  },
  recordPatientOutreach: async (payload: PatientContactOutreachCreate): Promise<PatientContactOutreachLog> => {
    const response = await apiClient.post<PatientContactOutreachLog>('/care-companion/outreach', payload);
    return response.data;
  },
  getPatientOutreachLogs: async (params?: { patient_id?: string; care_escalation_id?: string; outbox_id?: string }): Promise<PatientContactOutreachLog[]> => {
    const response = await apiClient.get<PatientContactOutreachLog[]>('/care-companion/outreach', { params });
    return response.data;
  },
  retryFailedNotification: async (outboxId: string, payload?: { reason?: string }): Promise<NotificationOutboxRetryResponse> => {
    const response = await apiClient.post<NotificationOutboxRetryResponse>(`/care-companion/notifications/outbox/${outboxId}/retry`, payload);
    return response.data;
  },
  getNotificationDLQ: async (): Promise<NotificationOutboxItem[]> => {
    const response = await apiClient.get<NotificationOutboxItem[]>('/care-companion/notifications/dlq');
    return response.data;
  },
  getPatientInstructions: async (patientId: string, status?: string): Promise<PatientInstruction[]> => {
    const response = await apiClient.get<PatientInstruction[]>(`/care-companion/instructions/patient/${patientId}`, {
      params: status ? { status } : undefined,
    });
    return response.data;
  },
  getPatientReminders: async (patientId: string): Promise<MedicationReminderSchedule[]> => {
    const response = await apiClient.get<MedicationReminderSchedule[]>(`/care-companion/reminders/${patientId}`);
    return response.data;
  },
  createMedicationReminder: async (
    patientId: string,
    payload: {
      prescription_item_id: string;
      schedule_cron?: string;
      reminder_times?: string[];
      dose_quantity?: number;
      dose_unit?: string;
      instructions?: string;
    }
  ): Promise<MedicationReminderSchedule> => {
    const response = await apiClient.post<MedicationReminderSchedule>(`/care-companion/reminders/${patientId}`, payload);
    return response.data;
  },
  getPatientDoses: async (patientId: string): Promise<MedicationDoseLog[]> => {
    const response = await apiClient.get<MedicationDoseLog[]>(`/care-companion/medication-doses/${patientId}`);
    return response.data;
  },
  recordMedicationDose: async (
    patientId: string,
    payload: {
      prescription_item_id: string;
      schedule_id?: string;
      action: 'TAKEN' | 'MISSED' | 'SKIPPED' | 'DELAYED';
      action_reason?: string;
      scheduled_dose_time?: string;
    }
  ): Promise<MedicationDoseLog> => {
    const response = await apiClient.post<MedicationDoseLog>(`/care-companion/medication-doses/${patientId}`, payload);
    return response.data;
  },
  getMedicationAdherence: async (patientId: string): Promise<MedicationAdherenceSummary> => {
    const response = await apiClient.get<MedicationAdherenceSummary>(
      `/care-companion/medication-doses/${patientId}/adherence`
    );
    return response.data;
  },
  getInstructionUnderstandingChecks: async (instructionId: string): Promise<PatientUnderstandingCheck[]> => {
    const response = await apiClient.get<PatientUnderstandingCheck[]>(
      `/care-companion/instructions/${instructionId}/understanding-checks`
    );
    return response.data;
  },
  recordUnderstandingCheck: async (
    instructionId: string,
    payload: {
      check_type?: string;
      questions_json: Record<string, any>;
      responses_json: Record<string, any>;
      comprehension_score: number;
      clarification_needed?: boolean;
      clarification_notes?: string;
    }
  ): Promise<PatientUnderstandingCheck> => {
    const response = await apiClient.post<PatientUnderstandingCheck>(
      `/care-companion/instructions/${instructionId}/understanding-check`,
      payload
    );
    return response.data;
  },
  getRecoveryAssignments: async (patientId: string): Promise<RecoveryAssignment[]> => {
    const response = await apiClient.get<RecoveryAssignment[]>(`/care-companion/recovery/${patientId}/assignments`);
    return response.data;
  },
  submitRecoveryCheckin: async (
    patientId: string,
    assignmentId: string,
    payload: RecoverySubmissionPayload
  ): Promise<RecoverySubmissionResponse> => {
    const response = await apiClient.post<RecoverySubmissionResponse>(
      `/care-companion/recovery/${patientId}/submit`,
      payload,
      { params: { assignment_id: assignmentId } }
    );
    return response.data;
  },
  getCaregiverPatients: async (includeInactive: boolean = true): Promise<AssignedPatient[]> => {
    const response = await apiClient.get<AssignedPatient[]>('/care-companion/caregiver/patients', {
      params: { include_inactive: includeInactive },
    });
    return response.data;
  },
  getCaregiverPatientSummary: async (patientId: string): Promise<CaregiverPatientSummary> => {
    const response = await apiClient.get<CaregiverPatientSummary>(
      `/care-companion/caregiver/patient/${patientId}/summary`
    );
    return response.data;
  },
  getPatientCaregivers: async (patientId: string): Promise<CaregiverListItem[]> => {
    const response = await apiClient.get<CaregiverListItem[]>(`/care-companion/caregivers/${patientId}`);
    return response.data;
  },
  inviteCaregiver: async (
    patientId: string,
    payload: CaregiverInviteCreate
  ): Promise<{ status: string; caregiver_user_id: string; message: string }> => {
    const response = await apiClient.post<{ status: string; caregiver_user_id: string; message: string }>(
      `/care-companion/caregivers/${patientId}/invite`,
      payload
    );
    return response.data;
  },
  revokeCaregiver: async (
    patientId: string,
    caregiverUserId: string
  ): Promise<{ status: string; message: string }> => {
    const response = await apiClient.post<{ status: string; message: string }>(
      `/care-companion/caregivers/${patientId}/${caregiverUserId}/revoke`
    );
    return response.data;
  },
};

export const predictiveIntelligenceApi = {
  getEvaluationSummary: async (): Promise<Record<string, any>> => {
    const response = await apiClient.get<Record<string, any>>('/predictive-intelligence/evaluation-summary');
    return response.data;
  },
  getModels: async (): Promise<{
    models: Array<Record<string, any>>;
    versions: GovernedModelVersion[];
    feature_definitions: GovernedFeatureDef[];
  }> => {
    const response = await apiClient.get('/predictive-intelligence/models');
    return response.data;
  },
  getEligibleEncounters: async (limit: number = 40): Promise<EligibleEncounterItem[]> => {
    const response = await apiClient.get<EligibleEncounterItem[]>('/predictive-intelligence/eligible-encounters', {
      params: { limit },
    });
    return response.data;
  },
  runPrediction: async (
    payload: {
      patient_id: string;
      encounter_id: string;
      target_endpoint: string;
      simulate_insufficient_data?: boolean;
      trigger_sentinel_alert?: boolean;
      model_version_id?: string;
    },
    signal?: AbortSignal
  ): Promise<{
    prediction: GovernedPredictionLog;
    sentinel_alert: Record<string, any> | null;
    model_version: string;
    model_base_algorithm: string;
    inference_latency_ms?: number | null;
    cache_hit?: boolean;
    deployment_role?: string;
    shadow_count?: number;
    clinical_advisory_notice: string;
  }> => {
    const response = await apiClient.post('/predictive-intelligence/predictions/run', payload, {
      signal,
      timeout: 15000,
    });
    return response.data;
  },
  getPredictions: async (params?: {
    risk_tier?: string;
    target_endpoint?: string;
    deployment_role?: string;
    limit?: number;
  }): Promise<GovernedPredictionLog[]> => {
    const response = await apiClient.get<GovernedPredictionLog[]>('/predictive-intelligence/predictions', { params });
    return response.data;
  },
  submitReview: async (
    predictionId: string,
    payload: {
      disposition: string;
      override_risk: string;
      clinical_notes?: string;
      override_rationale?: string;
    }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/predictive-intelligence/predictions/${predictionId}/reviews`, payload);
    return response.data;
  },
  getSentinelOverview: async (): Promise<SentinelPredictiveOverview> => {
    const response = await apiClient.get<SentinelPredictiveOverview>('/predictive-intelligence/sentinel-overview');
    return response.data;
  },
  getEvidence: async (limit: number = 50): Promise<Array<Record<string, any>>> => {
    const response = await apiClient.get('/predictive-intelligence/evidence', { params: { limit } });
    return response.data;
  },
  getOutcomes: async (limit: number = 50): Promise<Array<Record<string, any>>> => {
    const response = await apiClient.get('/predictive-intelligence/outcomes', { params: { limit } });
    return response.data;
  },
  getDriftMetrics: async (modelVersionId?: string): Promise<MLDriftMetricItem[]> => {
    const response = await apiClient.get<MLDriftMetricItem[]>('/predictive-intelligence/drift', {
      params: modelVersionId ? { model_version_id: modelVersionId } : undefined,
    });
    return response.data;
  },
  computeDrift: async (modelVersionId: string, windowDays: number = 30): Promise<Record<string, any>> => {
    const response = await apiClient.post('/predictive-intelligence/drift/compute', {
      model_version_id: modelVersionId,
      window_days: windowDays,
    });
    return response.data;
  },
  reviewDrift: async (
    driftId: string,
    payload: { review_status: string; review_notes: string }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/predictive-intelligence/drift/${driftId}/review`, payload);
    return response.data;
  },
  approveModelVersion: async (
    modelVersionId: string,
    payload: { event_type: string; review_decision: string; review_notes: string; ethical_bias_attestation?: string }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/predictive-intelligence/models/versions/${modelVersionId}/approvals`, payload);
    return response.data;
  },
  registerModelVersion: async (payload: Record<string, any>): Promise<GovernedModelVersion> => {
    const response = await apiClient.post<GovernedModelVersion>('/predictive-intelligence/models/versions', payload);
    return response.data;
  },
  transitionModelVersion: async (
    modelVersionId: string,
    payload: { target_status: 'EVALUATED' | 'CANDIDATE' }
  ): Promise<GovernedModelVersion> => {
    const response = await apiClient.post<GovernedModelVersion>(
      `/predictive-intelligence/models/versions/${modelVersionId}/transition`,
      payload
    );
    return response.data;
  },
  stageShadowVersion: async (
    modelVersionId: string,
    payload: { traffic_split_pct: number }
  ): Promise<GovernedModelVersion> => {
    const response = await apiClient.post<GovernedModelVersion>(
      `/predictive-intelligence/models/versions/${modelVersionId}/stage-shadow`,
      payload
    );
    return response.data;
  },
  promoteChampionVersion: async (
    modelVersionId: string,
    payload: { reason: string }
  ): Promise<GovernedModelVersion> => {
    const response = await apiClient.post<GovernedModelVersion>(
      `/predictive-intelligence/models/versions/${modelVersionId}/promote-champion`,
      payload
    );
    return response.data;
  },
  getInferenceTelemetry: async (params?: {
    target_endpoint?: string;
    window_days?: number;
  }): Promise<InferenceTelemetryResponse> => {
    const response = await apiClient.get<InferenceTelemetryResponse>(
      '/predictive-intelligence/telemetry/inference',
      { params }
    );
    return response.data;
  },
  rollbackModelVersion: async (
    modelVersionId: string,
    payload: { reason: string }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/predictive-intelligence/models/versions/${modelVersionId}/rollback`, payload);
    return response.data;
  },
  verifyEvidence: async (
    evidenceId: string,
    payload: { external_receipt_id: string }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/predictive-intelligence/evidence/${evidenceId}/verify`, payload);
    return response.data;
  },
  supersedeEvidence: async (
    evidenceId: string,
    payload: { replacement_evidence_id: string; reason: string }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/predictive-intelligence/evidence/${evidenceId}/supersede`, payload);
    return response.data;
  },
  getCareGaps: async (params?: { patient_id?: string; limit?: number }): Promise<CareGapSummaryResponse> => {
    const response = await apiClient.get<CareGapSummaryResponse>('/predictive-intelligence/care-gaps', { params });
    return response.data;
  },
  actOnCareGap: async (
    gapId: string,
    payload: { patient_id: string; gap_category: string; action: 'ACKNOWLEDGE' | 'RESOLVE' | 'ESCALATE'; resolution_notes: string }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/predictive-intelligence/care-gaps/${gapId}/action`, payload);
    return response.data;
  },
  getCapacityForecast: async (): Promise<CapacityForecastResponse> => {
    const response = await apiClient.get<CapacityForecastResponse>('/predictive-intelligence/capacity-forecast');
    return response.data;
  },
  getPatientSummary: async (patientId: string): Promise<PatientPredictiveSummaryResponse> => {
    const response = await apiClient.get<PatientPredictiveSummaryResponse>(
      `/predictive-intelligence/patient/${patientId}/summary`
    );
    return response.data;
  },
  getWorkforceCapacity: async (params?: {
    demand_growth_pct?: number;
    best_case_upside_pct?: number;
    practice?: string;
  }): Promise<WorkforceCapacityResponse> => {
    const response = await apiClient.get<WorkforceCapacityResponse>('/predictive-intelligence/workforce-capacity', {
      params,
    });
    return response.data;
  },
  listWorkforceScenarios: async (): Promise<import('../types').WorkforceCapacityScenarioItem[]> => {
    const response = await apiClient.get<import('../types').WorkforceCapacityScenarioItem[]>(
      '/predictive-intelligence/workforce-capacity/scenarios'
    );
    return response.data;
  },
  saveWorkforceScenario: async (payload: {
    scenario_name: string;
    practice_area: string;
    demand_growth_pct: number;
    best_case_upside_pct: number;
    notes?: string;
  }): Promise<import('../types').WorkforceCapacityScenarioItem> => {
    const response = await apiClient.post<import('../types').WorkforceCapacityScenarioItem>(
      '/predictive-intelligence/workforce-capacity/scenarios',
      payload
    );
    return response.data;
  },
  archiveWorkforceScenario: async (scenarioId: string): Promise<{ status: string; id: string }> => {
    const response = await apiClient.delete(`/predictive-intelligence/workforce-capacity/scenarios/${scenarioId}`);
    return response.data;
  },
};

export const fhirApi = {
  getMetadata: async (): Promise<FhirCapabilityStatement> => {
    const response = await apiClient.get<FhirCapabilityStatement>('/fhir/metadata');
    return response.data;
  },
  searchResource: async (
    resourceType: string,
    params?: { _count?: number; _offset?: number; patient?: string }
  ): Promise<FhirBundle> => {
    const response = await apiClient.get<FhirBundle>(`/fhir/${resourceType}`, { params });
    return response.data;
  },
  readResource: async (resourceType: string, id: string): Promise<Record<string, any>> => {
    const response = await apiClient.get<Record<string, any>>(`/fhir/${resourceType}/${id}`);
    return response.data;
  },
  getPatientEverything: async (patientId: string): Promise<FhirBundle> => {
    const response = await apiClient.get<FhirBundle>(`/fhir/Patient/${patientId}/$everything`);
    return response.data;
  },
  submitBundle: async (bundle: Record<string, any>): Promise<FhirBundle | Record<string, any>> => {
    const response = await apiClient.post('/fhir/Bundle', bundle);
    return response.data;
  },
};

export const interoperabilityApi = {
  getSummary: async (): Promise<InteroperabilitySummary> => {
    const response = await apiClient.get<InteroperabilitySummary>('/interoperability/summary');
    return response.data;
  },
  getEndpoints: async (): Promise<IntegrationEndpointItem[]> => {
    const response = await apiClient.get<IntegrationEndpointItem[]>('/interoperability/endpoints');
    return response.data;
  },
  createEndpoint: async (payload: IntegrationEndpointCreatePayload): Promise<IntegrationEndpointItem> => {
    const response = await apiClient.post<IntegrationEndpointItem>('/interoperability/endpoints', payload);
    return response.data;
  },
  updateEndpoint: async (
    endpointId: string,
    payload: Partial<IntegrationEndpointCreatePayload>
  ): Promise<IntegrationEndpointItem> => {
    const response = await apiClient.patch<IntegrationEndpointItem>(
      `/interoperability/endpoints/${endpointId}`,
      payload
    );
    return response.data;
  },
  ingestHl7: async (payload: { raw_message: string; endpoint_id?: string }): Promise<Hl7IngestResponse> => {
    const response = await apiClient.post<Hl7IngestResponse>('/interoperability/hl7/ingest', payload);
    return response.data;
  },
  getEvents: async (params?: {
    status?: string;
    protocol?: string;
    limit?: number;
  }): Promise<InteroperabilityEventItem[]> => {
    const response = await apiClient.get<InteroperabilityEventItem[]>('/interoperability/events', { params });
    return response.data;
  },
  replayEvent: async (
    eventId: string,
    payload?: { raw_payload_override?: string; reason?: string }
  ): Promise<Record<string, any>> => {
    const response = await apiClient.post(`/interoperability/events/${eventId}/replay`, payload || {});
    return response.data;
  },
  getTerminology: async (params?: {
    target_system?: string;
    status?: string;
  }): Promise<TerminologyMappingItem[]> => {
    const response = await apiClient.get<TerminologyMappingItem[]>('/interoperability/terminology', { params });
    return response.data;
  },
  lookupTerminology: async (payload: {
    source_system: string;
    source_code: string;
    source_display: string;
    target_system: string;
  }): Promise<TerminologyMappingItem | Record<string, any>> => {
    const response = await apiClient.post('/interoperability/terminology/lookup', payload);
    return response.data;
  },
  getAbdmAssessment: async (): Promise<AbdmAssessmentResponse> => {
    const response = await apiClient.get<AbdmAssessmentResponse>('/interoperability/abdm/assessment');
    return response.data;
  },
};

export interface OperationalTelemetrySnapshot {
  collected_at: string;
  api_status: string;
  api_latency_p95_ms: number;
  api_probe_latency_ms: number;
  database_status: string;
  db_pool_in_use: number;
  db_pool_capacity: number;
  db_pool_utilization_pct: number;
  redis_status: string;
  ml_registry_status: string;
  active_workers: Array<{
    name: string;
    status: string;
    cadence: string;
  }>;
  hl7_fhir_dlq_backlog: number;
  hl7_fhir_failed_events: number;
  hl7_fhir_replayed_events: number;
  healthy_endpoints: number;
  total_endpoints: number;
  ml_latency_p50_ms: number;
  ml_latency_p95_ms: number;
  ml_cache_hit_rate: number;
  ml_abstention_rate: number;
  approved_model_versions: number;
  champion_model_versions: number;
  drift_alert_count: number;
  telemetry_source: string;
}

export const observabilityApi = {
  getOperationalTelemetry: async (): Promise<OperationalTelemetrySnapshot> => {
    const rootBase = API_BASE_URL.replace(/\/api\/v1\/?$/, '');
    const probeStart = performance.now();

    const [readySettled, obsSettled, interopSettled, mlTelSettled, modelsSettled, driftSettled] =
      await Promise.allSettled([
        axios.get(`${rootBase}/health/ready`, {
          timeout: 5000,
          validateStatus: () => true,
        }),
        apiClient.get('/observability/summary', { timeout: 5000 }),
        apiClient.get<InteroperabilitySummary>('/interoperability/summary'),
        apiClient.get<InferenceTelemetryResponse>('/predictive-intelligence/telemetry/inference', {
          params: { window_days: 30 },
        }),
        apiClient.get<{ versions: GovernedModelVersion[] }>('/predictive-intelligence/models'),
        apiClient.get<MLDriftMetricItem[]>('/predictive-intelligence/drift'),
      ]);

    const probeLatencyMs = Math.round((performance.now() - probeStart) * 100) / 100;
    const readyData =
      readySettled.status === 'fulfilled' && readySettled.value?.data ? readySettled.value.data : {};
    const obsData =
      obsSettled.status === 'fulfilled' && obsSettled.value?.data ? obsSettled.value.data : null;
    const interopData =
      interopSettled.status === 'fulfilled' ? interopSettled.value.data : null;
    const mlTelData =
      mlTelSettled.status === 'fulfilled' ? mlTelSettled.value.data : null;
    const versions =
      modelsSettled.status === 'fulfilled' ? modelsSettled.value.data?.versions || [] : [];
    const driftRows =
      driftSettled.status === 'fulfilled' ? driftSettled.value.data || [] : [];

    const dbPoolCapacity = Number(obsData?.db_pool_capacity ?? readyData?.db_pool_capacity ?? 25);
    const dbPoolInUse = Number(obsData?.db_pool_in_use ?? readyData?.db_pool_in_use ?? (readyData?.database === 'connected' ? 1 : 0));
    const dbPoolUtilPct =
      dbPoolCapacity > 0 ? Math.round((dbPoolInUse / dbPoolCapacity) * 1000) / 10 : 0;

    const dlqBacklog = Number(
      obsData?.hl7_fhir_dlq_backlog ?? interopData?.dead_letter_events ?? 0
    );
    const failedEvents = Number(interopData?.failed_events ?? 0);
    const replayedEvents = Number(interopData?.replayed_events ?? 0);

    const activeWorkers = Array.isArray(obsData?.active_workers)
      ? obsData.active_workers
      : [
          {
            name: 'MLOps Drift Monitoring Worker',
            status: readyData?.ml_registry === 'present' ? 'ACTIVE' : 'STANDBY',
            cadence: 'Every 3600s',
          },
          {
            name: 'Notification Outbox Delivery Worker',
            status: readyData?.database === 'connected' ? 'ACTIVE' : 'DEGRADED',
            cadence: 'Async Queue',
          },
          {
            name: 'HL7 v2 / FHIR R4 Ingestion Pipeline',
            status: readyData?.database === 'connected' ? 'ACTIVE' : 'DEGRADED',
            cadence: 'Event-Driven',
          },
        ];

    return {
      collected_at: new Date().toISOString(),
      api_status: String(obsData?.api_status ?? readyData?.status ?? 'unknown'),
      api_latency_p95_ms: Number(obsData?.api_latency_p95_ms ?? probeLatencyMs),
      api_probe_latency_ms: probeLatencyMs,
      database_status: String(obsData?.database_status ?? readyData?.database ?? 'unknown'),
      db_pool_in_use: dbPoolInUse,
      db_pool_capacity: dbPoolCapacity,
      db_pool_utilization_pct: dbPoolUtilPct,
      redis_status: String(obsData?.redis_status ?? readyData?.redis ?? 'skipped'),
      ml_registry_status: String(readyData?.ml_registry ?? 'unknown'),
      active_workers: activeWorkers,
      hl7_fhir_dlq_backlog: dlqBacklog,
      hl7_fhir_failed_events: failedEvents,
      hl7_fhir_replayed_events: replayedEvents,
      healthy_endpoints: Number(interopData?.healthy_endpoints ?? 0),
      total_endpoints: Number(interopData?.total_endpoints ?? 0),
      ml_latency_p50_ms: Number(mlTelData?.latency_p50_ms ?? 0),
      ml_latency_p95_ms: Number(mlTelData?.latency_p95_ms ?? 0),
      ml_cache_hit_rate: Number(mlTelData?.cache_hit_rate ?? 0),
      ml_abstention_rate: Number(mlTelData?.abstention_rate ?? 0),
      approved_model_versions: versions.filter((v) => v.status === 'APPROVED').length,
      champion_model_versions: versions.filter((v) => v.deployment_stage === 'CHAMPION').length,
      drift_alert_count: driftRows.filter((d) => d.drift_alert_level !== 'NORMAL').length,
      telemetry_source: obsData ? 'OBSERVABILITY_SUMMARY_API' : 'LIVE_AGGREGATED_PROBES',
    };
  },
};






