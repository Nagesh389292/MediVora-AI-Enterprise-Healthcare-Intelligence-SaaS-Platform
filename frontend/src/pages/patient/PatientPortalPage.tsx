import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  HeartPulse,
  ShieldAlert,
  PhoneCall,
  Calendar,
  CheckCircle2,
  Clock,
  AlertTriangle,
  FileText,
  Pill,
  Sparkles,
  MessageSquare,
  HelpCircle,
  Activity,
  ChevronRight,
  Check,
  X,
  AlertOctagon,
  Compass,
  Award,
  Info,
  Users,
  UserPlus,
  Trash2,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  patientApi,
  careCompanionApi,
  patientJourneyApi,
  appointmentApi,
} from '../../services/api';
import {
  Patient,
  PatientInstruction,
  HospitalEmergencyProfile,
  MedicationReminderSchedule,
  MedicationDoseLog,
  MedicationAdherenceSummary,
  PatientUnderstandingCheck,
  RecoveryAssignment,
  RecoverySubmissionResponse,
  PatientJourneyTimeline,
  PatientServiceTicketSummary,
  CaregiverListItem,
  CaregiverInviteCreate,
} from '../../types';

export const PatientPortalPage: React.FC = () => {
  const { user } = useAuth();
  const navigate = useNavigate();

  // Patient profile state
  const [patient, setPatient] = useState<Patient | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Active navigation tab
  const [activeTab, setActiveTab] = useState<
    'overview' | 'journey' | 'instructions' | 'medications' | 'recovery' | 'tickets' | 'caregivers'
  >('overview');

  // Caregiver delegation state
  const [caregivers, setCaregivers] = useState<CaregiverListItem[]>([]);
  const [showInviteModal, setShowInviteModal] = useState(false);
  const [isInvitingCaregiver, setIsInvitingCaregiver] = useState(false);
  const [caregiverConsentActive, setCaregiverConsentActive] = useState<boolean>(true);
  const [caregiverActionMsg, setCaregiverActionMsg] = useState<{
    type: 'success' | 'error';
    text: string;
  } | null>(null);
  const [inviteForm, setInviteForm] = useState<CaregiverInviteCreate>({
    email: '',
    full_name: '',
    relationship_type: 'FAMILY_MEMBER',
    permissions: 'FULL_CARE_DELEGATE',
    expires_at: '',
    notes: '',
  });

  // Care data states
  const [emergencyProfile, setEmergencyProfile] = useState<HospitalEmergencyProfile | null>(null);
  const [emergencyLang, setEmergencyLang] = useState<string>('en');
  const [instructions, setInstructions] = useState<PatientInstruction[]>([]);
  const [showSuperseded, setShowSuperseded] = useState(false);
  const [timeline, setTimeline] = useState<PatientJourneyTimeline | null>(null);
  const [reminders, setReminders] = useState<MedicationReminderSchedule[]>([]);
  const [doseLogs, setDoseLogs] = useState<MedicationDoseLog[]>([]);
  const [adherence, setAdherence] = useState<MedicationAdherenceSummary | null>(null);
  const [recoveryAssignments, setRecoveryAssignments] = useState<RecoveryAssignment[]>([]);
  const [tickets, setTickets] = useState<PatientServiceTicketSummary[]>([]);
  const [appointments, setAppointments] = useState<any[]>([]);

  // Teach-back modal state
  const [selectedInstructionForTeachBack, setSelectedInstructionForTeachBack] =
    useState<PatientInstruction | null>(null);
  const [teachBackQuestions] = useState<Record<string, string>>({
    wound_care: 'How often should the incision dressing be cleaned and kept dry?',
    medication_routine: 'When should your prescribed morning medication be taken?',
    red_flag_symptoms: 'What symptoms indicate you should immediately contact emergency care?',
  });
  const [teachBackAnswers, setTeachBackAnswers] = useState<Record<string, string>>({
    wound_care: '',
    medication_routine: '',
    red_flag_symptoms: '',
  });
  const [comprehensionScore, setComprehensionScore] = useState<number>(0.85);
  const [teachBackNotes, setTeachBackNotes] = useState<string>('');
  const [teachBackNeedsHelp, setTeachBackNeedsHelp] = useState<boolean>(false);
  const [isSubmittingTeachBack, setIsSubmittingTeachBack] = useState(false);
  const [teachBackResult, setTeachBackResult] = useState<PatientUnderstandingCheck | null>(null);

  // Recovery Check-In modal/form state
  const [selectedAssignment, setSelectedAssignment] = useState<RecoveryAssignment | null>(null);
  const [symptomSeverityScore, setSymptomSeverityScore] = useState<number>(2.0);
  const [recoveryAnswers, setRecoveryAnswers] = useState<Record<string, any>>({
    pain_level: 'MILD',
    mobility_status: 'WALKING_WITH_ASSISTANCE',
    incision_status: 'CLEAN_DRY',
    diet_tolerance: 'NORMAL',
  });
  const [recoveryNotes, setRecoveryNotes] = useState<string>('');
  const [emergencyTriggeredWarning, setEmergencyTriggeredWarning] = useState<boolean>(false);
  const [isSubmittingRecovery, setIsSubmittingRecovery] = useState(false);
  const [recoveryResult, setRecoveryResult] = useState<RecoverySubmissionResponse | null>(null);

  // Ticket creation state
  const [showTicketModal, setShowTicketModal] = useState(false);
  const [ticketCategory, setTicketCategory] = useState('MEDICATION');
  const [ticketDescription, setTicketDescription] = useState('');
  const [isSubmittingTicket, setIsSubmittingTicket] = useState(false);

  // One-tap dose logging feedback state
  const [doseActionStatus, setDoseActionStatus] = useState<string | null>(null);

  const loadPortalData = useCallback(async () => {
    setIsLoading(true);
    try {
      const patientsRes = await patientApi.getPatients({ page: 1, page_size: 10 });
      if (!patientsRes.items || patientsRes.items.length === 0) {
        setIsLoading(false);
        return;
      }
      const currentPatient = patientsRes.items[0];
      setPatient(currentPatient);

      const [
        emergencyData,
        instrData,
        timelineData,
        reminderData,
        doseData,
        adherenceData,
        recoveryData,
        ticketData,
        apptData,
        caregiverData,
      ] = await Promise.allSettled([
        careCompanionApi.getEmergencyProfile(),
        careCompanionApi.getPatientInstructions(currentPatient.id),
        patientJourneyApi.getTimeline(currentPatient.id),
        careCompanionApi.getPatientReminders(currentPatient.id),
        careCompanionApi.getPatientDoses(currentPatient.id),
        careCompanionApi.getMedicationAdherence(currentPatient.id),
        careCompanionApi.getRecoveryAssignments(currentPatient.id),
        patientJourneyApi.getPatientTickets(currentPatient.id),
        appointmentApi.getAppointments(),
        careCompanionApi.getPatientCaregivers(currentPatient.id),
      ]);

      if (emergencyData.status === 'fulfilled') setEmergencyProfile(emergencyData.value);
      if (instrData.status === 'fulfilled') setInstructions(instrData.value);
      if (timelineData.status === 'fulfilled') setTimeline(timelineData.value);
      if (reminderData.status === 'fulfilled') setReminders(reminderData.value);
      if (doseData.status === 'fulfilled') setDoseLogs(doseData.value);
      if (adherenceData.status === 'fulfilled') setAdherence(adherenceData.value);
      if (recoveryData.status === 'fulfilled') setRecoveryAssignments(recoveryData.value);
      if (ticketData.status === 'fulfilled') setTickets(ticketData.value);
      if (apptData.status === 'fulfilled') setAppointments(apptData.value);
      if (caregiverData.status === 'fulfilled') setCaregivers(caregiverData.value);

      try {
        const consents = await patientJourneyApi.getConsents(currentPatient.id);
        const cgConsent = consents.find((c: any) => c.consent_type === 'CAREGIVER_ACCESS');
        if (cgConsent) {
          setCaregiverConsentActive(cgConsent.granted && !cgConsent.revoked_at);
        }
      } catch {
        // consent query best effort
      }
    } catch (err: any) {
      console.error('Failed to load patient portal', err);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPortalData();
  }, [user, loadPortalData]);

  // Caregiver handlers
  const handleInviteCaregiverSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patient) return;
    setIsInvitingCaregiver(true);
    setCaregiverActionMsg(null);
    try {
      await careCompanionApi.inviteCaregiver(patient.id, inviteForm);
      setCaregiverActionMsg({
        type: 'success',
        text: `Caregiver ${inviteForm.full_name} invited successfully.`,
      });
      setShowInviteModal(false);
      setInviteForm({
        email: '',
        full_name: '',
        relationship_type: 'FAMILY_MEMBER',
        permissions: 'FULL_CARE_DELEGATE',
        expires_at: '',
        notes: '',
      });
      const updated = await careCompanionApi.getPatientCaregivers(patient.id);
      setCaregivers(updated);
    } catch (err: any) {
      setCaregiverActionMsg({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to invite caregiver. Please check the inputs.',
      });
    } finally {
      setIsInvitingCaregiver(false);
    }
  };

  const handleRevokeCaregiver = async (caregiverUserId: string, caregiverName: string) => {
    if (!patient) return;
    if (
      !window.confirm(
        `Are you sure you want to immediately revoke access for ${caregiverName}? They will no longer be able to access your care dashboard.`
      )
    ) {
      return;
    }
    try {
      await careCompanionApi.revokeCaregiver(patient.id, caregiverUserId);
      setCaregiverActionMsg({ type: 'success', text: `Access revoked for ${caregiverName}.` });
      const updated = await careCompanionApi.getPatientCaregivers(patient.id);
      setCaregivers(updated);
    } catch (err: any) {
      setCaregiverActionMsg({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to revoke caregiver access.',
      });
    }
  };

  const handleToggleGlobalCaregiverConsent = async () => {
    if (!patient) return;
    const newStatus = !caregiverConsentActive;
    try {
      await patientJourneyApi.recordConsent(patient.id, {
        consent_type: 'CAREGIVER_ACCESS',
        granted: newStatus,
        notes: newStatus
          ? 'Patient granted caregiver access'
          : 'Patient revoked caregiver access',
      });
      setCaregiverConsentActive(newStatus);
      setCaregiverActionMsg({
        type: 'success',
        text: newStatus
          ? 'Global caregiver access enabled. Authorized family members can now access your portal.'
          : 'Global caregiver access suspended. All caregiver access is blocked fail-closed.',
      });
    } catch (err: any) {
      setCaregiverActionMsg({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to update caregiver consent.',
      });
    }
  };

  // Handle one-tap dose logging
  const handleQuickDoseLog = async (
    prescriptionItemId: string,
    scheduleId: string | undefined,
    action: 'TAKEN' | 'MISSED' | 'SKIPPED'
  ) => {
    if (!patient) return;
    try {
      setDoseActionStatus(`Recording dose as ${action}...`);
      await careCompanionApi.recordMedicationDose(patient.id, {
        prescription_item_id: prescriptionItemId,
        schedule_id: scheduleId,
        action,
        scheduled_dose_time: new Date().toISOString(),
      });
      const [newDoses, newAdherence] = await Promise.all([
        careCompanionApi.getPatientDoses(patient.id),
        careCompanionApi.getMedicationAdherence(patient.id),
      ]);
      setDoseLogs(newDoses);
      setAdherence(newAdherence);
      setDoseActionStatus(`Dose logged as ${action} (Patient Confirmed).`);
      setTimeout(() => setDoseActionStatus(null), 3000);
    } catch (e: any) {
      setDoseActionStatus(e.response?.data?.detail || 'Failed to log dose.');
      setTimeout(() => setDoseActionStatus(null), 4000);
    }
  };

  // Handle teach-back submission
  const handleSubmitTeachBack = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedInstructionForTeachBack) return;
    setIsSubmittingTeachBack(true);
    try {
      const res = await careCompanionApi.recordUnderstandingCheck(
        selectedInstructionForTeachBack.id,
        {
          check_type: 'TEACH_BACK',
          questions_json: teachBackQuestions,
          responses_json: teachBackAnswers,
          comprehension_score: comprehensionScore,
          clarification_needed: teachBackNeedsHelp || comprehensionScore < 0.7,
          clarification_notes:
            teachBackNotes ||
            (comprehensionScore < 0.7
              ? 'Deficit detected, nursing navigator notified.'
              : undefined),
        }
      );
      setTeachBackResult(res);
      if (patient) {
        const refreshed = await careCompanionApi.getPatientInstructions(patient.id);
        setInstructions(refreshed);
      }
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to submit teach-back confirmation.');
    } finally {
      setIsSubmittingTeachBack(false);
    }
  };

  // Handle recovery check-in submission
  const handleSubmitRecovery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patient || !selectedAssignment) return;
    setIsSubmittingRecovery(true);
    try {
      const res = await careCompanionApi.submitRecoveryCheckin(patient.id, selectedAssignment.id, {
        responses_json: recoveryAnswers,
        symptom_severity_score: symptomSeverityScore,
        free_text_notes: recoveryNotes,
      });
      setRecoveryResult(res);
      if (res.emergency_triggered) {
        setEmergencyTriggeredWarning(true);
      }
      const refreshed = await careCompanionApi.getRecoveryAssignments(patient.id);
      setRecoveryAssignments(refreshed);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to submit recovery check-in.');
    } finally {
      setIsSubmittingRecovery(false);
    }
  };

  // Handle service recovery ticket creation
  const handleCreateTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patient || !ticketDescription.trim()) return;
    setIsSubmittingTicket(true);
    try {
      await patientJourneyApi.createTicket(patient.id, {
        category: ticketCategory,
        description: ticketDescription,
      });
      setTicketDescription('');
      setShowTicketModal(false);
      const refreshed = await patientJourneyApi.getPatientTickets(patient.id);
      setTickets(refreshed);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to submit question/ticket.');
    } finally {
      setIsSubmittingTicket(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="text-center space-y-3">
          <div className="w-10 h-10 border-2 border-tealbrand-600 border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-sm font-medium text-[var(--text-secondary)]">
            Loading your Care Companion portal...
          </p>
        </div>
      </div>
    );
  }

  const activeInstructions = instructions.filter((i) => i.status === 'ACTIVE');
  const displayedInstructions = showSuperseded ? instructions : activeInstructions;

  const operatingMode = emergencyProfile?.operating_mode || 'UNCONFIGURED_FALLBACK';
  const localizedBanners = emergencyProfile?.localized_emergency_banners_json || {};
  const currentBannerText =
    localizedBanners[emergencyLang] ||
    localizedBanners['en'] ||
    'In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services.';

  const portalTabs = [
    { id: 'overview', label: 'Care Dashboard', icon: HeartPulse },
    { id: 'journey', label: 'My Care Journey', icon: Compass },
    { id: 'instructions', label: `Instructions (${instructions.length})`, icon: FileText },
    { id: 'medications', label: 'Medications & Doses', icon: Pill },
    { id: 'recovery', label: `Recovery Check-In (${recoveryAssignments.length})`, icon: Activity },
    { id: 'tickets', label: `Questions & Tickets (${tickets.length})`, icon: MessageSquare },
    { id: 'caregivers', label: `Caregivers & Delegation (${caregivers.length})`, icon: Users },
  ] as const;

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* 1. Calm Header & Identity Card */}
      <div className="rounded-xl border border-[var(--border-subtle)] bg-navy-900 text-white p-6 md:p-8 shadow-[var(--shadow-card)]">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-tealbrand-600/20 text-teal-300 border border-teal-400/30 inline-flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-teal-400 animate-pulse" aria-hidden="true" />
                Active Care Portal
              </span>
              <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-white/10 text-slate-200 border border-white/15 tabular-nums">
                MRN: {patient?.mrn || 'N/A'}
              </span>
              {patient?.blood_group && (
                <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-rose-500/20 text-rose-200 border border-rose-400/30">
                  Blood Group: {patient.blood_group}
                </span>
              )}
            </div>
            <h1 className="text-2xl md:text-[28px] font-semibold tracking-tight text-white">
              {patient ? `${patient.first_name} ${patient.last_name}` : 'Patient Portal'}
            </h1>
            <p className="text-sm text-slate-300 max-w-2xl leading-relaxed">
              Review your clinically verified care instructions, track recovery check-ins, log daily
              medication doses, and manage caregiver access.
            </p>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() => setActiveTab('recovery')}
              className="min-h-[44px] px-4 py-2.5 bg-tealbrand-600 hover:bg-tealbrand-700 text-white font-semibold rounded-lg text-sm transition-colors flex items-center justify-center gap-2 shadow-xs"
            >
              <Activity className="w-4 h-4" aria-hidden="true" />
              Recovery Check-In
            </button>
            <button
              type="button"
              onClick={() => setShowTicketModal(true)}
              className="min-h-[44px] px-4 py-2.5 bg-white/10 hover:bg-white/20 text-white font-semibold rounded-lg text-sm border border-white/20 transition-colors flex items-center justify-center gap-2"
            >
              <HelpCircle className="w-4 h-4" aria-hidden="true" />
              Ask Care Team
            </button>
          </div>
        </div>
      </div>

      {/* 2. Non-Auto-Dismissing Emergency Guidance Panel */}
      <section
        aria-label="Emergency Guidance"
        className={`rounded-xl border p-5 transition-colors ${
          operatingMode === 'CONFIGURED'
            ? 'bg-[var(--status-critical-bg)] border-rose-500/35 text-[var(--text-primary)]'
            : 'bg-[var(--status-warning-bg)] border-amber-500/35 text-[var(--text-primary)]'
        }`}
      >
        <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
          <div className="flex items-start gap-3.5">
            <div
              className={`p-2.5 rounded-lg shrink-0 ${
                operatingMode === 'CONFIGURED'
                  ? 'bg-rose-600 text-white'
                  : 'bg-amber-600 text-white'
              }`}
              aria-hidden="true"
            >
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
                  Emergency Guidance
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                    operatingMode === 'CONFIGURED'
                      ? 'bg-rose-500/15 text-[var(--status-critical)] border-rose-500/30'
                      : 'bg-amber-500/15 text-[var(--status-warning)] border-amber-500/30'
                  }`}
                >
                  Mode: {operatingMode}
                </span>
              </div>
              <p className="text-sm text-[var(--text-secondary)] leading-relaxed max-w-3xl">
                {currentBannerText}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 shrink-0 w-full md:w-auto justify-end">
            <div className="flex items-center gap-2 text-xs">
              <label
                htmlFor="patient-portal-lang"
                className="text-xs text-[var(--text-secondary)] font-medium"
              >
                Language:
              </label>
              <select
                id="patient-portal-lang"
                aria-label="Emergency guidance language"
                value={emergencyLang}
                onChange={(e) => setEmergencyLang(e.target.value)}
                className="h-10 text-xs font-semibold bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-lg px-2.5 text-[var(--text-primary)] focus:outline-none focus:border-tealbrand-600"
              >
                <option value="en">English (en)</option>
                <option value="es">Español (es)</option>
                <option value="hi">हिन्दी (hi)</option>
                <option value="te">తెలుగు (te)</option>
                <option value="ta">தமிழ் (ta)</option>
                <option value="kn">ಕನ್ನಡ (kn)</option>
                <option value="mr">मराठी (mr)</option>
                <option value="bn">বাংলা (bn)</option>
              </select>
            </div>

            {emergencyProfile?.hospital_ed_hotline && (
              <a
                href={`tel:${emergencyProfile.hospital_ed_hotline}`}
                className="min-h-[44px] px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white font-semibold rounded-lg text-xs flex items-center gap-1.5 shadow-xs transition-colors"
              >
                <PhoneCall className="w-3.5 h-3.5" aria-hidden="true" />
                ED Hotline: {emergencyProfile.hospital_ed_hotline}
              </a>
            )}
          </div>
        </div>
      </section>

      {/* Action feedback alert */}
      {doseActionStatus && (
        <div
          role="status"
          className="p-3.5 rounded-xl bg-tealbrand-50 dark:bg-tealbrand-600/15 border border-tealbrand-600/30 text-tealbrand-700 dark:text-teal-200 text-xs font-medium flex items-center gap-2"
        >
          <CheckCircle2 className="w-4 h-4 text-tealbrand-600 shrink-0" aria-hidden="true" />
          <span>{doseActionStatus}</span>
        </div>
      )}

      {/* 3. Tabbed Navigation Bar */}
      <div
        role="tablist"
        aria-label="Patient portal sections"
        className="flex items-center gap-1.5 overflow-x-auto pb-2 border-b border-[var(--border-subtle)]"
      >
        {portalTabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => setActiveTab(tab.id)}
              className={`min-h-[44px] px-4 py-2 rounded-lg text-xs font-semibold transition-colors flex items-center gap-2 shrink-0 ${
                isActive
                  ? 'bg-tealbrand-600 text-white shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]'
              }`}
            >
              <Icon className="w-4 h-4" aria-hidden="true" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* 4. Tab 1: Care Dashboard (Overview) */}
      {activeTab === 'overview' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex items-center gap-4">
              <div className="w-11 h-11 rounded-lg bg-tealbrand-50 dark:bg-tealbrand-600/15 text-tealbrand-600 dark:text-teal-300 flex items-center justify-center shrink-0">
                <FileText className="w-5 h-5" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs text-[var(--text-secondary)] font-medium">
                  Approved Instructions
                </p>
                <p className="text-2xl font-semibold text-[var(--text-primary)] mt-0.5 tabular-nums">
                  {activeInstructions.length}
                </p>
                <p className="text-[11px] text-[var(--status-success)] font-semibold mt-0.5">
                  Clinically Verified
                </p>
              </div>
            </div>

            <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex items-center gap-4">
              <div className="w-11 h-11 rounded-lg bg-[var(--status-success-bg)] text-[var(--status-success)] flex items-center justify-center shrink-0">
                <Award className="w-5 h-5" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs text-[var(--text-secondary)] font-medium">
                  Medication Adherence
                </p>
                <p className="text-2xl font-semibold text-[var(--text-primary)] mt-0.5 tabular-nums">
                  {adherence ? `${adherence.adherence_percentage}%` : '100%'}
                </p>
                <p className="text-[11px] text-[var(--text-muted)] font-medium mt-0.5 tabular-nums">
                  {adherence?.taken_doses || 0} taken of {adherence?.total_doses || 0}
                </p>
              </div>
            </div>

            <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex items-center gap-4">
              <div className="w-11 h-11 rounded-lg bg-[var(--status-info-bg)] text-[var(--status-info)] flex items-center justify-center shrink-0">
                <Calendar className="w-5 h-5" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs text-[var(--text-secondary)] font-medium">Upcoming Visits</p>
                <p className="text-2xl font-semibold text-[var(--text-primary)] mt-0.5 tabular-nums">
                  {appointments.length}
                </p>
                <p className="text-[11px] text-[var(--status-info)] font-semibold mt-0.5">
                  Next scheduled appointment
                </p>
              </div>
            </div>

            <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex items-center gap-4">
              <div className="w-11 h-11 rounded-lg bg-[var(--status-warning-bg)] text-[var(--status-warning)] flex items-center justify-center shrink-0">
                <MessageSquare className="w-5 h-5" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs text-[var(--text-secondary)] font-medium">Open Questions</p>
                <p className="text-2xl font-semibold text-[var(--text-primary)] mt-0.5 tabular-nums">
                  {tickets.filter((t) => t.status === 'OPEN').length}
                </p>
                <p className="text-[11px] text-[var(--status-warning)] font-semibold mt-0.5">
                  SLA response tracked
                </p>
              </div>
            </div>
          </div>

          {/* Today's Medications Quick Log Card */}
          <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
            <div className="flex items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-tealbrand-50 dark:bg-tealbrand-600/15 text-tealbrand-600 dark:text-teal-300 rounded-lg">
                  <Pill className="w-5 h-5" aria-hidden="true" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-[var(--text-primary)]">
                    Today's Medication Schedule
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Log your scheduled dose status in one tap (Patient-Confirmed)
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setActiveTab('medications')}
                className="min-h-[40px] px-3 text-xs font-semibold text-tealbrand-600 hover:text-tealbrand-700 flex items-center gap-1 rounded-lg hover:bg-[var(--bg-subtle)]"
              >
                <span>View History</span>
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            {reminders.length === 0 ? (
              <div className="p-6 text-center text-xs text-[var(--text-muted)] bg-[var(--bg-canvas)] rounded-lg border border-[var(--border-subtle)]">
                No active medication reminder schedules configured.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {reminders.map((rem) => (
                  <div
                    key={rem.id}
                    className="p-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] flex flex-col justify-between gap-3"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-[var(--text-primary)]">
                          {rem.instructions ||
                            `Prescription Item #${rem.prescription_item_id.slice(-6)}`}
                        </span>
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/20 dark:bg-tealbrand-600/15 dark:text-teal-300 tabular-nums">
                          {rem.dose_quantity} {rem.dose_unit}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] mt-1 flex items-center gap-1.5">
                        <Clock className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                        <span>
                          Schedule:{' '}
                          {rem.reminder_times?.join(', ') || rem.schedule_cron || 'Daily at 08:00'}
                        </span>
                      </p>
                    </div>

                    <div className="flex items-center gap-2 pt-2.5 border-t border-[var(--border-subtle)]">
                      <button
                        type="button"
                        onClick={() => handleQuickDoseLog(rem.prescription_item_id, rem.id, 'TAKEN')}
                        className="flex-1 min-h-[44px] px-3 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-semibold transition-colors flex items-center justify-center gap-1.5"
                      >
                        <Check className="w-4 h-4" aria-hidden="true" />
                        <span>Taken</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          handleQuickDoseLog(rem.prescription_item_id, rem.id, 'SKIPPED')
                        }
                        className="min-h-[44px] px-3.5 bg-[var(--status-warning-bg)] hover:opacity-90 text-[var(--status-warning)] border border-amber-500/30 rounded-lg text-xs font-semibold transition-colors"
                      >
                        Skip
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          handleQuickDoseLog(rem.prescription_item_id, rem.id, 'MISSED')
                        }
                        className="min-h-[44px] px-3.5 bg-[var(--status-critical-bg)] hover:opacity-90 text-[var(--status-critical)] border border-rose-500/30 rounded-lg text-xs font-semibold transition-colors"
                      >
                        Missed
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Active Instructions & Upcoming Visits Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-[var(--text-primary)] flex items-center gap-2">
                  <FileText className="w-4 h-4 text-tealbrand-600" aria-hidden="true" />
                  Active Approved Instructions
                </h2>
                <button
                  type="button"
                  onClick={() => setActiveTab('instructions')}
                  className="text-xs font-semibold text-tealbrand-600 hover:text-tealbrand-700"
                >
                  View All
                </button>
              </div>

              {activeInstructions.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] py-4 text-center">
                  No active discharge instructions published.
                </p>
              ) : (
                <div className="space-y-3">
                  {activeInstructions.slice(0, 2).map((ins) => (
                    <div
                      key={ins.id}
                      className="p-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-[var(--text-primary)]">
                          {ins.title || ins.condition_summary_plain || 'Care Instruction'}
                        </span>
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[var(--status-success-bg)] text-[var(--status-success)] border border-emerald-500/25 shrink-0">
                          Version {ins.version_number} (ACTIVE)
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] line-clamp-2 leading-relaxed">
                        {ins.condition_summary_plain || ins.clinical_summary_plain}
                      </p>
                      <div className="pt-2 flex items-center justify-between text-xs">
                        <span className="text-[var(--text-muted)]">
                          Follow-up: {ins.follow_up_summary || 'Per outpatient schedule'}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedInstructionForTeachBack(ins);
                            setActiveTab('instructions');
                          }}
                          className="font-semibold text-tealbrand-600 hover:text-tealbrand-700"
                        >
                          Confirm Understanding &rarr;
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-[var(--text-primary)] flex items-center gap-2">
                  <Calendar className="w-4 h-4 text-intel-600" aria-hidden="true" />
                  Upcoming Outpatient Visits
                </h2>
                <button
                  type="button"
                  onClick={() => navigate('/appointments')}
                  className="text-xs font-semibold text-tealbrand-600 hover:text-tealbrand-700"
                >
                  Manage Appointments
                </button>
              </div>

              {appointments.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] py-4 text-center">
                  No scheduled appointments on file.
                </p>
              ) : (
                <div className="space-y-3">
                  {appointments.slice(0, 3).map((apt: any) => (
                    <div
                      key={apt.id}
                      className="p-3.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] flex items-center justify-between gap-3"
                    >
                      <div>
                        <p className="text-sm font-semibold text-[var(--text-primary)]">
                          {apt.doctor ? `Dr. ${apt.doctor.full_name}` : 'Attending Physician'}
                        </p>
                        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                          {apt.department || 'Outpatient Clinic'} •{' '}
                          {apt.appointment_type || 'FOLLOW_UP'}
                        </p>
                      </div>
                      <div className="text-right">
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[var(--status-info-bg)] text-[var(--status-info)]">
                          {apt.status || 'SCHEDULED'}
                        </span>
                        <p className="text-[11px] text-[var(--text-muted)] mt-1 tabular-nums">
                          {new Date(
                            apt.scheduled_start_time || apt.appointment_date
                          ).toLocaleDateString()}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 5. Tab 2: My Care Journey (Live Timeline) */}
      {activeTab === 'journey' && (
        <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-6">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-[var(--text-primary)]">
                Chronological Care Timeline
              </h2>
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                Real-time milestone progression from your verified electronic medical record.
              </p>
            </div>
            {timeline?.current_status && (
              <span className="px-3 py-1 rounded-full text-xs font-semibold bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/25 dark:bg-tealbrand-600/15 dark:text-teal-300">
                Status: {timeline.current_status}
              </span>
            )}
          </div>

          {timeline?.what_happens_next_summary && (
            <div className="p-4 rounded-xl bg-tealbrand-50/70 dark:bg-tealbrand-600/10 border border-tealbrand-600/25 flex items-start gap-3">
              <Sparkles className="w-5 h-5 text-tealbrand-600 shrink-0 mt-0.5" aria-hidden="true" />
              <div>
                <p className="text-xs font-semibold text-[var(--text-primary)]">
                  What happens next?
                </p>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5 leading-relaxed">
                  {timeline.what_happens_next_summary}
                </p>
              </div>
            </div>
          )}

          {!timeline?.steps || timeline.steps.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] py-8 text-center">
              No care milestones recorded yet.
            </p>
          ) : (
            <div className="space-y-4 pl-4 border-l-2 border-[var(--border-subtle)]">
              {timeline.steps.map((ms, idx) => (
                <div key={ms.step_id || idx} className="relative pl-6 space-y-1">
                  <div
                    className={`absolute -left-[25px] top-0.5 w-4 h-4 rounded-full border-2 bg-[var(--bg-surface)] ${
                      ms.status === 'COMPLETED'
                        ? 'border-emerald-600 bg-emerald-600'
                        : ms.status === 'IN_PROGRESS'
                          ? 'border-tealbrand-600 bg-tealbrand-600 animate-pulse'
                          : 'border-[var(--border-strong)]'
                    }`}
                    aria-hidden="true"
                  />
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-[var(--text-primary)]">
                      {ms.title}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                        ms.status === 'COMPLETED'
                          ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                          : ms.status === 'IN_PROGRESS'
                            ? 'bg-tealbrand-50 text-tealbrand-700 dark:bg-tealbrand-600/15 dark:text-teal-300'
                            : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                      }`}
                    >
                      {ms.status}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {ms.details}
                  </p>
                  {ms.display_time && (
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Time: {ms.display_time} • Department: {ms.department}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 6. Tab 3: Instructions & Teach-Back Confirmation */}
      {activeTab === 'instructions' && (
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)]">
            <div>
              <h2 className="text-base font-semibold text-[var(--text-primary)]">
                Discharge & Care Instructions
              </h2>
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                Approved plain-language instructions authored and approved by your attending clinical
                team.
              </p>
            </div>
            <label className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)] cursor-pointer min-h-[44px]">
              <input
                type="checkbox"
                checked={showSuperseded}
                onChange={(e) => setShowSuperseded(e.target.checked)}
                className="w-4 h-4 rounded text-tealbrand-600 focus:ring-tealbrand-600"
              />
              <span>Show historical superseded versions</span>
            </label>
          </div>

          {displayedInstructions.length === 0 ? (
            <div className="bg-[var(--bg-surface)] p-12 rounded-xl border border-[var(--border-subtle)] text-center text-xs text-[var(--text-muted)]">
              No instructions currently published for your profile.
            </div>
          ) : (
            <div className="space-y-4">
              {displayedInstructions.map((ins) => (
                <div
                  key={ins.id}
                  className={`bg-[var(--bg-surface)] rounded-xl border p-6 shadow-[var(--shadow-card)] space-y-4 ${
                    ins.status === 'ACTIVE'
                      ? 'border-tealbrand-600/35'
                      : 'border-[var(--border-subtle)] opacity-90'
                  }`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-base font-semibold text-[var(--text-primary)]">
                          {ins.title || 'Post-Discharge Care Plan'}
                        </h3>
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                            ins.status === 'ACTIVE'
                              ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                              : 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                          }`}
                        >
                          Version {ins.version_number} • {ins.status}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-muted)] mt-1">
                        Scope: {ins.instruction_scope || 'POST_DISCHARGE'} • Approved by{' '}
                        {ins.approved_by_role || 'Clinician'} on{' '}
                        {ins.created_at ? new Date(ins.created_at).toLocaleDateString() : 'N/A'}
                      </p>
                    </div>

                    <button
                      type="button"
                      onClick={() => setSelectedInstructionForTeachBack(ins)}
                      className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold transition-colors flex items-center justify-center gap-1.5 shrink-0"
                    >
                      <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                      <span>Teach-Back Confirmation</span>
                    </button>
                  </div>

                  {ins.condition_summary_plain && (
                    <div className="space-y-1.5">
                      <h4 className="text-xs font-semibold text-[var(--text-secondary)] uppercase tracking-wider">
                        Clinical Condition
                      </h4>
                      <p className="text-sm text-[var(--text-primary)] leading-relaxed bg-[var(--bg-canvas)] p-4 rounded-lg border border-[var(--border-subtle)]">
                        {ins.condition_summary_plain}
                      </p>
                    </div>
                  )}

                  {ins.warning_signs_json && Object.keys(ins.warning_signs_json).length > 0 && (
                    <div className="space-y-1.5">
                      <h4 className="text-xs font-semibold text-[var(--status-critical)] uppercase tracking-wider flex items-center gap-1.5">
                        <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Red Flag Warning Signs</span>
                      </h4>
                      <div className="bg-[var(--status-critical-bg)] border border-rose-500/30 rounded-lg p-3.5 space-y-1">
                        {Object.entries(ins.warning_signs_json).map(([k, v]) => (
                          <div
                            key={k}
                            className="text-xs text-[var(--text-primary)] flex items-start gap-2"
                          >
                            <span className="font-semibold uppercase tracking-tight">{k}:</span>
                            <span>{String(v)}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {ins.follow_up_summary && (
                    <div className="text-xs text-[var(--text-secondary)] flex items-center gap-2 pt-1">
                      <Clock className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                      <span>Follow-up: {ins.follow_up_summary}</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Interactive Teach-Back Modal */}
          {selectedInstructionForTeachBack && (
            <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-[2px] flex items-center justify-center p-4">
              <div
                role="dialog"
                aria-modal="true"
                aria-labelledby="teach-back-modal-title"
                className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] max-w-2xl w-full p-6 md:p-8 space-y-6 shadow-2xl max-h-[90vh] overflow-y-auto"
              >
                <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-4">
                  <div>
                    <h3
                      id="teach-back-modal-title"
                      className="text-base font-semibold text-[var(--text-primary)]"
                    >
                      Educational Teach-Back Confirmation
                    </h3>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                      Confirming understanding for:{' '}
                      {selectedInstructionForTeachBack.title || 'Instruction Plan'}
                    </p>
                  </div>
                  <button
                    type="button"
                    aria-label="Close teach-back dialog"
                    onClick={() => {
                      setSelectedInstructionForTeachBack(null);
                      setTeachBackResult(null);
                    }}
                    className="p-2 rounded-lg hover:bg-[var(--bg-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  >
                    <X className="w-5 h-5" aria-hidden="true" />
                  </button>
                </div>

                {teachBackResult ? (
                  <div className="space-y-4">
                    <div
                      className={`p-5 rounded-xl border ${
                        (teachBackResult.comprehension_score || 0) >= 0.7
                          ? 'bg-[var(--status-success-bg)] border-emerald-500/30'
                          : 'bg-[var(--status-warning-bg)] border-amber-500/30'
                      }`}
                    >
                      <div className="flex items-center gap-2.5">
                        <CheckCircle2
                          className="w-5 h-5 text-[var(--status-success)]"
                          aria-hidden="true"
                        />
                        <h4 className="text-sm font-semibold text-[var(--text-primary)]">
                          Confirmation Recorded
                        </h4>
                      </div>
                      <p className="text-xs mt-2 leading-relaxed text-[var(--text-primary)]">
                        Teach-Back Response Completion Score:{' '}
                        <strong className="tabular-nums">
                          {((teachBackResult.comprehension_score || 0) * 100).toFixed(0)}%
                        </strong>
                      </p>
                      <p className="text-[11px] text-[var(--text-secondary)] mt-1.5 italic leading-normal">
                        Response completion indicator based on answered questionnaire items; does not
                        constitute a clinically validated diagnostic comprehension assessment.
                        Individual answers are preserved for nursing review.
                      </p>
                      {(teachBackResult.comprehension_score || 0) < 0.7 && (
                        <p className="text-xs text-[var(--status-warning)] mt-2 font-medium bg-[var(--bg-surface)]/80 p-2.5 rounded-lg border border-amber-500/30">
                          Because your score is below 70%, a Nursing Navigator has been notified to
                          follow up and assist you. This is an educational review, not an autonomous
                          clinical decision.
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedInstructionForTeachBack(null);
                        setTeachBackResult(null);
                      }}
                      className="w-full min-h-[44px] py-2.5 bg-navy-900 hover:bg-navy-800 text-white rounded-lg text-sm font-semibold"
                    >
                      Done
                    </button>
                  </div>
                ) : (
                  <form onSubmit={handleSubmitTeachBack} className="space-y-4">
                    <div className="p-3.5 bg-tealbrand-50 dark:bg-tealbrand-600/10 rounded-lg text-xs text-tealbrand-700 dark:text-teal-200 border border-tealbrand-600/25">
                      Please answer these 3 quick comprehension checks so your healthcare team can
                      verify that your care steps are clear.
                    </div>

                    <div className="space-y-3.5">
                      <div>
                        <label
                          htmlFor="tb-wound-care"
                          className="text-xs font-semibold text-[var(--text-primary)] block mb-1.5"
                        >
                          1. {teachBackQuestions.wound_care}
                        </label>
                        <input
                          id="tb-wound-care"
                          type="text"
                          required
                          value={teachBackAnswers.wound_care}
                          onChange={(e) =>
                            setTeachBackAnswers({
                              ...teachBackAnswers,
                              wound_care: e.target.value,
                            })
                          }
                          placeholder="e.g. Twice daily with sterile saline and clean gauze..."
                          className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor="tb-med-routine"
                          className="text-xs font-semibold text-[var(--text-primary)] block mb-1.5"
                        >
                          2. {teachBackQuestions.medication_routine}
                        </label>
                        <input
                          id="tb-med-routine"
                          type="text"
                          required
                          value={teachBackAnswers.medication_routine}
                          onChange={(e) =>
                            setTeachBackAnswers({
                              ...teachBackAnswers,
                              medication_routine: e.target.value,
                            })
                          }
                          placeholder="e.g. Every morning at 8:00 AM with food..."
                          className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor="tb-red-flags"
                          className="text-xs font-semibold text-[var(--text-primary)] block mb-1.5"
                        >
                          3. {teachBackQuestions.red_flag_symptoms}
                        </label>
                        <input
                          id="tb-red-flags"
                          type="text"
                          required
                          value={teachBackAnswers.red_flag_symptoms}
                          onChange={(e) =>
                            setTeachBackAnswers({
                              ...teachBackAnswers,
                              red_flag_symptoms: e.target.value,
                            })
                          }
                          placeholder="e.g. Fever over 38C, persistent nausea, or sudden severe pain..."
                          className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
                        />
                      </div>
                    </div>

                    <div className="pt-3 border-t border-[var(--border-subtle)] space-y-3">
                      <div>
                        <div className="flex items-center justify-between text-xs mb-1.5 font-semibold text-[var(--text-primary)]">
                          <label htmlFor="tb-confidence">
                            Self-Assessed Comprehension Confidence
                          </label>
                          <span className="tabular-nums text-tealbrand-600">
                            {(comprehensionScore * 100).toFixed(0)}%
                          </span>
                        </div>
                        <input
                          id="tb-confidence"
                          type="range"
                          min="0.0"
                          max="1.0"
                          step="0.05"
                          value={comprehensionScore}
                          onChange={(e) => setComprehensionScore(parseFloat(e.target.value))}
                          className="w-full accent-tealbrand-600"
                        />
                        <span className="text-[11px] text-[var(--text-muted)]">
                          Scores &lt; 70% automatically trigger nursing navigator outreach to ensure
                          you feel supported.
                        </span>
                      </div>

                      <label className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)] cursor-pointer pt-1">
                        <input
                          type="checkbox"
                          checked={teachBackNeedsHelp}
                          onChange={(e) => setTeachBackNeedsHelp(e.target.checked)}
                          className="w-4 h-4 rounded text-tealbrand-600 focus:ring-tealbrand-600"
                        />
                        <span>
                          I would like a nurse or doctor to call or message me to clarify
                          instructions.
                        </span>
                      </label>

                      {teachBackNeedsHelp && (
                        <div>
                          <label
                            htmlFor="tb-clarification-notes"
                            className="text-xs font-semibold text-[var(--text-primary)] block mb-1.5"
                          >
                            Clarification notes for nursing team:
                          </label>
                          <textarea
                            id="tb-clarification-notes"
                            rows={2}
                            value={teachBackNotes}
                            onChange={(e) => setTeachBackNotes(e.target.value)}
                            placeholder="What part of the instruction plan would you like help with?"
                            className="w-full text-xs p-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
                          />
                        </div>
                      )}
                    </div>

                    <div className="flex items-center justify-end gap-3 pt-4 border-t border-[var(--border-subtle)]">
                      <button
                        type="button"
                        onClick={() => setSelectedInstructionForTeachBack(null)}
                        className="min-h-[44px] px-4 py-2 border border-[var(--border-subtle)] rounded-lg text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={isSubmittingTeachBack}
                        className="min-h-[44px] px-5 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold shadow-xs transition-colors"
                      >
                        {isSubmittingTeachBack ? 'Recording...' : 'Submit Teach-Back'}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 7. Tab 4: Medication Reminders & Adherence */}
      {activeTab === 'medications' && (
        <div className="space-y-6">
          <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold text-[var(--text-primary)]">
                  Medication Reminders & Adherence
                </h2>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                  Track doses prescribed by your physician and self-report status with
                  PATIENT_CONFIRMED attribution.
                </p>
              </div>
              <div className="text-right">
                <span className="text-2xl font-bold text-tealbrand-600 dark:text-teal-400 tabular-nums">
                  {adherence ? `${adherence.adherence_percentage}%` : '100%'}
                </span>
                <p className="text-[11px] text-[var(--text-muted)] font-medium">
                  Verified Adherence Score
                </p>
              </div>
            </div>

            <div className="w-full bg-[var(--bg-subtle)] rounded-full h-2.5 overflow-hidden">
              <div
                className="bg-tealbrand-600 h-2.5 rounded-full transition-all duration-500"
                style={{ width: `${adherence ? adherence.adherence_percentage : 100}%` }}
              />
            </div>

            <div className="p-3.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] rounded-lg text-xs text-[var(--text-secondary)] flex items-start gap-2.5">
              <Info className="w-4 h-4 text-tealbrand-600 shrink-0 mt-0.5" aria-hidden="true" />
              <span>
                <strong>Clinical Safeguard Notice:</strong> This portal records self-reported dose
                status for adherence tracking. It does not alter your medical prescription, dosage
                amount, or frequency. Any dosage questions must be directed to your prescribing
                physician.
              </span>
            </div>
          </div>

          <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Configured Medication Schedules
            </h3>
            {reminders.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)] text-center py-4">
                No active reminder schedules found.
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {reminders.map((rem) => (
                  <div
                    key={rem.id}
                    className="p-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] space-y-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-[var(--text-primary)]">
                        {rem.instructions ||
                          `Prescription Item #${rem.prescription_item_id.slice(-6)}`}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/20 dark:bg-tealbrand-600/15 dark:text-teal-300 tabular-nums">
                        {rem.dose_quantity} {rem.dose_unit}
                      </span>
                    </div>
                    <p className="text-xs text-[var(--text-secondary)] flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                      <span>
                        Times:{' '}
                        {rem.reminder_times?.join(', ') || rem.schedule_cron || 'Daily at 08:00'}
                      </span>
                    </p>
                    <div className="pt-2.5 border-t border-[var(--border-subtle)] flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleQuickDoseLog(rem.prescription_item_id, rem.id, 'TAKEN')}
                        className="flex-1 min-h-[44px] px-3 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5"
                      >
                        <Check className="w-4 h-4" aria-hidden="true" />
                        <span>Taken</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          handleQuickDoseLog(rem.prescription_item_id, rem.id, 'SKIPPED')
                        }
                        className="min-h-[44px] px-3.5 bg-[var(--status-warning-bg)] hover:opacity-90 text-[var(--status-warning)] border border-amber-500/30 rounded-lg text-xs font-semibold"
                      >
                        Skip
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          handleQuickDoseLog(rem.prescription_item_id, rem.id, 'MISSED')
                        }
                        className="min-h-[44px] px-3.5 bg-[var(--status-critical-bg)] hover:opacity-90 text-[var(--status-critical)] border border-rose-500/30 rounded-lg text-xs font-semibold"
                      >
                        Missed
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Recent Dose History
            </h3>
            {doseLogs.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)] text-center py-4">
                No dose logs recorded yet.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="bg-[var(--bg-canvas)] text-[var(--text-secondary)] border-b border-[var(--border-subtle)]">
                    <tr>
                      <th className="p-3 font-semibold">Prescription Ref</th>
                      <th className="p-3 font-semibold">Status / Action</th>
                      <th className="p-3 font-semibold">Attribution</th>
                      <th className="p-3 font-semibold">Logged Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {doseLogs.map((log) => (
                      <tr key={log.id} className="hover:bg-[var(--bg-subtle)]/40">
                        <td className="p-3 font-mono font-medium text-[var(--text-primary)]">
                          #{log.prescription_item_id.slice(-8)}
                        </td>
                        <td className="p-3">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                              log.status === 'TAKEN' || log.action === 'TAKEN'
                                ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                                : log.status === 'SKIPPED' || log.action === 'SKIPPED'
                                  ? 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                                  : 'bg-[var(--status-critical-bg)] text-[var(--status-critical)]'
                            }`}
                          >
                            {log.action || log.status}
                          </span>
                        </td>
                        <td className="p-3 text-[var(--text-secondary)] font-medium">
                          {log.attribution_source || 'PATIENT_CONFIRMED'}
                        </td>
                        <td className="p-3 text-[var(--text-muted)] tabular-nums">
                          {new Date(log.logged_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* 8. Tab 5: Recovery Check-In (Post-Discharge Survey) */}
      {activeTab === 'recovery' && (
        <div className="space-y-6">
          <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
            <h2 className="text-base font-semibold text-[var(--text-primary)]">
              Post-Discharge Recovery Survey
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Submit daily recovery symptom evaluations. Scores &gt;= 8.0 represent an unvalidated
              escalation heuristic triggering emergency triage review.
            </p>

            {emergencyTriggeredWarning && (
              <div
                role="alert"
                className="p-4 rounded-xl bg-rose-600 text-white space-y-2 shadow-md"
              >
                <div className="flex items-center gap-2">
                  <AlertOctagon className="w-5 h-5 text-white" aria-hidden="true" />
                  <span className="font-semibold text-sm">Emergency Alert Triggered</span>
                </div>
                <p className="text-xs leading-relaxed">
                  A high symptom distress score or red flag keyword was detected. If you are
                  experiencing chest pain, difficulty breathing, or severe pain, please call your
                  local emergency services or hospital ED hotline immediately.
                </p>
              </div>
            )}

            {recoveryAssignments.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)] text-center py-6">
                No active recovery questionnaire assigned at this time.
              </p>
            ) : (
              <div className="space-y-4">
                {recoveryAssignments.map((asgn) => (
                  <div
                    key={asgn.id}
                    className="p-5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                  >
                    <div>
                      <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                        {asgn.template_title || 'Post-Discharge Clinical Questionnaire'}
                      </h3>
                      <p className="text-xs text-[var(--text-muted)] mt-0.5 tabular-nums">
                        Assigned: {new Date(asgn.created_at).toLocaleDateString()} • Next Due:{' '}
                        {asgn.next_due_at ? new Date(asgn.next_due_at).toLocaleDateString() : 'Today'}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setSelectedAssignment(asgn)}
                      className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold transition-colors shrink-0"
                    >
                      Start Check-In
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Recovery Check-in Modal */}
          {selectedAssignment && (
            <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-[2px] flex items-center justify-center p-4">
              <div
                role="dialog"
                aria-modal="true"
                aria-labelledby="recovery-modal-title"
                className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] max-w-xl w-full p-6 md:p-8 space-y-5 shadow-2xl max-h-[90vh] overflow-y-auto"
              >
                <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
                  <div>
                    <h3
                      id="recovery-modal-title"
                      className="text-base font-semibold text-[var(--text-primary)]"
                    >
                      Recovery Symptom Survey
                    </h3>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                      {selectedAssignment.template_title || 'Post-Discharge Check-In'}
                    </p>
                  </div>
                  <button
                    type="button"
                    aria-label="Close recovery survey"
                    onClick={() => {
                      setSelectedAssignment(null);
                      setRecoveryResult(null);
                    }}
                    className="p-2 rounded-lg hover:bg-[var(--bg-subtle)] text-[var(--text-muted)]"
                  >
                    <X className="w-5 h-5" aria-hidden="true" />
                  </button>
                </div>

                {recoveryResult ? (
                  <div className="space-y-4">
                    <div
                      className={`p-5 rounded-xl border ${
                        recoveryResult.emergency_triggered
                          ? 'bg-[var(--status-critical-bg)] border-rose-500/30'
                          : 'bg-[var(--status-success-bg)] border-emerald-500/30'
                      }`}
                    >
                      <h4 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-2">
                        <CheckCircle2 className="w-5 h-5" aria-hidden="true" />
                        <span>Check-in Submitted Successfully</span>
                      </h4>
                      <p className="text-xs mt-2 text-[var(--text-secondary)]">
                        Triage Outcome:{' '}
                        <strong className="text-[var(--text-primary)]">
                          {recoveryResult.triage_outcome || 'GREEN_RECOVERING'}
                        </strong>
                      </p>
                      {recoveryResult.emergency_triggered && (
                        <p className="text-xs text-[var(--status-critical)] font-semibold mt-2">
                          Emergency triage review has been alerted.
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedAssignment(null);
                        setRecoveryResult(null);
                      }}
                      className="w-full min-h-[44px] py-2.5 bg-navy-900 hover:bg-navy-800 text-white rounded-lg text-xs font-semibold"
                    >
                      Close
                    </button>
                  </div>
                ) : (
                  <form onSubmit={handleSubmitRecovery} className="space-y-4">
                    <div>
                      <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-primary)] mb-1.5">
                        <label htmlFor="recovery-distress-range">
                          Self-Reported Symptom Distress Score
                        </label>
                        <span className="text-tealbrand-600 tabular-nums">
                          {symptomSeverityScore.toFixed(1)} / 10.0
                        </span>
                      </div>
                      <input
                        id="recovery-distress-range"
                        type="range"
                        min="0.0"
                        max="10.0"
                        step="0.5"
                        value={symptomSeverityScore}
                        onChange={(e) => setSymptomSeverityScore(parseFloat(e.target.value))}
                        className="w-full accent-tealbrand-600"
                      />
                      <span className="text-[11px] text-[var(--text-muted)]">
                        Score strictly on [0.0 - 10.0] scale. Scores &gt;= 8.0 represent an
                        unvalidated escalation heuristic triggering clinical review.
                      </span>
                    </div>

                    <div className="space-y-3">
                      <div>
                        <label
                          htmlFor="recovery-pain-level"
                          className="text-xs font-semibold text-[var(--text-primary)] block mb-1.5"
                        >
                          Pain Level
                        </label>
                        <select
                          id="recovery-pain-level"
                          value={recoveryAnswers.pain_level}
                          onChange={(e) =>
                            setRecoveryAnswers({ ...recoveryAnswers, pain_level: e.target.value })
                          }
                          className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                        >
                          <option value="NONE">None</option>
                          <option value="MILD">Mild (Managed with medication)</option>
                          <option value="MODERATE">Moderate</option>
                          <option value="SEVERE">Severe (Uncontrolled)</option>
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor="recovery-mobility"
                          className="text-xs font-semibold text-[var(--text-primary)] block mb-1.5"
                        >
                          Mobility & Walking
                        </label>
                        <select
                          id="recovery-mobility"
                          value={recoveryAnswers.mobility_status}
                          onChange={(e) =>
                            setRecoveryAnswers({
                              ...recoveryAnswers,
                              mobility_status: e.target.value,
                            })
                          }
                          className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                        >
                          <option value="INDEPENDENT">Independent walking</option>
                          <option value="WALKING_WITH_ASSISTANCE">Walking with assistance</option>
                          <option value="BEDREST">Mostly bedrest</option>
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor="recovery-notes"
                          className="text-xs font-semibold text-[var(--text-primary)] block mb-1.5"
                        >
                          Free-text recovery notes or symptoms:
                        </label>
                        <textarea
                          id="recovery-notes"
                          rows={3}
                          value={recoveryNotes}
                          onChange={(e) => setRecoveryNotes(e.target.value)}
                          placeholder="Describe any unusual symptoms, wound appearance, or questions..."
                          className="w-full text-xs p-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                        />
                      </div>
                    </div>

                    <div className="flex items-center justify-end gap-3 pt-3 border-t border-[var(--border-subtle)]">
                      <button
                        type="button"
                        onClick={() => setSelectedAssignment(null)}
                        className="min-h-[44px] px-4 py-2 border border-[var(--border-subtle)] rounded-lg text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={isSubmittingRecovery}
                        className="min-h-[44px] px-5 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold shadow-xs"
                      >
                        {isSubmittingRecovery ? 'Submitting...' : 'Submit Check-In'}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 9. Tab 6: Questions & Tickets (Service Recovery) */}
      {activeTab === 'tickets' && (
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)]">
            <div>
              <h2 className="text-base font-semibold text-[var(--text-primary)]">
                Questions & Service Recovery
              </h2>
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                Send clinical clarification questions or care concerns directly to the hospital
                navigator team.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowTicketModal(true)}
              className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 shadow-xs shrink-0"
            >
              <HelpCircle className="w-4 h-4" aria-hidden="true" />
              <span>Ask New Question</span>
            </button>
          </div>

          {tickets.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] py-8 text-center bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)]">
              No questions or service tickets submitted yet.
            </p>
          ) : (
            <div className="space-y-3">
              {tickets.map((t) => (
                <div
                  key={t.id}
                  className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-5 shadow-[var(--shadow-card)] space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[var(--text-primary)]">
                      Category: {t.category} • Ref #{t.id.slice(-6)}
                    </span>
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                        t.status === 'CLOSED'
                          ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                          : t.status === 'INVESTIGATING'
                            ? 'bg-[var(--status-info-bg)] text-[var(--status-info)]'
                            : 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                      }`}
                    >
                      {t.status}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {t.description}
                  </p>
                  {t.resolution_summary && (
                    <div className="p-3 bg-[var(--status-success-bg)] border border-emerald-500/25 rounded-lg text-xs text-[var(--text-primary)] mt-2">
                      <span className="font-semibold">Staff Resolution:</span>{' '}
                      {t.resolution_summary}
                    </div>
                  )}
                  <p className="text-[11px] text-[var(--text-muted)] tabular-nums">
                    Submitted: {new Date(t.created_at).toLocaleString()} • SLA Target:{' '}
                    {t.sla_hours || 24} hours
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 10. Tab 7: Caregivers & Family Delegation */}
      {activeTab === 'caregivers' && (
        <div className="space-y-6">
          {caregiverActionMsg && (
            <div
              role="status"
              className={`p-4 rounded-xl border text-xs flex items-center justify-between ${
                caregiverActionMsg.type === 'success'
                  ? 'bg-[var(--status-success-bg)] border-emerald-500/30 text-[var(--text-primary)]'
                  : 'bg-[var(--status-critical-bg)] border-rose-500/30 text-[var(--text-primary)]'
              }`}
            >
              <div className="flex items-center gap-2">
                {caregiverActionMsg.type === 'success' ? (
                  <CheckCircle2
                    className="w-4 h-4 text-[var(--status-success)] shrink-0"
                    aria-hidden="true"
                  />
                ) : (
                  <AlertTriangle
                    className="w-4 h-4 text-[var(--status-critical)] shrink-0"
                    aria-hidden="true"
                  />
                )}
                <span>{caregiverActionMsg.text}</span>
              </div>
              <button
                type="button"
                onClick={() => setCaregiverActionMsg(null)}
                className="text-xs font-semibold underline ml-4 hover:opacity-75"
              >
                Dismiss
              </button>
            </div>
          )}

          <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-5 shadow-[var(--shadow-card)] flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-tealbrand-600" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                  Family & Caregiver Access Delegation
                </h3>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold uppercase tracking-wider ${
                    caregiverConsentActive
                      ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                      : 'bg-[var(--status-critical-bg)] text-[var(--status-critical)]'
                  }`}
                >
                  {caregiverConsentActive ? 'Consent Active' : 'Consent Revoked (Fail-Closed)'}
                </span>
              </div>
              <p className="text-xs text-[var(--text-secondary)] max-w-2xl leading-relaxed">
                Delegating access allows authorized family members to assist in care coordination.
                Caregivers cannot alter medical orders, prescribe medications, or modify your
                clinical consent without verified legal authority.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3 shrink-0">
              <button
                type="button"
                onClick={handleToggleGlobalCaregiverConsent}
                className={`min-h-[44px] px-4 py-2 rounded-lg text-xs font-semibold transition-colors border ${
                  caregiverConsentActive
                    ? 'border-rose-500/30 bg-[var(--status-critical-bg)] text-[var(--status-critical)] hover:opacity-90'
                    : 'border-emerald-500/30 bg-[var(--status-success-bg)] text-[var(--status-success)] hover:opacity-90'
                }`}
              >
                {caregiverConsentActive ? 'Suspend Global Access' : 'Reactivate Global Access'}
              </button>
              <button
                type="button"
                onClick={() => setShowInviteModal(true)}
                disabled={!caregiverConsentActive}
                className={`min-h-[44px] px-4 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 shadow-xs transition-colors ${
                  caregiverConsentActive
                    ? 'bg-tealbrand-600 hover:bg-tealbrand-700 text-white'
                    : 'bg-[var(--bg-subtle)] text-[var(--text-muted)] cursor-not-allowed'
                }`}
              >
                <UserPlus className="w-4 h-4" aria-hidden="true" />
                <span>Invite Caregiver</span>
              </button>
            </div>
          </div>

          <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] overflow-hidden">
            <div className="p-5 border-b border-[var(--border-subtle)] flex items-center justify-between">
              <div>
                <h4 className="text-sm font-semibold text-[var(--text-primary)]">
                  Authorized Delegates ({caregivers.length})
                </h4>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                  Individuals authorized to view instructions, track medications, or review
                  appointments.
                </p>
              </div>
            </div>

            {caregivers.length === 0 ? (
              <div className="py-12 px-4 text-center">
                <Users
                  className="w-10 h-10 text-[var(--text-muted)] mx-auto mb-2"
                  aria-hidden="true"
                />
                <p className="text-xs text-[var(--text-secondary)] font-medium">
                  No caregivers currently authorized.
                </p>
                <p className="text-[11px] text-[var(--text-muted)] mt-1 max-w-sm mx-auto">
                  Click "Invite Caregiver" above to grant access to a spouse, family member, or care
                  advocate.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[var(--bg-canvas)] text-[var(--text-secondary)] font-semibold border-b border-[var(--border-subtle)]">
                    <tr>
                      <th className="py-3 px-4">Caregiver Name</th>
                      <th className="py-3 px-4">Relationship</th>
                      <th className="py-3 px-4">Permissions Scope</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4">Expires</th>
                      <th className="py-3 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {caregivers.map((cg) => {
                      const isExpired = cg.expires_at ? new Date(cg.expires_at) < new Date() : false;
                      return (
                        <tr key={cg.id} className="hover:bg-[var(--bg-subtle)]/40 transition-colors">
                          <td className="py-3.5 px-4 font-medium text-[var(--text-primary)]">
                            <div>{cg.caregiver_name}</div>
                            <div className="text-[11px] text-[var(--text-muted)] font-normal">
                              {cg.caregiver_email}
                            </div>
                          </td>
                          <td className="py-3.5 px-4 text-[var(--text-secondary)] capitalize font-medium">
                            {cg.relationship_type.toLowerCase().replace('_', ' ')}
                          </td>
                          <td className="py-3.5 px-4">
                            <span
                              className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                                cg.permissions === 'FULL_CARE_DELEGATE'
                                  ? 'bg-tealbrand-50 text-tealbrand-700 dark:bg-tealbrand-600/15 dark:text-teal-300'
                                  : cg.permissions === 'VIEW_TIMELINE'
                                    ? 'bg-[var(--status-info-bg)] text-[var(--status-info)]'
                                    : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                              }`}
                            >
                              {cg.permissions.replace(/_/g, ' ')}
                            </span>
                          </td>
                          <td className="py-3.5 px-4">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                                cg.is_active && !isExpired
                                  ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                                  : 'bg-[var(--status-critical-bg)] text-[var(--status-critical)]'
                              }`}
                            >
                              {cg.is_active && !isExpired
                                ? 'Active'
                                : isExpired
                                  ? 'Expired'
                                  : 'Revoked'}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 text-[var(--text-muted)] tabular-nums">
                            {cg.expires_at
                              ? new Date(cg.expires_at).toLocaleDateString()
                              : 'Ongoing'}
                          </td>
                          <td className="py-3.5 px-4 text-right">
                            {cg.is_active && (
                              <button
                                type="button"
                                onClick={() =>
                                  handleRevokeCaregiver(cg.caregiver_user_id, cg.caregiver_name)
                                }
                                className="min-h-[36px] px-3 py-1 text-[11px] font-semibold text-[var(--status-critical)] hover:bg-[var(--status-critical-bg)] rounded-lg transition-colors inline-flex items-center gap-1"
                              >
                                <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                                <span>Revoke</span>
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Caregiver Invite Modal */}
      {showInviteModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-[2px] flex items-center justify-center p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="invite-caregiver-title"
            className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] max-w-lg w-full p-6 md:p-8 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
              <div className="flex items-center gap-2">
                <UserPlus className="w-5 h-5 text-tealbrand-600" aria-hidden="true" />
                <h3
                  id="invite-caregiver-title"
                  className="text-base font-semibold text-[var(--text-primary)]"
                >
                  Authorize Caregiver Access
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close invite caregiver dialog"
                onClick={() => setShowInviteModal(false)}
                className="p-2 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={handleInviteCaregiverSubmit} className="space-y-3.5">
              <div>
                <label
                  htmlFor="cg-full-name"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Full Legal Name
                </label>
                <input
                  id="cg-full-name"
                  type="text"
                  required
                  value={inviteForm.full_name}
                  onChange={(e) => setInviteForm({ ...inviteForm, full_name: e.target.value })}
                  placeholder="e.g. Eleanor Vance"
                  className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
                />
              </div>

              <div>
                <label
                  htmlFor="cg-email"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Email Address
                </label>
                <input
                  id="cg-email"
                  type="email"
                  required
                  value={inviteForm.email}
                  onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })}
                  placeholder="caregiver@example.com"
                  className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="cg-rel"
                    className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                  >
                    Relationship
                  </label>
                  <select
                    id="cg-rel"
                    value={inviteForm.relationship_type}
                    onChange={(e) =>
                      setInviteForm({ ...inviteForm, relationship_type: e.target.value })
                    }
                    className="w-full h-10 text-xs px-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                  >
                    <option value="SPOUSE">Spouse / Partner</option>
                    <option value="PARENT">Parent</option>
                    <option value="ADULT_CHILD">Adult Child</option>
                    <option value="SIBLING">Sibling</option>
                    <option value="FAMILY_MEMBER">Other Family Member</option>
                    <option value="ADVOCATE">Patient Advocate</option>
                    <option value="LEGAL_GUARDIAN">Legal Guardian</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="cg-perm"
                    className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                  >
                    Permissions Scope
                  </label>
                  <select
                    id="cg-perm"
                    value={inviteForm.permissions}
                    onChange={(e) =>
                      setInviteForm({ ...inviteForm, permissions: e.target.value as any })
                    }
                    className="w-full h-10 text-xs px-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                  >
                    <option value="FULL_CARE_DELEGATE">Full Care Delegate</option>
                    <option value="VIEW_TIMELINE">View Timeline Only</option>
                    <option value="APPOINTMENTS_ONLY">Appointments Only</option>
                  </select>
                </div>
              </div>

              <div>
                <label
                  htmlFor="cg-expires"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Access Expiration Date{' '}
                  <span className="font-normal text-[var(--text-muted)]">(Optional)</span>
                </label>
                <input
                  id="cg-expires"
                  type="date"
                  value={inviteForm.expires_at ? inviteForm.expires_at.slice(0, 10) : ''}
                  onChange={(e) =>
                    setInviteForm({
                      ...inviteForm,
                      expires_at: e.target.value ? new Date(e.target.value).toISOString() : '',
                    })
                  }
                  className="w-full h-10 text-xs px-3 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                />
              </div>

              <div>
                <label
                  htmlFor="cg-notes"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Delegation Notes{' '}
                  <span className="font-normal text-[var(--text-muted)]">(Optional)</span>
                </label>
                <textarea
                  id="cg-notes"
                  rows={2}
                  value={inviteForm.notes || ''}
                  onChange={(e) => setInviteForm({ ...inviteForm, notes: e.target.value })}
                  placeholder="Notes for nursing team regarding this authorization..."
                  className="w-full text-xs p-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                />
              </div>

              <div className="p-3 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] rounded-lg text-[11px] text-[var(--text-secondary)] leading-normal">
                Caregivers receive their own authenticated login credentials and can view your care
                instructions and log medication assistance. They cannot alter prescriptions or
                consent records.
              </div>

              <div className="flex items-center justify-end gap-3 pt-3 border-t border-[var(--border-subtle)]">
                <button
                  type="button"
                  onClick={() => setShowInviteModal(false)}
                  className="min-h-[44px] px-4 py-2 border border-[var(--border-subtle)] rounded-lg text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isInvitingCaregiver}
                  className="min-h-[44px] px-5 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold shadow-xs"
                >
                  {isInvitingCaregiver ? 'Inviting...' : 'Authorize Caregiver'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Service Ticket Modal */}
      {showTicketModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-[2px] flex items-center justify-center p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="patient-ticket-modal-title"
            className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] max-w-lg w-full p-6 md:p-8 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
              <h3
                id="patient-ticket-modal-title"
                className="text-base font-semibold text-[var(--text-primary)]"
              >
                Ask Your Healthcare Team
              </h3>
              <button
                type="button"
                aria-label="Close question dialog"
                onClick={() => setShowTicketModal(false)}
                className="p-2 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>
            <form onSubmit={handleCreateTicket} className="space-y-3.5">
              <div>
                <label
                  htmlFor="patient-ticket-category"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Question Category
                </label>
                <select
                  id="patient-ticket-category"
                  value={ticketCategory}
                  onChange={(e) => setTicketCategory(e.target.value)}
                  className="w-full h-10 text-xs px-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                >
                  <option value="MEDICATION">Medication Clarification</option>
                  <option value="WOUND_CARE">Wound Care & Dressing</option>
                  <option value="NUTRITION">Diet & Nutrition</option>
                  <option value="ACTIVITY">Physical Activity & Restrictions</option>
                  <option value="FOLLOW_UP">Follow-up Appointment</option>
                  <option value="OTHER">General Question / Other</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="patient-ticket-description"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Your Question or Concern
                </label>
                <textarea
                  id="patient-ticket-description"
                  rows={4}
                  required
                  value={ticketDescription}
                  onChange={(e) => setTicketDescription(e.target.value)}
                  placeholder="Type your question clearly so the nursing navigator can assist..."
                  className="w-full text-xs p-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                />
              </div>

              <div className="flex items-center justify-end gap-3 pt-3 border-t border-[var(--border-subtle)]">
                <button
                  type="button"
                  onClick={() => setShowTicketModal(false)}
                  className="min-h-[44px] px-4 py-2 border border-[var(--border-subtle)] rounded-lg text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSubmittingTicket}
                  className="min-h-[44px] px-5 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold"
                >
                  {isSubmittingTicket ? 'Submitting...' : 'Send to Care Team'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
