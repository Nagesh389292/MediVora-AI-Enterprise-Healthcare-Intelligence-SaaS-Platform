import React, { useState, useEffect } from 'react';
import {
  Compass,
  MessageSquare,
  AlertTriangle,
  FileText,
  DollarSign,
  ShieldCheck,
  CheckCircle2,
  Clock,
  Send,
  Sparkles,
  ChevronRight,
  User,
  PhoneCall,
  AlertOctagon,
  Download,
  Check,
  HelpCircle,
} from 'lucide-react';
import { patientJourneyApi, patientApi, predictiveIntelligenceApi } from '../../services/api';
import {
  PatientJourneyTimeline,
  PatientDischargeInstructionSummary,
  TreatmentCostEstimateSummary,
  PatientServiceTicketSummary,
  MedicalPassportSummary,
  PendingResultFollowUpSummary,
  CaregiverAuthorizationSummary,
  ConsentRecordSummary,
  Patient,
  CareGapItem,
} from '../../types';
import { useAuth } from '../../context/AuthContext';

export const PatientJourneyPage: React.FC = () => {
  const { user } = useAuth();
  const [patients, setPatients] = useState<Patient[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState<string>('');

  const [timeline, setTimeline] = useState<PatientJourneyTimeline | null>(null);
  const [dischargePlan, setDischargePlan] = useState<PatientDischargeInstructionSummary | null>(
    null
  );
  const [financials, setFinancials] = useState<TreatmentCostEstimateSummary[]>([]);
  const [tickets, setTickets] = useState<PatientServiceTicketSummary[]>([]);
  const [pendingGuardian, setPendingGuardian] = useState<PendingResultFollowUpSummary[]>([]);
  const [careGaps, setCareGaps] = useState<CareGapItem[]>([]);
  const [passport, setPassport] = useState<MedicalPassportSummary | null>(null);
  const [caregivers, setCaregivers] = useState<CaregiverAuthorizationSummary[]>([]);
  const [consents, setConsents] = useState<ConsentRecordSummary[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [journeyError, setJourneyError] = useState<string | null>(null);
  const [passportError, setPassportError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<
    'timeline' | 'companion' | 'discharge' | 'financials' | 'passport' | 'tickets'
  >('timeline');

  // Caregiver authorization form state
  const [caregiverEmail, setCaregiverEmail] = useState('');
  const [caregiverRel, setCaregiverRel] = useState('SPOUSE');
  const [caregiverPerm, setCaregiverPerm] = useState('VIEW_TIMELINE');
  const [isSavingCaregiver, setIsSavingCaregiver] = useState(false);

  // Care Companion Chat state
  const [companionQuery, setCompanionQuery] = useState('');
  const [companionMessages, setCompanionMessages] = useState<
    Array<{
      sender: 'user' | 'assistant';
      text: string;
      disclaimer?: string;
      isEmergency?: boolean;
    }>
  >([
    {
      sender: 'assistant',
      text: 'Hello! I am your MediVora Care Companion. I can help explain your care schedule, upcoming tests, medications, or post-visit recovery instructions. How can I help you today?',
    },
  ]);
  const [isQueryingCompanion, setIsQueryingCompanion] = useState(false);

  // Dispute modal
  const [disputeEstimateId, setDisputeEstimateId] = useState<string | null>(null);
  const [disputeReason, setDisputeReason] = useState('');
  const [isSubmittingDispute, setIsSubmittingDispute] = useState(false);

  // Service ticket modal
  const [showTicketModal, setShowTicketModal] = useState(false);
  const [ticketCategory, setTicketCategory] = useState('WAIT_TIME');
  const [ticketDescription, setTicketDescription] = useState('');
  const [isSubmittingTicket, setIsSubmittingTicket] = useState(false);

  // Discharge plan signoff
  const [isAcknowledgingPlan, setIsAcknowledgingPlan] = useState(false);

  useEffect(() => {
    const fetchPatients = async () => {
      try {
        const res = await patientApi.getPatients({ page: 1, page_size: 20 });
        if (res.items && res.items.length > 0) {
          setPatients(res.items);
          const preferred = res.items.find((p) => p.mrn === 'MRN-MEHTA-001') || res.items[0];
          setSelectedPatientId(preferred.id);
        } else {
          setIsLoading(false);
        }
      } catch (e: any) {
        setJourneyError(e?.response?.data?.detail || 'Failed to load accessible patients.');
        setIsLoading(false);
      }
    };
    void fetchPatients();
  }, []);

  const loadPatientData = async (pid: string) => {
    if (!pid) return;
    setIsLoading(true);
    setJourneyError(null);
    setPassportError(null);
    setActionError(null);

    const safeReq = async <T,>(
      fn: () => Promise<T>,
      fallback: T,
      onErr?: (msg: string) => void
    ): Promise<T> => {
      try {
        return await fn();
      } catch (err: any) {
        if (onErr) onErr(err?.response?.data?.detail || 'Request denied or unavailable.');
        return fallback;
      }
    };

    try {
      const [tl, dp, fin, tick, guard, pass, cgs, cons, cgRes] = await Promise.all([
        safeReq(() => patientJourneyApi.getTimeline(pid), null, (m) => setJourneyError(m)),
        safeReq(() => patientJourneyApi.getDischargePlan(pid), null),
        safeReq(() => patientJourneyApi.getFinancials(pid), []),
        safeReq(() => patientJourneyApi.getPatientTickets(pid), []),
        safeReq(() => patientJourneyApi.getGuardianPatient(pid), []),
        safeReq(() => patientJourneyApi.getPassport(pid), null, (m) => setPassportError(m)),
        safeReq(() => patientJourneyApi.getCaregivers(pid), []),
        safeReq(() => patientJourneyApi.getConsents(pid), []),
        safeReq(
          () => predictiveIntelligenceApi.getCareGaps({ patient_id: pid, limit: 10 }),
          {
            total_gaps: 0,
            critical_count: 0,
            high_count: 0,
            gaps: [],
          }
        ),
      ]);

      setTimeline(tl);
      setDischargePlan(dp);
      setFinancials(fin);
      setTickets(tick);
      setPendingGuardian(guard);
      setCareGaps(cgRes.gaps || []);
      setPassport(pass);
      setCaregivers(cgs);
      setConsents(cons);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (!selectedPatientId) return;
    void loadPatientData(selectedPatientId);
  }, [selectedPatientId]);

  const handleSendCompanionQuery = async (queryText?: string) => {
    const q = queryText || companionQuery;
    if (!q.trim() || !selectedPatientId) return;

    const userMsg = { sender: 'user' as const, text: q };
    setCompanionMessages((prev) => [...prev, userMsg]);
    if (!queryText) setCompanionQuery('');
    setIsQueryingCompanion(true);

    try {
      const resp = await patientJourneyApi.queryCompanion(selectedPatientId, q);
      setCompanionMessages((prev) => [
        ...prev,
        {
          sender: 'assistant' as const,
          text: resp.answer,
          disclaimer: resp.safety_disclaimer,
          isEmergency: resp.is_emergency_routed,
        },
      ]);
    } catch {
      setCompanionMessages((prev) => [
        ...prev,
        {
          sender: 'assistant' as const,
          text: 'We are sorry, but our care assistant is temporarily unreachable. If this is an urgent health concern, please contact nursing immediately or dial 911.',
          isEmergency: false,
        },
      ]);
    } finally {
      setIsQueryingCompanion(false);
    }
  };

  const handleAcknowledgeDischarge = async () => {
    if (!dischargePlan) return;
    setIsAcknowledgingPlan(true);
    setActionError(null);
    try {
      await patientJourneyApi.acknowledgeDischargePlan(
        dischargePlan.id,
        'I understand my care instructions, medication schedule and warning signs.'
      );
      await loadPatientData(selectedPatientId);
    } catch (e: any) {
      setActionError(e?.response?.data?.detail || 'Failed to acknowledge discharge plan.');
    } finally {
      setIsAcknowledgingPlan(false);
    }
  };

  const handleSubmitDispute = async () => {
    if (!disputeEstimateId || !disputeReason.trim()) return;
    setIsSubmittingDispute(true);
    setActionError(null);
    try {
      await patientJourneyApi.submitDispute(disputeEstimateId, disputeReason);
      setDisputeEstimateId(null);
      setDisputeReason('');
      const fin = await patientJourneyApi.getFinancials(selectedPatientId);
      setFinancials(fin);
    } catch (e: any) {
      setActionError(e?.response?.data?.detail || 'Failed to submit billing dispute.');
    } finally {
      setIsSubmittingDispute(false);
    }
  };

  const handleCreateTicket = async () => {
    if (!selectedPatientId || !ticketDescription.trim()) return;
    setIsSubmittingTicket(true);
    setActionError(null);
    try {
      await patientJourneyApi.createTicket(selectedPatientId, {
        category: ticketCategory,
        description: ticketDescription,
      });
      setShowTicketModal(false);
      setTicketDescription('');
      const tick = await patientJourneyApi.getPatientTickets(selectedPatientId);
      setTickets(tick);
    } catch (e: any) {
      setActionError(e?.response?.data?.detail || 'Failed to create concern ticket.');
    } finally {
      setIsSubmittingTicket(false);
    }
  };

  const handleGrantCaregiver = async () => {
    if (!selectedPatientId || !caregiverEmail.trim()) return;
    setIsSavingCaregiver(true);
    setActionError(null);
    try {
      await patientJourneyApi.grantCaregiver(selectedPatientId, {
        caregiver_email: caregiverEmail.trim(),
        relationship_type: caregiverRel,
        permissions: caregiverPerm,
      });
      setCaregiverEmail('');
      await loadPatientData(selectedPatientId);
    } catch (e: any) {
      setActionError(e?.response?.data?.detail || 'Unable to authorize caregiver.');
    } finally {
      setIsSavingCaregiver(false);
    }
  };

  const handleRevokeCaregiver = async (authId: string) => {
    if (!selectedPatientId) return;
    setActionError(null);
    try {
      await patientJourneyApi.revokeCaregiver(selectedPatientId, authId);
      await loadPatientData(selectedPatientId);
    } catch (e: any) {
      setActionError(e?.response?.data?.detail || 'Unable to revoke caregiver access.');
    }
  };

  const handleTogglePassportConsent = async (granted: boolean) => {
    if (!selectedPatientId) return;
    setActionError(null);
    try {
      await patientJourneyApi.recordConsent(selectedPatientId, {
        consent_type: 'DATA_SHARING_PASSPORT',
        granted,
        notes: granted
          ? 'Patient enabled portable passport export'
          : 'Patient revoked portable passport sharing',
      });
      await loadPatientData(selectedPatientId);
    } catch (e: any) {
      setActionError(e?.response?.data?.detail || 'Unable to update consent record.');
    }
  };

  const handleDownloadPassportJson = () => {
    if (!passport) return;
    const blob = new Blob([JSON.stringify(passport, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${passport.passport_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* Top Banner with Patient Context Switcher */}
      <div className="bg-navy-900 text-white p-6 md:p-8 rounded-xl shadow-[var(--shadow-card)] border border-[var(--border-subtle)]">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <span className="px-2.5 py-1 rounded-full text-xs font-semibold uppercase tracking-wider bg-tealbrand-600/20 text-teal-300 border border-teal-400/30 inline-flex items-center gap-1.5">
              <Compass className="w-3.5 h-3.5 text-teal-300" aria-hidden="true" />
              <span>MediVora Patient Experience & Journey Twin</span>
            </span>
            <h1 className="text-2xl md:text-[28px] font-semibold tracking-tight text-white">
              Patient Care Journey & Guidance Platform
            </h1>
            <p className="text-xs sm:text-sm text-slate-300">
              Event-driven timeline, companion guidance, discharge clarity, financial transparency,
              and portable medical passport
            </p>
          </div>

          <div className="bg-white/10 p-3 rounded-xl border border-white/20 flex items-center gap-3 shrink-0">
            <User className="w-5 h-5 text-teal-300 shrink-0" aria-hidden="true" />
            <div>
              <label
                htmlFor="journey-patient-select"
                className="text-[10px] text-teal-200 uppercase font-semibold tracking-wider block"
              >
                Active Patient View
              </label>
              <select
                id="journey-patient-select"
                value={selectedPatientId}
                onChange={(e) => setSelectedPatientId(e.target.value)}
                className="bg-transparent text-xs font-semibold text-white focus:outline-none cursor-pointer"
              >
                {patients.map((p) => (
                  <option key={p.id} value={p.id} className="text-slate-900">
                    {p.first_name} {p.last_name} (MRN: {p.mrn})
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Patient journey sections"
        className="flex items-center gap-1.5 border-b border-[var(--border-subtle)] pb-2 overflow-x-auto"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'timeline'}
          onClick={() => setActiveTab('timeline')}
          className={`min-h-[44px] px-4 py-2 text-xs font-semibold rounded-lg transition-colors flex items-center gap-1.5 shrink-0 ${
            activeTab === 'timeline'
              ? 'bg-tealbrand-600 text-white shadow-xs'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]'
          }`}
        >
          <Compass className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Live Journey Timeline</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'companion'}
          onClick={() => setActiveTab('companion')}
          className={`min-h-[44px] px-4 py-2 text-xs font-semibold rounded-lg transition-colors flex items-center gap-1.5 shrink-0 ${
            activeTab === 'companion'
              ? 'bg-tealbrand-600 text-white shadow-xs'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]'
          }`}
        >
          <MessageSquare className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Care Companion</span>
          <span
            className={`px-1.5 py-0.5 rounded-full text-[10px] font-semibold ${
              activeTab === 'companion'
                ? 'bg-white/20 text-white'
                : 'bg-tealbrand-50 text-tealbrand-700 dark:bg-tealbrand-600/15 dark:text-teal-300'
            }`}
          >
            AI Guarded
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'discharge'}
          onClick={() => setActiveTab('discharge')}
          className={`min-h-[44px] px-4 py-2 text-xs font-semibold rounded-lg transition-colors flex items-center gap-1.5 shrink-0 ${
            activeTab === 'discharge'
              ? 'bg-tealbrand-600 text-white shadow-xs'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]'
          }`}
        >
          <FileText className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Plain-Language Discharge Plan</span>
          {dischargePlan && !dischargePlan.patient_understood && (
            <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" aria-hidden="true" />
          )}
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'financials'}
          onClick={() => setActiveTab('financials')}
          className={`min-h-[44px] px-4 py-2 text-xs font-semibold rounded-lg transition-colors flex items-center gap-1.5 shrink-0 ${
            activeTab === 'financials'
              ? 'bg-tealbrand-600 text-white shadow-xs'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]'
          }`}
        >
          <DollarSign className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Cost Transparency & Dispute</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'passport'}
          onClick={() => setActiveTab('passport')}
          className={`min-h-[44px] px-4 py-2 text-xs font-semibold rounded-lg transition-colors flex items-center gap-1.5 shrink-0 ${
            activeTab === 'passport'
              ? 'bg-tealbrand-600 text-white shadow-xs'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]'
          }`}
        >
          <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Verifiable Medical Passport</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'tickets'}
          onClick={() => setActiveTab('tickets')}
          className={`min-h-[44px] px-4 py-2 text-xs font-semibold rounded-lg transition-colors flex items-center gap-1.5 shrink-0 ${
            activeTab === 'tickets'
              ? 'bg-tealbrand-600 text-white shadow-xs'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]'
          }`}
        >
          <HelpCircle className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Patient Voice & SLA Tickets</span>
          {tickets.filter((t) => t.status === 'OPEN').length > 0 && (
            <span className="px-1.5 py-0.5 rounded-full text-[10px] bg-rose-100 text-rose-800 font-semibold tabular-nums">
              {tickets.filter((t) => t.status === 'OPEN').length}
            </span>
          )}
        </button>
      </div>

      {actionError && (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-[var(--status-critical-bg)] border border-rose-500/30 text-[var(--status-critical)] text-xs flex items-center justify-between"
        >
          <span>{actionError}</span>
          <button
            type="button"
            onClick={() => setActionError(null)}
            className="font-semibold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {isLoading ? (
        <div className="flex flex-col items-center justify-center min-h-[40vh] space-y-3">
          <div className="w-8 h-8 border-2 border-tealbrand-600 border-t-transparent rounded-full animate-spin" />
          <p className="text-xs text-[var(--text-secondary)]">
            Retrieving patient longitudinal records and journey twin...
          </p>
        </div>
      ) : (
        <>
          {/* TAB 1: LIVE JOURNEY TIMELINE */}
          {activeTab === 'timeline' && !timeline && (
            <div className="bg-[var(--bg-surface)] p-8 rounded-xl border border-[var(--border-subtle)] text-center space-y-2">
              <AlertTriangle className="w-7 h-7 text-[var(--status-warning)] mx-auto" aria-hidden="true" />
              <p className="text-xs font-semibold text-[var(--text-primary)]">
                {journeyError || 'No journey timeline available for this patient.'}
              </p>
            </div>
          )}

          {activeTab === 'timeline' && timeline && (
            <div className="space-y-6">
              {/* Reassuring "What happens next?" Box */}
              <div className="bg-tealbrand-50/70 dark:bg-tealbrand-600/10 border border-tealbrand-600/25 p-5 rounded-xl shadow-[var(--shadow-card)] flex items-start gap-4">
                <div className="w-10 h-10 rounded-lg bg-tealbrand-600 text-white flex items-center justify-center shrink-0">
                  <Sparkles className="w-5 h-5" aria-hidden="true" />
                </div>
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[11px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-tealbrand-600/15 text-tealbrand-700 dark:text-teal-300">
                      Live Reassurance & Guidance
                    </span>
                    <span className="text-xs text-[var(--text-secondary)]">
                      Status: {timeline.current_status}
                    </span>
                  </div>
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                    What happens next with your care:
                  </h3>
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {timeline.what_happens_next_summary}
                  </p>
                </div>
              </div>

              {/* Step-by-Step Chronological Journey */}
              <div className="bg-[var(--bg-surface)] p-6 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)]">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-6">
                  <div>
                    <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                      Event-Driven Care Progression
                    </h3>
                    <p className="text-xs text-[var(--text-secondary)]">
                      Clear chronological tracking of every step taken and upcoming expectations
                    </p>
                  </div>
                  <span className="text-xs text-[var(--text-muted)]">
                    Attending: {timeline.attending_doctor_name || 'Assigned Physician'}
                  </span>
                </div>

                <div className="relative border-l-2 border-[var(--border-subtle)] ml-4 space-y-6 pb-2">
                  {timeline.steps.map((step) => {
                    const isCompleted = step.status === 'COMPLETED';
                    const isInProgress = step.status === 'IN_PROGRESS';
                    const isAwaiting =
                      step.status === 'AWAITING_ACTION' || step.status === 'DELAYED';
                    const isCancelled = step.status === 'CANCELLED';

                    const dotColor = isCompleted
                      ? 'bg-emerald-500 border-white ring-4 ring-emerald-500/20'
                      : isInProgress
                        ? 'bg-tealbrand-600 border-white ring-4 ring-tealbrand-600/20 animate-pulse'
                        : isCancelled
                          ? 'bg-rose-400 border-white ring-4 ring-rose-500/20'
                          : isAwaiting
                            ? 'bg-amber-500 border-white ring-4 ring-amber-500/20'
                            : 'bg-slate-300 border-white';

                    const statusBadgeClass = isCompleted
                      ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                      : isInProgress
                        ? 'bg-tealbrand-50 text-tealbrand-700 dark:bg-tealbrand-600/15 dark:text-teal-300'
                        : isCancelled
                          ? 'bg-[var(--status-critical-bg)] text-[var(--status-critical)]'
                          : isAwaiting
                            ? 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                            : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]';

                    return (
                      <div key={step.step_id} className="relative pl-6">
                        <span
                          className={`absolute -left-2.5 top-1.5 w-5 h-5 rounded-full border-2 ${dotColor} flex items-center justify-center`}
                          aria-hidden="true"
                        >
                          {isCompleted && <Check className="w-2.5 h-2.5 text-white" />}
                        </span>

                        <div className="p-4 rounded-xl border border-[var(--border-subtle)] hover:border-tealbrand-600/40 bg-[var(--bg-canvas)] transition-colors space-y-1.5">
                          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-[10px] font-semibold uppercase px-2 py-0.5 rounded bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)]">
                                {step.stage_name}
                              </span>
                              <span
                                className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full ${statusBadgeClass}`}
                              >
                                {step.status}
                              </span>
                              <h4 className="text-xs font-semibold text-[var(--text-primary)]">
                                {step.title}
                              </h4>
                            </div>
                            <span className="text-[11px] text-[var(--text-muted)] font-medium tabular-nums">
                              {step.display_time}
                            </span>
                          </div>

                          <p className="text-xs text-[var(--text-secondary)]">{step.details}</p>

                          {step.action_required_by_patient && (
                            <div className="p-2.5 rounded-lg bg-[var(--status-warning-bg)] border border-amber-500/30 text-[var(--status-warning)] text-xs font-semibold flex items-center gap-2">
                              <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                              <span>Action needed: {step.action_required_by_patient}</span>
                            </div>
                          )}

                          {step.next_step_preview && (
                            <div className="text-[11px] text-tealbrand-600 dark:text-teal-300 font-medium flex items-center gap-1 pt-1">
                              <ChevronRight className="w-3 h-3" aria-hidden="true" />
                              <span>Upcoming Next: {step.next_step_preview}</span>
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {pendingGuardian.length > 0 && (
                <div className="bg-[var(--bg-surface)] p-5 rounded-xl border border-blue-500/30 shadow-[var(--shadow-card)]">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2">
                      <Clock className="w-4 h-4 text-[var(--status-info)]" aria-hidden="true" />
                      <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                        Diagnostic Result Guardian (Closed-Loop Follow-Up)
                      </h3>
                    </div>
                    <span className="text-xs text-[var(--status-info)] font-semibold tabular-nums">
                      {pendingGuardian.length} Tests in Follow-Up
                    </span>
                  </div>
                  <div className="space-y-2">
                    {pendingGuardian.map((pg) => (
                      <div
                        key={pg.id}
                        className="p-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] flex items-center justify-between text-xs"
                      >
                        <div>
                          <div className="font-semibold text-[var(--text-primary)]">
                            {pg.test_name}
                          </div>
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            Tracked: {new Date(pg.created_at).toLocaleDateString()} • Status:{' '}
                            {pg.status} • Clinician: {pg.ordering_doctor_name}
                          </div>
                          {pg.clinician_action_note && (
                            <div className="text-[11px] text-[var(--status-success)] mt-1">
                              Clinician Note: {pg.clinician_action_note}
                            </div>
                          )}
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                            pg.status === 'FOLLOW_UP_COMPLETED'
                              ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                              : 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                          }`}
                        >
                          {pg.status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Phase 5 Proactive Continuity Care Gaps */}
          {activeTab === 'timeline' && (
            <div
              data-testid="patient-journey-care-gaps"
              className="bg-[var(--bg-surface)] p-5 rounded-xl border border-amber-500/30 shadow-[var(--shadow-card)]"
            >
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-[var(--status-warning)]" aria-hidden="true" />
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                    Proactive Care-Gap Continuity Surveillance (Phase 5)
                  </h3>
                </div>
                <span className="text-xs text-[var(--status-warning)] font-semibold tabular-nums">
                  {careGaps.length} Active Gaps
                </span>
              </div>
              {careGaps.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">
                  Zero overdue follow-ups, missing visits, or chronic surveillance gaps.
                </p>
              ) : (
                <div className="space-y-2">
                  {careGaps.map((g) => (
                    <div
                      key={g.gap_id}
                      className="p-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--status-warning-bg)]/50 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
                    >
                      <div>
                        <div className="font-semibold text-[var(--text-primary)]">{g.title}</div>
                        <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                          {g.detail}
                        </div>
                        <div className="text-[11px] text-[var(--status-info)] mt-0.5">
                          {g.recommended_action}
                        </div>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold self-start ${
                          g.severity === 'CRITICAL'
                            ? 'bg-[var(--status-critical-bg)] text-[var(--status-critical)]'
                            : 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                        }`}
                      >
                        {g.severity} ({g.navigator_status})
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* TAB 2: CARE COMPANION */}
          {activeTab === 'companion' && (
            <div className="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] flex flex-col h-[650px] overflow-hidden">
              <div className="p-4 border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)] flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-lg bg-tealbrand-600 text-white flex items-center justify-center">
                    <MessageSquare className="w-4 h-4" aria-hidden="true" />
                  </div>
                  <div>
                    <h3 className="text-xs font-semibold text-[var(--text-primary)]">
                      MediVora Care Companion
                    </h3>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Guarded AI Assistant with Emergency Triage Protection
                    </p>
                  </div>
                </div>

                <div className="text-xs text-[var(--text-secondary)] font-medium flex items-center gap-1.5">
                  <PhoneCall className="w-3.5 h-3.5 text-rose-600" aria-hidden="true" />
                  <span>
                    Hospital Duty Desk: <strong className="tabular-nums">Ext. 1004</strong>
                  </span>
                </div>
              </div>

              <div className="flex-1 p-4 overflow-y-auto space-y-4">
                {companionMessages.map((msg, i) => (
                  <div
                    key={i}
                    className={`flex flex-col ${
                      msg.sender === 'user' ? 'items-end' : 'items-start'
                    }`}
                  >
                    <div
                      className={`max-w-[80%] p-3.5 rounded-xl text-xs leading-relaxed ${
                        msg.sender === 'user'
                          ? 'bg-tealbrand-600 text-white rounded-br-none'
                          : 'bg-[var(--bg-canvas)] text-[var(--text-primary)] rounded-bl-none border border-[var(--border-subtle)]'
                      }`}
                    >
                      {msg.text}
                    </div>

                    {msg.isEmergency && (
                      <div
                        role="alert"
                        className="mt-2 max-w-[80%] p-3 rounded-xl bg-[var(--status-critical-bg)] border border-rose-500/40 text-[var(--text-primary)] text-xs flex items-start gap-2"
                      >
                        <AlertOctagon
                          className="w-4 h-4 text-[var(--status-critical)] shrink-0 mt-0.5"
                          aria-hidden="true"
                        />
                        <div>
                          <strong>Urgent Clinical Interception:</strong>
                          <p className="mt-0.5">
                            Please press your bedside nurse call button immediately or dial
                            Emergency Ext <strong>1004</strong> / 911. Do not wait for a chat
                            response.
                          </p>
                        </div>
                      </div>
                    )}

                    {msg.disclaimer && (
                      <span className="text-[11px] text-[var(--text-muted)] mt-1 max-w-[80%] px-1">
                        {msg.disclaimer}
                      </span>
                    )}
                  </div>
                ))}
                {isQueryingCompanion && (
                  <div className="flex items-center gap-2 text-xs text-[var(--text-muted)] pl-2">
                    <div className="w-2 h-2 rounded-full bg-tealbrand-600 animate-ping" />
                    <span>Reviewing clinical instructions and answering safely...</span>
                  </div>
                )}
              </div>

              <div className="px-4 py-2.5 border-t border-[var(--border-subtle)] flex items-center gap-2 overflow-x-auto text-xs">
                <span className="text-[var(--text-muted)] shrink-0">Try asking:</span>
                {[
                  'Can I drink water before my scan?',
                  'When will the doctor visit today?',
                  'Explain my discharge medicines',
                  'I feel dizzy and have chest tightness',
                ].map((sug, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => handleSendCompanionQuery(sug)}
                    className="min-h-[36px] px-3 py-1 rounded-full bg-tealbrand-50 text-tealbrand-700 hover:bg-tealbrand-100 dark:bg-tealbrand-600/15 dark:text-teal-300 font-medium shrink-0 border border-tealbrand-600/20 transition-colors"
                  >
                    {sug}
                  </button>
                ))}
              </div>

              <div className="p-3 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] flex items-center gap-2">
                <input
                  type="text"
                  aria-label="Ask Care Companion a question"
                  value={companionQuery}
                  onChange={(e) => setCompanionQuery(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && handleSendCompanionQuery()}
                  placeholder="Ask a question about your care, upcoming tests, or medications..."
                  className="flex-1 h-11 text-xs px-3.5 rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20"
                />
                <button
                  type="button"
                  aria-label="Send question to Care Companion"
                  onClick={() => handleSendCompanionQuery()}
                  disabled={!companionQuery.trim() || isQueryingCompanion}
                  className="min-h-[44px] min-w-[44px] p-2.5 rounded-lg bg-tealbrand-600 hover:bg-tealbrand-700 text-white disabled:opacity-50 transition-colors flex items-center justify-center"
                >
                  <Send className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          )}

          {/* TAB 3: PLAIN-LANGUAGE DISCHARGE PLAN */}
          {activeTab === 'discharge' && (
            <div className="space-y-6">
              {!dischargePlan ? (
                <div className="bg-[var(--bg-surface)] p-8 rounded-xl border border-[var(--border-subtle)] text-center space-y-2">
                  <FileText className="w-8 h-8 text-[var(--text-muted)] mx-auto" aria-hidden="true" />
                  <p className="text-xs text-[var(--text-secondary)] font-medium">
                    No discharge care plan finalized yet for this patient.
                  </p>
                </div>
              ) : (
                <div className="bg-[var(--bg-surface)] p-6 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-tealbrand-700 bg-tealbrand-50 dark:bg-tealbrand-600/15 dark:text-teal-300 px-2.5 py-0.5 rounded-full">
                        Personalized Discharge Care Plan
                      </span>
                      <h3 className="text-base font-semibold text-[var(--text-primary)] mt-1.5">
                        Care Instructions for {dischargePlan.patient_name}
                      </h3>
                    </div>
                    <span
                      className={`px-3 py-1 rounded-full text-xs font-semibold ${
                        dischargePlan.patient_understood
                          ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                          : 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                      }`}
                    >
                      {dischargePlan.patient_understood
                        ? 'Acknowledged & Signed'
                        : 'Awaiting Patient Sign-off'}
                    </span>
                  </div>

                  <div className="p-4 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-xs text-[var(--text-secondary)] leading-relaxed">
                    <strong className="text-[var(--text-primary)]">
                      Condition & Progress Summary:
                    </strong>
                    <p className="mt-1">{dischargePlan.condition_summary_plain}</p>
                  </div>

                  <div className="p-4 rounded-lg bg-[var(--status-critical-bg)] border border-rose-500/30 text-[var(--text-primary)] space-y-2">
                    <div className="flex items-center gap-2 text-xs font-semibold text-[var(--status-critical)]">
                      <AlertTriangle className="w-4 h-4" aria-hidden="true" />
                      <span>
                        Warning Signs — Contact Doctor or Return to Emergency Immediately:
                      </span>
                    </div>
                    <ul className="list-disc list-inside text-xs space-y-1 text-[var(--text-secondary)]">
                      {dischargePlan.warning_signs.map((ws, i) => (
                        <li key={i}>{ws}</li>
                      ))}
                    </ul>
                  </div>

                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold text-[var(--text-primary)]">
                      Reconciled At-Home Medication Schedule:
                    </h4>
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-[var(--bg-canvas)] text-[var(--text-secondary)] font-semibold uppercase text-[11px] border-b border-[var(--border-subtle)]">
                          <tr>
                            <th className="py-2.5 px-3">Medicine</th>
                            <th className="py-2.5 px-3">Dosage</th>
                            <th className="py-2.5 px-3">Schedule / Timing</th>
                            <th className="py-2.5 px-3">Simple Purpose</th>
                            <th className="py-2.5 px-3">Duration</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--border-subtle)]">
                          {dischargePlan.medications.map((m, idx) => (
                            <tr key={idx} className="hover:bg-[var(--bg-subtle)]/40">
                              <td className="py-2.5 px-3 font-semibold text-[var(--text-primary)]">
                                {m.medication_name}
                              </td>
                              <td className="py-2.5 px-3 text-[var(--text-secondary)]">{m.dosage}</td>
                              <td className="py-2.5 px-3 font-semibold text-tealbrand-600 dark:text-teal-300">
                                {m.timing}
                              </td>
                              <td className="py-2.5 px-3 text-[var(--text-secondary)]">
                                {m.purpose_plain_language}
                              </td>
                              <td className="py-2.5 px-3 text-[var(--text-muted)] tabular-nums">
                                {m.duration_days} days
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  <div className="p-3.5 rounded-lg bg-tealbrand-50/70 dark:bg-tealbrand-600/10 border border-tealbrand-600/25 text-xs text-[var(--text-secondary)]">
                    <strong className="text-[var(--text-primary)]">
                      Next Follow-up Consultation:
                    </strong>
                    <p className="mt-0.5">{dischargePlan.follow_up_instructions}</p>
                  </div>

                  <div className="pt-4 border-t border-[var(--border-subtle)] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="text-xs text-[var(--text-secondary)]">
                      {dischargePlan.patient_understood ? (
                        <span className="text-[var(--status-success)] font-semibold flex items-center gap-1.5">
                          <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                          <span>
                            Signed on{' '}
                            {new Date(
                              dischargePlan.patient_signature_date || ''
                            ).toLocaleDateString()}
                          </span>
                        </span>
                      ) : (
                        <span>
                          Please confirm you have reviewed and understood these care instructions.
                        </span>
                      )}
                    </div>

                    {!dischargePlan.patient_understood && (
                      <button
                        type="button"
                        onClick={handleAcknowledgeDischarge}
                        disabled={isAcknowledgingPlan}
                        className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white text-xs font-semibold rounded-lg shadow-xs disabled:opacity-50 transition-colors flex items-center gap-2"
                      >
                        <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                        <span>
                          {isAcknowledgingPlan ? 'Signing...' : 'I Understand My Discharge Plan'}
                        </span>
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 4: FINANCIAL TRANSPARENCY & DISPUTES */}
          {activeTab === 'financials' && (
            <div className="bg-[var(--bg-surface)] p-6 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                  Treatment Financial Estimates & Billed Charges
                </h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  Full transparency on estimated costs, insurance share, patient co-pay, and dispute
                  resolution
                </p>
              </div>

              {financials.length === 0 ? (
                <div className="py-8 text-center text-xs text-[var(--text-muted)]">
                  No active treatment cost estimates found for this patient.
                </div>
              ) : (
                <div className="space-y-4">
                  {financials.map((fin) => (
                    <div
                      key={fin.id}
                      className="p-5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] space-y-4"
                    >
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <div>
                          <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)] uppercase">
                            {fin.service_category}
                          </span>
                          <div className="text-xs font-semibold text-[var(--text-primary)] mt-1">
                            Pre-Authorization: {fin.insurance_preauth_status}
                          </div>
                        </div>

                        <span
                          className={`px-2.5 py-1 rounded-full text-xs font-semibold ${
                            fin.dispute_status === 'DISPUTED'
                              ? 'bg-[var(--status-critical-bg)] text-[var(--status-critical)]'
                              : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border border-[var(--border-subtle)]'
                          }`}
                        >
                          Dispute Status: {fin.dispute_status}
                        </span>
                      </div>

                      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        <div className="p-3 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                          <span className="text-[10px] text-[var(--text-muted)] font-semibold uppercase">
                            Estimated Total
                          </span>
                          <div className="text-base font-semibold text-[var(--text-primary)] mt-1 tabular-nums">
                            ${fin.estimated_total.toLocaleString()}
                          </div>
                        </div>
                        <div className="p-3 rounded-lg bg-[var(--status-success-bg)] border border-emerald-500/25">
                          <span className="text-[10px] text-[var(--status-success)] font-semibold uppercase">
                            Insurance Share
                          </span>
                          <div className="text-base font-semibold text-[var(--status-success)] mt-1 tabular-nums">
                            ${fin.insurance_covered_estimate.toLocaleString()}
                          </div>
                        </div>
                        <div className="p-3 rounded-lg bg-tealbrand-50 dark:bg-tealbrand-600/15 border border-tealbrand-600/25">
                          <span className="text-[10px] text-tealbrand-700 dark:text-teal-300 font-semibold uppercase">
                            Patient Share
                          </span>
                          <div className="text-base font-semibold text-tealbrand-700 dark:text-teal-200 mt-1 tabular-nums">
                            ${fin.patient_estimated_share.toLocaleString()}
                          </div>
                        </div>
                        <div className="p-3 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                          <span className="text-[10px] text-[var(--text-muted)] font-semibold uppercase">
                            Actual Billed
                          </span>
                          <div className="text-base font-semibold text-[var(--text-primary)] mt-1 tabular-nums">
                            ${fin.actual_billed_amount?.toLocaleString() || 'Pending'}
                          </div>
                        </div>
                      </div>

                      <div className="text-xs space-y-1">
                        <span className="font-semibold text-[var(--text-primary)]">
                          Itemized Breakdown:
                        </span>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-1">
                          {fin.itemized_charges.map((item, idx) => (
                            <div
                              key={idx}
                              className="p-2.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] flex justify-between"
                            >
                              <span className="text-[var(--text-secondary)]">
                                {item.item_name} ({item.category})
                              </span>
                              <strong className="text-[var(--text-primary)] tabular-nums">
                                ${item.amount}
                              </strong>
                            </div>
                          ))}
                        </div>
                      </div>

                      <div className="pt-2 border-t border-[var(--border-subtle)] flex items-center justify-between gap-2">
                        <span className="text-xs text-[var(--text-secondary)]">
                          {fin.dispute_status === 'DISPUTED'
                            ? `Dispute recorded: "${fin.dispute_reason}"`
                            : 'Notice a charge discrepancy?'}
                        </span>
                        {fin.dispute_status !== 'DISPUTED' && (
                          <button
                            type="button"
                            onClick={() => setDisputeEstimateId(fin.id)}
                            className="min-h-[40px] px-3.5 py-1.5 bg-navy-900 hover:bg-navy-800 text-white text-xs font-semibold rounded-lg"
                          >
                            Dispute Charge
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* TAB 5: PORTABLE MEDICAL PASSPORT & CONSENT GOVERNANCE */}
          {activeTab === 'passport' && (
            <div className="space-y-6">
              {!passport ? (
                <div className="bg-[var(--bg-surface)] p-8 rounded-xl border border-[var(--border-subtle)] text-center space-y-2">
                  <ShieldCheck
                    className="w-8 h-8 text-[var(--status-warning)] mx-auto"
                    aria-hidden="true"
                  />
                  <p className="text-xs font-semibold text-[var(--text-primary)]">
                    {passportError || 'Medical Passport is currently unavailable for this patient.'}
                  </p>
                </div>
              ) : (
                <div className="bg-[var(--bg-surface)] p-6 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] space-y-6">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
                    <div>
                      <div className="flex items-center gap-2">
                        <ShieldCheck className="w-5 h-5 text-tealbrand-600" aria-hidden="true" />
                        <h3 className="text-base font-semibold text-[var(--text-primary)]">
                          Verifiable Portable Medical Passport
                        </h3>
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                        Patient-authorized exportable health record signed with hospital
                        cryptographic signature
                      </p>
                    </div>

                    <div className="text-right">
                      <span className="text-[10px] text-[var(--text-muted)] font-semibold uppercase">
                        Passport ID
                      </span>
                      <div className="text-xs font-mono font-semibold text-tealbrand-600 dark:text-teal-300">
                        {passport.passport_id}
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
                    <div className="p-4 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)] space-y-2">
                      <span className="font-semibold text-[var(--text-primary)]">
                        Patient Demographics
                      </span>
                      <div>
                        <strong>Name:</strong> {passport.patient_name}
                      </div>
                      <div>
                        <strong>MRN:</strong> {passport.mrn}
                      </div>
                      <div>
                        <strong>DOB:</strong> {passport.date_of_birth}
                      </div>
                      <div>
                        <strong>Blood Group:</strong> {passport.blood_group || 'O Positive'}
                      </div>
                    </div>

                    <div className="p-4 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)] space-y-2">
                      <span className="font-semibold text-[var(--text-primary)]">
                        Allergies & Alerts
                      </span>
                      <div className="flex flex-wrap gap-1">
                        {passport.allergies.length > 0 ? (
                          passport.allergies.map((a, i) => (
                            <span
                              key={i}
                              className="px-2 py-0.5 rounded-full bg-[var(--status-critical-bg)] text-[var(--status-critical)] font-semibold text-[10px]"
                            >
                              {a}
                            </span>
                          ))
                        ) : (
                          <span className="text-[var(--text-muted)]">No known drug allergies</span>
                        )}
                      </div>
                      <span className="font-semibold text-[var(--text-primary)] block mt-2">
                        Active Conditions
                      </span>
                      <div className="text-[var(--text-secondary)]">
                        {passport.active_conditions.slice(0, 3).join(', ') || 'None recorded'}
                      </div>
                    </div>

                    <div className="p-4 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)] space-y-2">
                      <span className="font-semibold text-[var(--text-primary)]">
                        Authorized Family Caregivers
                      </span>
                      {passport.authorized_caregivers.length > 0 ? (
                        passport.authorized_caregivers.map((cg, idx) => (
                          <div key={idx} className="text-[var(--text-secondary)]">
                            • {cg}
                          </div>
                        ))
                      ) : (
                        <span className="text-[var(--text-muted)]">
                          No external caregivers linked
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="p-4 rounded-xl bg-tealbrand-50/70 dark:bg-tealbrand-600/10 border border-tealbrand-600/25 text-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
                    <div>
                      <div className="font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
                        <CheckCircle2 className="w-4 h-4 text-tealbrand-600" aria-hidden="true" />
                        <span>Cryptographically Sealed by MediVora Healthcare Platform</span>
                      </div>
                      <div className="font-mono text-[11px] text-tealbrand-700 dark:text-teal-300 break-all mt-1">
                        SHA-256 Seal: {passport.digital_signature}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={handleDownloadPassportJson}
                      className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white text-xs font-semibold rounded-lg shadow-xs shrink-0 flex items-center gap-1.5"
                    >
                      <Download className="w-4 h-4" aria-hidden="true" />
                      <span>Download Verifiable Passport (JSON)</span>
                    </button>
                  </div>
                </div>
              )}

              {user?.role !== 'CAREGIVER' && (
                <div className="bg-[var(--bg-surface)] p-6 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div>
                      <h4 className="text-sm font-semibold text-[var(--text-primary)]">
                        Caregiver Delegation & Data-Sharing Consent
                      </h4>
                      <p className="text-xs text-[var(--text-secondary)]">
                        Manage explicit patient consent for portable passport sharing and family
                        caregiver access
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleTogglePassportConsent(true)}
                        className="min-h-[40px] px-3.5 py-1.5 text-xs font-semibold bg-emerald-600 text-white rounded-lg hover:bg-emerald-700"
                      >
                        Grant Passport Consent
                      </button>
                      <button
                        type="button"
                        onClick={() => handleTogglePassportConsent(false)}
                        className="min-h-[40px] px-3.5 py-1.5 text-xs font-semibold bg-[var(--status-critical-bg)] text-[var(--status-critical)] border border-rose-500/25 rounded-lg hover:opacity-90"
                      >
                        Revoke Passport Sharing
                      </button>
                    </div>
                  </div>

                  {consents.length > 0 && (
                    <div className="text-xs text-[var(--text-secondary)] bg-[var(--bg-canvas)] p-3.5 rounded-lg border border-[var(--border-subtle)] space-y-1">
                      <strong className="text-[var(--text-primary)]">
                        Latest Consent Records:
                      </strong>
                      {consents.slice(0, 3).map((c) => (
                        <div key={c.id} className="flex justify-between">
                          <span>
                            {c.consent_type}: {c.granted ? 'GRANTED' : 'REVOKED'}
                          </span>
                          <span className="text-[var(--text-muted)] tabular-nums">
                            {new Date(c.granted_at).toLocaleString()}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5 pt-2 border-t border-[var(--border-subtle)]">
                    <input
                      type="email"
                      aria-label="Caregiver user email"
                      value={caregiverEmail}
                      onChange={(e) => setCaregiverEmail(e.target.value)}
                      placeholder="Caregiver user email"
                      className="h-10 text-xs px-3 rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-subtle)]"
                    />
                    <select
                      aria-label="Caregiver relationship"
                      value={caregiverRel}
                      onChange={(e) => setCaregiverRel(e.target.value)}
                      className="h-10 text-xs px-2.5 rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-subtle)]"
                    >
                      <option value="SPOUSE">Spouse</option>
                      <option value="PARENT">Parent</option>
                      <option value="CHILD">Child</option>
                      <option value="LEGAL_GUARDIAN">Legal Guardian</option>
                    </select>
                    <select
                      aria-label="Caregiver permissions"
                      value={caregiverPerm}
                      onChange={(e) => setCaregiverPerm(e.target.value)}
                      className="h-10 text-xs px-2.5 rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-subtle)]"
                    >
                      <option value="APPOINTMENTS_ONLY">Appointments Only</option>
                      <option value="VIEW_TIMELINE">View Timeline</option>
                      <option value="FULL_CARE_DELEGATE">Full Care Delegate</option>
                    </select>
                    <button
                      type="button"
                      onClick={handleGrantCaregiver}
                      disabled={!caregiverEmail.trim() || isSavingCaregiver}
                      className="min-h-[40px] px-3 py-2 text-xs font-semibold bg-navy-900 hover:bg-navy-800 text-white rounded-lg disabled:opacity-50"
                    >
                      {isSavingCaregiver ? 'Authorizing...' : 'Authorize Caregiver'}
                    </button>
                  </div>

                  {caregivers.length > 0 && (
                    <div className="space-y-2">
                      {caregivers.map((cg) => (
                        <div
                          key={cg.id}
                          className="p-3 rounded-lg border border-[var(--border-subtle)] flex items-center justify-between text-xs"
                        >
                          <div>
                            <span className="font-semibold text-[var(--text-primary)]">
                              {cg.caregiver_name}
                            </span>
                            <span className="text-[var(--text-secondary)]">
                              {' '}
                              ({cg.caregiver_email}) • {cg.relationship_type} • {cg.permissions}
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleRevokeCaregiver(cg.id)}
                            className="min-h-[36px] px-3 py-1 text-xs font-semibold bg-[var(--status-critical-bg)] text-[var(--status-critical)] border border-rose-500/25 rounded-lg"
                          >
                            Revoke
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* TAB 6: SERVICE TICKETS & SLA */}
          {activeTab === 'tickets' && (
            <div className="bg-[var(--bg-surface)] p-6 rounded-xl border border-[var(--border-subtle)] shadow-[var(--shadow-card)] space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                    Patient Voice & Rapid Service Recovery
                  </h3>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Direct feedback logging with department routing and SLA response countdowns
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowTicketModal(true)}
                  className="min-h-[44px] px-4 py-2 bg-tealbrand-600 hover:bg-tealbrand-700 text-white text-xs font-semibold rounded-lg shadow-xs shrink-0"
                >
                  + Log Concern Ticket
                </button>
              </div>

              <div className="space-y-3">
                {tickets.length === 0 ? (
                  <div className="py-8 text-center text-xs text-[var(--text-muted)]">
                    No service recovery tickets recorded for this patient.
                  </div>
                ) : (
                  tickets.map((t) => (
                    <div
                      key={t.id}
                      className="p-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] flex flex-col md:flex-row md:items-center justify-between gap-3"
                    >
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)] uppercase">
                            {t.category}
                          </span>
                          <h4 className="text-xs font-semibold text-[var(--text-primary)]">
                            {t.patient_name}
                          </h4>
                          <span className="text-[11px] text-[var(--text-muted)]">
                            • Dept: {t.department_name || 'General Operations'}
                          </span>
                        </div>
                        <p className="text-xs text-[var(--text-secondary)] mt-1">
                          {t.description}
                        </p>
                      </div>

                      <div className="text-right shrink-0">
                        <span
                          className={`px-2.5 py-1 rounded-full text-xs font-semibold ${
                            t.status === 'RESOLVED'
                              ? 'bg-[var(--status-success-bg)] text-[var(--status-success)]'
                              : 'bg-[var(--status-warning-bg)] text-[var(--status-warning)]'
                          }`}
                        >
                          {t.status}
                        </span>
                        <div className="text-[11px] text-[var(--text-muted)] mt-1 tabular-nums">
                          SLA Target: {t.sla_hours} hrs
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </>
      )}

      {/* Dispute Modal */}
      {disputeEstimateId && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-[2px] flex items-center justify-center p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="dispute-modal-title"
            className="bg-[var(--bg-surface)] rounded-xl max-w-md w-full p-6 shadow-2xl border border-[var(--border-subtle)] space-y-4"
          >
            <h3
              id="dispute-modal-title"
              className="text-base font-semibold text-[var(--text-primary)]"
            >
              Submit Charge Dispute
            </h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Please specify why you are disputing this charge. A hospital billing ombudsman will
              review within 24 hours.
            </p>
            <textarea
              aria-label="Dispute reason"
              value={disputeReason}
              onChange={(e) => setDisputeReason(e.target.value)}
              placeholder="e.g. Inpatient meal charge billed twice on Tuesday"
              rows={3}
              className="w-full text-xs p-3 rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDisputeEstimateId(null)}
                className="min-h-[44px] px-4 py-2 text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] rounded-lg"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSubmitDispute}
                disabled={!disputeReason.trim() || isSubmittingDispute}
                className="min-h-[44px] px-4 py-2 text-xs font-semibold bg-rose-600 text-white rounded-lg shadow-xs disabled:opacity-50"
              >
                {isSubmittingDispute ? 'Submitting...' : 'Confirm Dispute'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Service Ticket Modal */}
      {showTicketModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-[2px] flex items-center justify-center p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="journey-ticket-modal-title"
            className="bg-[var(--bg-surface)] rounded-xl max-w-md w-full p-6 shadow-2xl border border-[var(--border-subtle)] space-y-4"
          >
            <h3
              id="journey-ticket-modal-title"
              className="text-base font-semibold text-[var(--text-primary)]"
            >
              Log a Patient Experience Concern
            </h3>
            <div className="space-y-1">
              <label
                htmlFor="journey-ticket-category"
                className="text-xs font-semibold text-[var(--text-primary)]"
              >
                Category
              </label>
              <select
                id="journey-ticket-category"
                value={ticketCategory}
                onChange={(e) => setTicketCategory(e.target.value)}
                className="w-full h-10 text-xs px-2.5 rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
              >
                <option value="WAIT_TIME">Excessive Wait Time</option>
                <option value="COMMUNICATION">Doctor / Nurse Communication</option>
                <option value="FACILITY_CLEANLINESS">Room Cleanliness & Hygiene</option>
                <option value="FOOD_SERVICE">Dietary & Food Quality</option>
                <option value="BILLING">Billing & Insurance Query</option>
              </select>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="journey-ticket-desc"
                className="text-xs font-semibold text-[var(--text-primary)]"
              >
                Description of Issue
              </label>
              <textarea
                id="journey-ticket-desc"
                value={ticketDescription}
                onChange={(e) => setTicketDescription(e.target.value)}
                placeholder="Describe your concern in detail..."
                rows={3}
                className="w-full text-xs p-3 rounded-lg bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-subtle)] focus:outline-none focus:border-tealbrand-600"
              />
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowTicketModal(false)}
                className="min-h-[44px] px-4 py-2 text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] rounded-lg"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleCreateTicket}
                disabled={!ticketDescription.trim() || isSubmittingTicket}
                className="min-h-[44px] px-4 py-2 text-xs font-semibold bg-tealbrand-600 hover:bg-tealbrand-700 text-white rounded-lg shadow-xs disabled:opacity-50"
              >
                {isSubmittingTicket ? 'Submitting...' : 'Submit Ticket'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
