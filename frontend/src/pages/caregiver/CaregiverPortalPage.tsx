import React, { useCallback, useEffect, useState } from 'react';
import {
  Users,
  ShieldCheck,
  ShieldAlert,
  PhoneCall,
  Calendar,
  AlertTriangle,
  FileText,
  Pill,
  MessageSquare,
  CheckCircle2,
  ChevronRight,
  X,
  AlertOctagon,
  Lock,
  HeartPulse,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { careCompanionApi, patientJourneyApi } from '../../services/api';
import {
  AssignedPatient,
  CaregiverPatientSummary,
  MedicationReminderSchedule,
} from '../../types';

export const CaregiverPortalPage: React.FC = () => {
  const { user } = useAuth();

  // Dependents roster state
  const [assignedPatients, setAssignedPatients] = useState<AssignedPatient[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState<string | null>(null);
  const [summary, setSummary] = useState<CaregiverPatientSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Active navigation tab
  const [activeTab, setActiveTab] = useState<
    'overview' | 'instructions' | 'medications' | 'appointments' | 'questions' | 'scope'
  >('overview');

  // Emergency guidance language state
  const [emergencyLang, setEmergencyLang] = useState<string>('en');

  // Medication Dose Logging Modal state
  const [showDoseModal, setShowDoseModal] = useState(false);
  const [selectedSchedule, setSelectedSchedule] = useState<MedicationReminderSchedule | null>(null);
  const [doseAction, setDoseAction] = useState<'TAKEN' | 'MISSED' | 'SKIPPED'>('TAKEN');
  const [doseReason, setDoseReason] = useState<string>('');
  const [isLoggingDose, setIsLoggingDose] = useState(false);
  const [doseLogStatus, setDoseLogStatus] = useState<{
    type: 'success' | 'error';
    text: string;
  } | null>(null);

  // Service ticket creation state
  const [showTicketModal, setShowTicketModal] = useState(false);
  const [ticketCategory, setTicketCategory] = useState('MEDICATION');
  const [ticketDescription, setTicketDescription] = useState('');
  const [isSubmittingTicket, setIsSubmittingTicket] = useState(false);
  const [ticketSuccessMsg, setTicketSuccessMsg] = useState<string | null>(null);

  const loadPatientSummary = useCallback(
    async (patientId: string, fallbackList?: AssignedPatient[]) => {
      try {
        const data = await careCompanionApi.getCaregiverPatientSummary(patientId);
        setSummary(data);
      } catch (err: any) {
        console.error('Failed to load caregiver patient summary', err);
        const p = (fallbackList || []).find((x) => x.patient_id === patientId);
        setSummary({
          patient_id: patientId,
          patient_name: p?.patient_name || 'Assigned Dependent',
          mrn: p?.mrn || 'N/A',
          relationship_type: p?.relationship_type || 'DEPENDENT',
          permissions: p?.permissions || 'APPOINTMENTS_ONLY',
          is_active: false,
          consent_active: false,
          is_expired: false,
          instructions: [],
          reminders: [],
          upcoming_appointments: [],
          emergency_guidance: {
            id: 'fallback-emergency',
            organization_id: 'org-fallback',
            jurisdiction_code: 'UNCONFIGURED',
            primary_emergency_number: null,
            ambulance_dispatch_number: null,
            hospital_ed_hotline: null,
            er_routing_path: 'EMERGENCY_SERVICES',
            localized_emergency_banners_json: {
              en: 'In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services.',
              es: 'En caso de emergencia médica, busque atención médica urgente de inmediato o comuníquese con los servicios de emergencia locales.',
              hi: 'चिकित्सीय आपात स्थिति में, तुरंत आपातकालीन चिकित्सा सहायता लें या अपनी स्थानीय आपातकालीन सेवाओं से संपर्क करें।',
            },
            is_active: false,
          },
        });
        setErrorMessage(null);
      }
    },
    []
  );

  const loadAssignedPatients = useCallback(async () => {
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const patients = await careCompanionApi.getCaregiverPatients();
      setAssignedPatients(patients);
      if (patients.length > 0) {
        setSelectedPatientId(patients[0].patient_id);
        await loadPatientSummary(patients[0].patient_id, patients);
      } else {
        setErrorMessage(
          'No active patient delegations found. If you are an authorized caregiver, the patient must invite you from their portal.'
        );
      }
    } catch (err: any) {
      console.error('Failed to load caregiver patients', err);
      setErrorMessage(
        err.response?.data?.detail ||
          'Failed to retrieve assigned patients. Please verify caregiver authorization.'
      );
    } finally {
      setIsLoading(false);
    }
  }, [loadPatientSummary]);

  useEffect(() => {
    if (user) {
      void loadAssignedPatients();
    }
  }, [user, loadAssignedPatients]);

  const handleSelectPatient = async (patientId: string) => {
    setSelectedPatientId(patientId);
    setDoseLogStatus(null);
    await loadPatientSummary(patientId);
  };

  const handleDoseSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPatientId || !selectedSchedule) return;
    setIsLoggingDose(true);
    setDoseLogStatus(null);
    try {
      await careCompanionApi.recordMedicationDose(selectedPatientId, {
        prescription_item_id: selectedSchedule.prescription_item_id,
        schedule_id: selectedSchedule.id,
        action: doseAction,
        action_reason: doseReason
          ? `[Caregiver Assisted]: ${doseReason}`
          : `[Caregiver Assisted]: Dose reported as ${doseAction}`,
        scheduled_dose_time: new Date().toISOString(),
      });
      setDoseLogStatus({
        type: 'success',
        text: `Medication assistance recorded as ${doseAction} with explicit CAREGIVER_REPORTED attribution.`,
      });
      setShowDoseModal(false);
      setSelectedSchedule(null);
      setDoseReason('');
      await loadPatientSummary(selectedPatientId);
    } catch (err: any) {
      setDoseLogStatus({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to record medication assistance.',
      });
    } finally {
      setIsLoggingDose(false);
    }
  };

  const handleTicketSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPatientId) return;
    setIsSubmittingTicket(true);
    setTicketSuccessMsg(null);
    try {
      await patientJourneyApi.createTicket(selectedPatientId, {
        category: ticketCategory,
        description: `[Caregiver Submitted by ${
          user?.full_name ||
          `${user?.first_name || ''} ${user?.last_name || ''}`.trim() ||
          'Caregiver'
        }]: ${ticketDescription}`,
      });
      setTicketSuccessMsg(
        'Question submitted to patient nursing navigator team with caregiver attribution.'
      );
      setShowTicketModal(false);
      setTicketDescription('');
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to submit question.');
    } finally {
      setIsSubmittingTicket(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="text-center space-y-2">
          <div className="w-8 h-8 border-2 border-tealbrand-600 border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-xs text-[var(--text-secondary)] font-medium">
            Loading Caregiver Workspace...
          </p>
        </div>
      </div>
    );
  }

  const selectedPatient = assignedPatients.find((p) => p.patient_id === selectedPatientId);
  const isFailClosedBlocked = summary
    ? !summary.consent_active || summary.is_active === false || Boolean((summary as any).is_expired)
    : false;
  const isAppointmentsOnly = summary ? summary.permissions === 'APPOINTMENTS_ONLY' : false;
  const emergencyProf = summary?.emergency_guidance || (summary as any)?.emergency_profile;

  const caregiverTabs = [
    { id: 'overview', label: 'Overview', icon: HeartPulse },
    { id: 'instructions', label: `Care Instructions (${summary?.instructions.length ?? 0})`, icon: FileText },
    { id: 'medications', label: `Medication Assistance (${summary?.reminders.length ?? 0})`, icon: Pill },
    { id: 'appointments', label: `Visits (${summary?.upcoming_appointments.length ?? 0})`, icon: Calendar },
    { id: 'questions', label: 'Ask Care Team', icon: MessageSquare },
    { id: 'scope', label: 'Delegation Scope', icon: ShieldCheck },
  ] as const;

  return (
    <div className="max-w-7xl mx-auto space-y-6 pb-12">
      {/* 1. Header & Caregiver Identity Bar */}
      <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 md:p-8 shadow-[var(--shadow-card)] flex flex-col md:flex-row md:items-center justify-between gap-6">
        <div className="flex items-start gap-3">
          <div className="w-11 h-11 rounded-xl bg-tealbrand-50 dark:bg-tealbrand-600/15 text-tealbrand-600 dark:text-teal-300 flex items-center justify-center shrink-0 border border-tealbrand-600/20">
            <Users className="w-5 h-5" aria-hidden="true" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl md:text-[28px] font-semibold text-[var(--text-primary)] tracking-tight">
                Caregiver & Family Workspace
              </h1>
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold uppercase tracking-wider bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/25 dark:bg-tealbrand-600/15 dark:text-teal-300">
                Caregiver Role
              </span>
            </div>
            <p className="text-xs text-[var(--text-secondary)] mt-1">
              Authenticated as:{' '}
              <strong className="text-[var(--text-primary)]">
                {user?.full_name ||
                  `${user?.first_name || ''} ${user?.last_name || ''}`.trim() ||
                  user?.email}
              </strong>{' '}
              • Safe Delegated Care Access
            </p>
          </div>
        </div>

        {/* Global Security Scope Notice */}
        <div className="bg-[var(--bg-canvas)] rounded-xl border border-[var(--border-subtle)] p-4 text-xs text-[var(--text-secondary)] max-w-md leading-relaxed">
          <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)] mb-1">
            <ShieldCheck className="w-4 h-4 text-tealbrand-600 shrink-0" aria-hidden="true" />
            <span>Caregiver Legal Governance</span>
          </div>
          Access is strictly authorized by the patient. Caregivers cannot prescribe, alter clinical
          orders, or modify patient consent.
        </div>
      </div>

      {/* Error or Empty Roster State */}
      {errorMessage && assignedPatients.length === 0 && (
        <div className="bg-[var(--status-warning-bg)] rounded-xl border border-amber-500/30 p-8 text-center space-y-3">
          <ShieldAlert className="w-10 h-10 text-[var(--status-warning)] mx-auto" aria-hidden="true" />
          <h3 className="text-base font-semibold text-[var(--text-primary)]">
            No Active Delegations
          </h3>
          <p className="text-xs text-[var(--text-secondary)] max-w-lg mx-auto leading-relaxed">
            {errorMessage}
          </p>
        </div>
      )}

      {/* 2. Multi-Dependent Switcher */}
      {assignedPatients.length > 0 && (
        <div className="space-y-2.5">
          <div className="flex items-center justify-between px-1">
            <span className="text-xs font-semibold text-[var(--text-secondary)] uppercase tracking-wider">
              Assisting Dependent ({assignedPatients.length})
            </span>
            <span className="text-[11px] text-[var(--text-muted)]">
              Select relative to switch workspace view
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
            {assignedPatients.map((p) => {
              const isSelected = p.patient_id === selectedPatientId;
              return (
                <button
                  key={p.patient_id}
                  type="button"
                  onClick={() => handleSelectPatient(p.patient_id)}
                  className={`min-h-[48px] p-4 rounded-xl text-left border transition-all relative ${
                    isSelected
                      ? 'bg-tealbrand-50/70 dark:bg-tealbrand-600/15 border-tealbrand-600 shadow-xs ring-2 ring-tealbrand-600/20'
                      : 'bg-[var(--bg-surface)] border-[var(--border-subtle)] hover:border-[var(--border-strong)] hover:bg-[var(--bg-subtle)]/40'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold text-sm text-[var(--text-primary)] block truncate">
                      {p.patient_name ||
                        `${(p as any).first_name || ''} ${(p as any).last_name || ''}`.trim()}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase shrink-0 ${
                        p.permissions === 'FULL_CARE_DELEGATE'
                          ? 'bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/20 dark:bg-tealbrand-600/15 dark:text-teal-300'
                          : p.permissions === 'VIEW_TIMELINE'
                            ? 'bg-[var(--status-info-bg)] text-[var(--status-info)]'
                            : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                      }`}
                    >
                      {p.permissions.replace(/_/g, ' ')}
                    </span>
                  </div>

                  <p className="text-xs text-[var(--text-secondary)] mt-1 capitalize">
                    Relationship:{' '}
                    <strong className="text-[var(--text-primary)]">
                      {p.relationship_type.toLowerCase().replace('_', ' ')}
                    </strong>
                  </p>
                  {p.date_of_birth && (
                    <p className="text-[11px] text-[var(--text-muted)] mt-0.5 tabular-nums">
                      DoB: {p.date_of_birth}
                    </p>
                  )}

                  {isSelected && (
                    <div className="mt-2.5 pt-2 border-t border-tealbrand-600/20 flex items-center justify-between text-xs font-semibold text-tealbrand-700 dark:text-teal-300">
                      <span>Active Selection</span>
                      <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 3. Fail-Closed Security Banner */}
      {isFailClosedBlocked && (
        <div
          role="alert"
          className="bg-[var(--status-critical-bg)] border-2 border-rose-500/40 rounded-xl p-6 md:p-8 space-y-3"
        >
          <div className="flex items-center gap-3">
            <Lock className="w-6 h-6 text-[var(--status-critical)] shrink-0" aria-hidden="true" />
            <h3 className="text-base font-semibold text-[var(--text-primary)]">
              Access Restricted: Delegation Inactive or Consent Revoked (Fail-Closed)
            </h3>
          </div>
          <p className="text-xs text-[var(--text-secondary)] leading-relaxed max-w-3xl">
            You are authorized under MediVora Care Companion, but clinical records for{' '}
            <strong className="text-[var(--text-primary)]">{summary?.patient_name}</strong> are
            currently inaccessible because the patient has suspended caregiver access or the
            delegation period has expired.
          </p>
          <div className="p-3 bg-[var(--bg-surface)] rounded-lg text-xs text-[var(--text-secondary)] border border-rose-500/25">
            For patient privacy and HIPAA compliance, all clinical instructions, medication
            schedules, and journey records fail-closed automatically. If this is unexpected, please
            contact the patient to renew authorization.
          </div>
        </div>
      )}

      {/* 4. Main Workspace (Only when not blocked fail-closed) */}
      {!isFailClosedBlocked && summary && (
        <>
          {doseLogStatus && (
            <div
              role="status"
              className={`p-4 rounded-xl border text-xs flex items-center justify-between ${
                doseLogStatus.type === 'success'
                  ? 'bg-[var(--status-success-bg)] border-emerald-500/30 text-[var(--text-primary)]'
                  : 'bg-[var(--status-critical-bg)] border-rose-500/30 text-[var(--text-primary)]'
              }`}
            >
              <div className="flex items-center gap-2">
                {doseLogStatus.type === 'success' ? (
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
                <span>{doseLogStatus.text}</span>
              </div>
              <button
                type="button"
                onClick={() => setDoseLogStatus(null)}
                className="text-xs font-semibold underline ml-4 hover:opacity-75"
              >
                Dismiss
              </button>
            </div>
          )}

          {ticketSuccessMsg && (
            <div
              role="status"
              className="p-4 rounded-xl border border-emerald-500/30 bg-[var(--status-success-bg)] text-[var(--text-primary)] text-xs flex items-center justify-between"
            >
              <div className="flex items-center gap-2">
                <CheckCircle2
                  className="w-4 h-4 text-[var(--status-success)] shrink-0"
                  aria-hidden="true"
                />
                <span>{ticketSuccessMsg}</span>
              </div>
              <button
                type="button"
                onClick={() => setTicketSuccessMsg(null)}
                className="text-xs font-semibold underline"
              >
                Dismiss
              </button>
            </div>
          )}

          {/* Emergency Guidance Card */}
          {emergencyProf && (
            <section
              aria-label="Caregiver Emergency Protocol"
              className="bg-navy-900 border border-rose-500/40 rounded-xl p-6 text-white shadow-[var(--shadow-card)] space-y-3"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-lg bg-rose-600 flex items-center justify-center shrink-0">
                    <PhoneCall className="w-5 h-5 text-white" aria-hidden="true" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold tracking-tight text-white">
                      Caregiver Emergency Protocol
                    </h3>
                    <p className="text-xs text-slate-300">
                      Emergency directives for {summary.patient_name} • Jurisdiction:{' '}
                      {emergencyProf.jurisdiction_code}
                    </p>
                  </div>
                </div>

                {/* Language Switcher */}
                <div className="flex items-center gap-1 self-start sm:self-auto bg-white/10 p-1 rounded-lg">
                  {Object.keys(emergencyProf.localized_emergency_banners_json || { en: '' }).map(
                    (lang) => (
                      <button
                        key={lang}
                        type="button"
                        onClick={() => setEmergencyLang(lang)}
                        className={`min-h-[36px] px-3 py-1 rounded-md text-[11px] font-semibold uppercase transition-colors ${
                          emergencyLang === lang
                            ? 'bg-tealbrand-600 text-white'
                            : 'text-slate-300 hover:text-white'
                        }`}
                      >
                        {lang}
                      </button>
                    )
                  )}
                </div>
              </div>

              <div className="p-3.5 bg-white/10 rounded-lg text-xs font-medium leading-relaxed text-slate-100">
                {emergencyProf.localized_emergency_banners_json[emergencyLang] ||
                  emergencyProf.localized_emergency_banners_json['en'] ||
                  'If patient experiences acute shortness of breath, severe chest pain, or loss of consciousness, seek immediate emergency medical care.'}
              </div>

              <div className="flex flex-wrap items-center gap-3 pt-1 text-xs font-semibold">
                {emergencyProf.primary_emergency_number && (
                  <div className="flex items-center gap-1.5 bg-rose-600/30 border border-rose-400/40 px-3 py-1.5 rounded-lg">
                    <span>Emergency:</span>
                    <strong className="text-white tabular-nums">
                      {emergencyProf.primary_emergency_number}
                    </strong>
                  </div>
                )}
                {emergencyProf.hospital_ed_hotline && (
                  <div className="flex items-center gap-1.5 bg-white/10 border border-white/20 px-3 py-1.5 rounded-lg">
                    <span>Hospital ED Hotline:</span>
                    <strong className="text-white tabular-nums">
                      {emergencyProf.hospital_ed_hotline}
                    </strong>
                  </div>
                )}
                {emergencyProf.er_routing_path && (
                  <div className="flex items-center gap-1.5 bg-white/10 px-3 py-1.5 rounded-lg text-slate-200">
                    <span>Intake Route:</span>
                    <span>{emergencyProf.er_routing_path}</span>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* 5. Tabbed Navigation Bar */}
          <div
            role="tablist"
            aria-label="Caregiver workspace sections"
            className="flex items-center gap-1.5 overflow-x-auto pb-2 border-b border-[var(--border-subtle)]"
          >
            {caregiverTabs.map((tab) => {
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

          {/* Tab 1: Overview */}
          {activeTab === 'overview' && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex items-center gap-4">
                  <div className="w-11 h-11 rounded-lg bg-tealbrand-50 dark:bg-tealbrand-600/15 text-tealbrand-600 dark:text-teal-300 flex items-center justify-center shrink-0">
                    <FileText className="w-5 h-5" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-xs text-[var(--text-secondary)] font-medium">
                      Approved Instructions
                    </p>
                    <p className="text-2xl font-semibold text-[var(--text-primary)] mt-0.5 tabular-nums">
                      {summary.instructions.length}
                    </p>
                    <p className="text-[11px] text-[var(--status-success)] font-semibold mt-0.5">
                      Clinician Signed
                    </p>
                  </div>
                </div>

                <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex items-center gap-4">
                  <div className="w-11 h-11 rounded-lg bg-[var(--status-success-bg)] text-[var(--status-success)] flex items-center justify-center shrink-0">
                    <Pill className="w-5 h-5" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-xs text-[var(--text-secondary)] font-medium">
                      Medication Schedules
                    </p>
                    <p className="text-2xl font-semibold text-[var(--text-primary)] mt-0.5 tabular-nums">
                      {summary.reminders.length}
                    </p>
                    <p className="text-[11px] text-[var(--text-muted)] font-medium mt-0.5">
                      {isAppointmentsOnly ? 'Gated (Appointments Only)' : 'Assistance Enabled'}
                    </p>
                  </div>
                </div>

                <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex items-center gap-4">
                  <div className="w-11 h-11 rounded-lg bg-[var(--status-info-bg)] text-[var(--status-info)] flex items-center justify-center shrink-0">
                    <Calendar className="w-5 h-5" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-xs text-[var(--text-secondary)] font-medium">
                      Upcoming Visits
                    </p>
                    <p className="text-2xl font-semibold text-[var(--text-primary)] mt-0.5 tabular-nums">
                      {summary.upcoming_appointments.length}
                    </p>
                    <p className="text-[11px] text-[var(--status-info)] font-semibold mt-0.5">
                      Scheduled
                    </p>
                  </div>
                </div>
              </div>

              {summary.instructions.length > 0 && summary.instructions[0].warning_signs_json && (
                <div className="bg-[var(--status-warning-bg)] rounded-xl border border-amber-500/30 p-5 space-y-2.5">
                  <div className="flex items-center gap-2">
                    <AlertTriangle
                      className="w-4 h-4 text-[var(--status-warning)]"
                      aria-hidden="true"
                    />
                    <h4 className="text-xs font-semibold text-[var(--text-primary)] uppercase tracking-wider">
                      Red Flag Warning Signs to Watch For
                    </h4>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs text-[var(--text-secondary)]">
                    {Object.entries(summary.instructions[0].warning_signs_json).map(
                      ([k, v], idx) => (
                        <div
                          key={idx}
                          className="p-3 bg-[var(--bg-surface)] rounded-lg border border-amber-500/25"
                        >
                          <strong className="capitalize text-[var(--text-primary)]">
                            {k.replace('_', ' ')}:
                          </strong>{' '}
                          {String(v)}
                        </div>
                      )
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Tab 2: Instructions */}
          {activeTab === 'instructions' && (
            <div className="space-y-4">
              {summary.instructions.length === 0 ? (
                <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-8 text-center text-xs text-[var(--text-muted)]">
                  No discharge or post-visit instructions approved yet for this patient.
                </div>
              ) : (
                summary.instructions.map((instr) => (
                  <div
                    key={instr.id}
                    className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-sm text-[var(--text-primary)]">
                          Discharge Care Plan: {instr.title || 'Recovery Directives'}
                        </span>
                        <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[var(--status-success-bg)] text-[var(--status-success)]">
                          Version {instr.version_number} • {instr.status}
                        </span>
                      </div>
                      <span className="text-xs text-[var(--text-muted)] tabular-nums">
                        Approved:{' '}
                        {instr.created_at
                          ? new Date(instr.created_at).toLocaleDateString()
                          : 'Active'}
                      </span>
                    </div>

                    <p className="text-sm text-[var(--text-secondary)] leading-relaxed">
                      {instr.condition_summary_plain ||
                        instr.clinical_summary_plain ||
                        'Care management directives.'}
                    </p>

                    {instr.follow_up_summary && (
                      <div className="p-3.5 bg-tealbrand-50/70 dark:bg-tealbrand-600/10 border border-tealbrand-600/25 rounded-lg text-xs text-[var(--text-primary)]">
                        <strong>Follow-up Instructions:</strong> {instr.follow_up_summary}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          )}

          {/* Tab 3: Medication Assistance */}
          {activeTab === 'medications' && (
            <div className="space-y-6">
              {isAppointmentsOnly ? (
                <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-8 text-center space-y-2">
                  <Lock className="w-8 h-8 text-[var(--text-muted)] mx-auto" aria-hidden="true" />
                  <h4 className="text-sm font-semibold text-[var(--text-primary)]">
                    Medication Tracking Gated
                  </h4>
                  <p className="text-xs text-[var(--text-secondary)] max-w-md mx-auto leading-relaxed">
                    Your granted permission level is <strong>APPOINTMENTS_ONLY</strong>. Medication
                    tracking and dose assistance logging requires{' '}
                    <strong>FULL_CARE_DELEGATE</strong> permission from the patient.
                  </p>
                </div>
              ) : (
                <>
                  <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-5 shadow-[var(--shadow-card)] flex flex-col md:flex-row md:items-center justify-between gap-4">
                    <div>
                      <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                        Medication Assistance Administration
                      </h3>
                      <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                        Log doses administered or verified on behalf of the patient. Attribution is
                        recorded as <strong>CAREGIVER_REPORTED</strong>.
                      </p>
                    </div>
                    <div className="text-xs text-[var(--text-secondary)] bg-[var(--bg-canvas)] px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] shrink-0">
                      Non-impersonation: Logged under your identity
                    </div>
                  </div>

                  {summary.reminders.length === 0 ? (
                    <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-8 text-center text-xs text-[var(--text-muted)]">
                      No active medication schedules configured for this patient.
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {summary.reminders.map((rem) => (
                        <div
                          key={rem.id}
                          className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-5 shadow-[var(--shadow-card)] space-y-3"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-sm text-[var(--text-primary)] font-mono">
                              Item Ref: #{rem.prescription_item_id.slice(-6)}
                            </span>
                            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-tealbrand-50 text-tealbrand-700 dark:bg-tealbrand-600/15 dark:text-teal-300">
                              Active Schedule
                            </span>
                          </div>

                          <div className="space-y-1 text-xs text-[var(--text-secondary)]">
                            {rem.instructions && (
                              <p>
                                <strong className="text-[var(--text-primary)]">Directions:</strong>{' '}
                                {rem.instructions}
                              </p>
                            )}
                            {rem.reminder_times_json && (
                              <p>
                                <strong className="text-[var(--text-primary)]">
                                  Reminder Times:
                                </strong>{' '}
                                {rem.reminder_times_json.join(', ')}
                              </p>
                            )}
                          </div>

                          <div className="pt-2.5 border-t border-[var(--border-subtle)] flex items-center justify-between">
                            <span className="text-xs text-[var(--text-muted)]">
                              Assistance Action
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedSchedule(rem);
                                setShowDoseModal(true);
                              }}
                              className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold shadow-xs flex items-center gap-1.5"
                            >
                              <Pill className="w-3.5 h-3.5" aria-hidden="true" />
                              <span>Log Dose</span>
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {/* Tab 4: Appointments */}
          {activeTab === 'appointments' && (
            <div className="space-y-4">
              {summary.upcoming_appointments.length === 0 ? (
                <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-8 text-center text-xs text-[var(--text-muted)]">
                  No upcoming appointments scheduled for this patient.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {summary.upcoming_appointments.map((appt) => (
                    <div
                      key={appt.id}
                      className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-5 shadow-[var(--shadow-card)] space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-[var(--text-primary)]">
                          {appt.appointment_type || 'Consultation'}
                        </span>
                        <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[var(--status-info-bg)] text-[var(--status-info)]">
                          {appt.status}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] tabular-nums">
                        Date & Time:{' '}
                        <strong className="text-[var(--text-primary)]">
                          {new Date(appt.scheduled_start_time).toLocaleString()}
                        </strong>
                      </p>
                      {appt.provider_name && (
                        <p className="text-xs text-[var(--text-muted)]">
                          Attending Provider: {appt.provider_name}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Tab 5: Questions & Tickets */}
          {activeTab === 'questions' && (
            <div className="space-y-4">
              <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-5 shadow-[var(--shadow-card)] flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                    Ask the Care Team
                  </h3>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    Submit questions or clarification requests on behalf of {summary.patient_name}.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowTicketModal(true)}
                  className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 shadow-xs shrink-0"
                >
                  <MessageSquare className="w-4 h-4" aria-hidden="true" />
                  <span>Ask Question</span>
                </button>
              </div>

              <div className="p-4 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-secondary)] space-y-1">
                <p className="font-semibold text-[var(--text-primary)]">
                  Caregiver Communication SLA
                </p>
                <p>
                  Questions submitted here are reviewed by the hospital's nursing navigator team.
                  Messages are tagged with your caregiver user identity to maintain clear
                  attribution.
                </p>
              </div>
            </div>
          )}

          {/* Tab 6: Delegation Scope & Legal Boundaries */}
          {activeTab === 'scope' && (
            <div className="space-y-4">
              <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] p-6 shadow-[var(--shadow-card)] space-y-4">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="w-5 h-5 text-tealbrand-600" aria-hidden="true" />
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                    Caregiver Delegation & Legal Boundary Audit
                  </h3>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div className="p-4 rounded-xl bg-[var(--status-success-bg)] border border-emerald-500/25 space-y-2">
                    <h4 className="font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
                      <CheckCircle2
                        className="w-4 h-4 text-[var(--status-success)]"
                        aria-hidden="true"
                      />
                      <span>Authorized Capabilities</span>
                    </h4>
                    <ul className="list-disc list-inside space-y-1 text-[var(--text-secondary)]">
                      <li>View approved discharge and care instructions</li>
                      <li>Review upcoming appointment schedule and intake details</li>
                      <li>Log medication assistance (attributed as CAREGIVER_REPORTED)</li>
                      <li>Submit questions to the clinical navigation team</li>
                    </ul>
                  </div>

                  <div className="p-4 rounded-xl bg-[var(--status-critical-bg)] border border-rose-500/25 space-y-2">
                    <h4 className="font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
                      <AlertOctagon
                        className="w-4 h-4 text-[var(--status-critical)]"
                        aria-hidden="true"
                      />
                      <span>Strict Legal Boundaries</span>
                    </h4>
                    <ul className="list-disc list-inside space-y-1 text-[var(--text-secondary)]">
                      <li>CANNOT modify, add, or discontinue prescriptions</li>
                      <li>CANNOT change medication doses or clinical timing</li>
                      <li>CANNOT alter patient consent or legal delegation scope</li>
                      <li>CANNOT view internal staff SOAP notes or back-office tasks</li>
                    </ul>
                  </div>
                </div>

                <div className="p-3.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] rounded-lg text-xs text-[var(--text-muted)]">
                  Patient Delegation ID: {selectedPatient?.patient_id} • Scope Rank:{' '}
                  {summary.permissions} • Fail-Closed Enforcement Active
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {/* Medication Dose Logging Modal */}
      {showDoseModal && selectedSchedule && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-[2px] flex items-center justify-center p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="cg-dose-modal-title"
            className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] max-w-lg w-full p-6 md:p-8 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
              <div className="flex items-center gap-2">
                <Pill className="w-5 h-5 text-tealbrand-600" aria-hidden="true" />
                <h3
                  id="cg-dose-modal-title"
                  className="text-base font-semibold text-[var(--text-primary)]"
                >
                  Log Medication Assistance
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close dose logging dialog"
                onClick={() => setShowDoseModal(false)}
                className="p-2 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={handleDoseSubmit} className="space-y-4">
              <div className="p-3.5 bg-tealbrand-50 dark:bg-tealbrand-600/10 rounded-lg text-xs text-[var(--text-primary)] border border-tealbrand-600/25">
                Logging assistance for:{' '}
                <strong className="font-mono">
                  Ref #{selectedSchedule.prescription_item_id.slice(-6)}
                </strong>
                <div className="text-[11px] text-tealbrand-700 dark:text-teal-300 mt-1">
                  Attribution: <strong>CAREGIVER_REPORTED</strong> (
                  {user?.full_name ||
                    `${user?.first_name || ''} ${user?.last_name || ''}`.trim() ||
                    'Caregiver'}
                  )
                </div>
              </div>

              <div>
                <label
                  htmlFor="cg-dose-action"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Assistance Action
                </label>
                <select
                  id="cg-dose-action"
                  value={doseAction}
                  onChange={(e) => setDoseAction(e.target.value as any)}
                  className="w-full h-10 text-xs px-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                >
                  <option value="TAKEN">Assisted / Taken</option>
                  <option value="MISSED">Missed</option>
                  <option value="SKIPPED">Skipped</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="cg-dose-reason"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Notes / Observations (Optional)
                </label>
                <textarea
                  id="cg-dose-reason"
                  rows={3}
                  value={doseReason}
                  onChange={(e) => setDoseReason(e.target.value)}
                  placeholder="e.g. Administered with breakfast; patient tolerated well..."
                  className="w-full text-xs p-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                />
              </div>

              <div className="flex items-center justify-end gap-3 pt-3 border-t border-[var(--border-subtle)]">
                <button
                  type="button"
                  onClick={() => setShowDoseModal(false)}
                  className="min-h-[44px] px-4 py-2 border border-[var(--border-subtle)] rounded-lg text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isLoggingDose}
                  className="min-h-[44px] px-5 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold shadow-xs"
                >
                  {isLoggingDose ? 'Recording...' : 'Record Assistance'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Caregiver Service Ticket Modal */}
      {showTicketModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-[2px] flex items-center justify-center p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="cg-ticket-modal-title"
            className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] max-w-lg w-full p-6 md:p-8 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
              <div className="flex items-center gap-2">
                <MessageSquare className="w-5 h-5 text-tealbrand-600" aria-hidden="true" />
                <h3
                  id="cg-ticket-modal-title"
                  className="text-base font-semibold text-[var(--text-primary)]"
                >
                  Ask Clinical Navigator
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close navigator question dialog"
                onClick={() => setShowTicketModal(false)}
                className="p-2 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={handleTicketSubmit} className="space-y-3.5">
              <div>
                <label
                  htmlFor="cg-ticket-cat"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Question Topic
                </label>
                <select
                  id="cg-ticket-cat"
                  value={ticketCategory}
                  onChange={(e) => setTicketCategory(e.target.value)}
                  className="w-full h-10 text-xs px-2.5 border rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-subtle)]"
                >
                  <option value="MEDICATION">Medication Clarification</option>
                  <option value="WOUND_CARE">Wound Care & Dressing</option>
                  <option value="ACTIVITY">Physical Activity & Limitations</option>
                  <option value="FOLLOW_UP">Follow-up Appointment Logistics</option>
                  <option value="GENERAL">General Care Concern</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="cg-ticket-desc"
                  className="text-xs font-semibold text-[var(--text-primary)] block mb-1"
                >
                  Question on Behalf of Patient
                </label>
                <textarea
                  id="cg-ticket-desc"
                  rows={4}
                  required
                  value={ticketDescription}
                  onChange={(e) => setTicketDescription(e.target.value)}
                  placeholder="Describe your care question or observation clearly..."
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
                  className="min-h-[44px] px-5 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg text-xs font-semibold shadow-xs"
                >
                  {isSubmittingTicket ? 'Submitting...' : 'Send Question'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
