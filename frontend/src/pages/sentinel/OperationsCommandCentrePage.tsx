import React, { useCallback, useEffect, useState } from 'react';
import {
  Building2,
  AlertTriangle,
  Bed,
  Box,
  CheckCircle2,
  Clock,
  Sparkles,
  RefreshCw,
  ShieldAlert,
  Scissors,
  DollarSign,
  TrendingUp,
  UserCheck,
  XCircle,
  AlertOctagon,
  PhoneCall,
  PhoneForwarded,
  MailWarning,
  Check,
  ShieldCheck
} from 'lucide-react';
import { sentinelApi, careCompanionApi } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { SentinelPredictiveCareGapTab } from '../../components/predictive/SentinelPredictiveCareGapTab';
const Clinical3DTelemetryStage = React.lazy(() =>
  import('../../components/dashboard/Clinical3DTelemetryStage').then((m) => ({
    default: m.Clinical3DTelemetryStage,
  }))
);
import {
  HospitalOperationsCommandSummary,
  DepartmentSummary,
  BottleneckNode,
  WorkflowTaskSummary,
  SafetySurveillanceAlertSummary,
  SurgicalCaseSummary,
  DischargePipelineSummary,
  RevenueIntegritySummary,
  HospitalBedSummary,
  CareEscalation,
  NotificationOutboxItem,
} from '../../types';

const ALLOWED_SENTINEL_ROLES = ['ADMIN', 'DOCTOR', 'NURSE'];

export const OperationsCommandCentrePage: React.FC = () => {
  const { user } = useAuth();
  const hasAccess = !user?.role || ALLOWED_SENTINEL_ROLES.includes(user.role);

  const [summary, setSummary] = useState<HospitalOperationsCommandSummary | null>(null);
  const [departments, setDepartments] = useState<DepartmentSummary[]>([]);
  const [bottlenecks, setBottlenecks] = useState<BottleneckNode[]>([]);
  const [workflowTasks, setWorkflowTasks] = useState<WorkflowTaskSummary[]>([]);
  const [safetyAlerts, setSafetyAlerts] = useState<SafetySurveillanceAlertSummary[]>([]);
  const [surgeries, setSurgeries] = useState<SurgicalCaseSummary[]>([]);
  const [dischargePipeline, setDischargePipeline] = useState<DischargePipelineSummary[]>([]);
  const [revenueCases, setRevenueCases] = useState<RevenueIntegritySummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isSeedingDemo, setIsSeedingDemo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionBanner, setActionBanner] = useState<string | null>(null);

  // Active tab filter
  const [activeTab, setActiveTab] = useState<'overview' | 'bottlenecks' | 'safety' | 'surgery' | 'discharge' | 'care-companion' | 'predictive-care-gaps'>('overview');

  // Care Companion Escalations & DLQ state
  const [careEscalations, setCareEscalations] = useState<CareEscalation[]>([]);
  const [dlqNotifications, setDlqNotifications] = useState<NotificationOutboxItem[]>([]);
  const [escalationFilter, setEscalationFilter] = useState<'ALL' | 'COMPREHENSION_DEFICIT' | 'RECOVERY_RED_FLAG' | 'SYMPTOM_ELEVATION' | 'OUTBOX_DELIVERY_FAILURE'>('ALL');
  const [escalationStatusFilter, setEscalationStatusFilter] = useState<'ALL' | 'OPEN' | 'ACKNOWLEDGED' | 'RESOLVED'>('ALL');

  // Telephone Outreach Modal state
  const [selectedEscalationForOutreach, setSelectedEscalationForOutreach] = useState<CareEscalation | null>(null);
  const [selectedOutboxForOutreach, setSelectedOutboxForOutreach] = useState<NotificationOutboxItem | null>(null);
  const [outreachOutcome, setOutreachOutcome] = useState('CONTACT_CONFIRMED_PHONE');
  const [outreachVerificationMethod, setOutreachVerificationMethod] = useState('PATIENT_NAME_AND_DOB_VERIFIED');
  const [outreachSpokenLanguage, setOutreachSpokenLanguage] = useState('en');
  const [outreachRecipientType, setOutreachRecipientType] = useState<'PATIENT' | 'CAREGIVER'>('PATIENT');
  const [outreachSummaryNote, setOutreachSummaryNote] = useState('');
  const [outreachResolveEscalation, setOutreachResolveEscalation] = useState(false);
  const [isSubmittingOutreach, setIsSubmittingOutreach] = useState(false);

  // Direct Escalation Resolve Modal state
  const [selectedEscalationForResolve, setSelectedEscalationForResolve] = useState<CareEscalation | null>(null);
  const [escalationResolveNote, setEscalationResolveNote] = useState('');
  const [isResolvingEscalation, setIsResolvingEscalation] = useState(false);

  // DLQ retry state
  const [retryingOutboxId, setRetryingOutboxId] = useState<string | null>(null);

  // Acknowledging Alert Modal state
  const [selectedAlertForAck, setSelectedAlertForAck] = useState<SafetySurveillanceAlertSummary | null>(null);
  const [ackActionText, setAckActionText] = useState('');
  const [isSubmittingAck, setIsSubmittingAck] = useState(false);

  // Task Resolution Modal state
  const [selectedTaskForResolve, setSelectedTaskForResolve] = useState<WorkflowTaskSummary | null>(null);
  const [resolveActionNote, setResolveActionNote] = useState('');
  const [resolveProofRef, setResolveProofRef] = useState('');
  const [isResolvingTask, setIsResolvingTask] = useState(false);

  // Bed filter & optional 3D view state
  const [selectedDeptId, setSelectedDeptId] = useState<string | null>(null);
  const [beds, setBeds] = useState<HospitalBedSummary[]>([]);
  const [isLoadingBeds, setIsLoadingBeds] = useState(false);
  const [show3DWingView, setShow3DWingView] = useState(false);

  const loadData = useCallback(async (isManualRefresh = false) => {
    if (!hasAccess) {
      setIsLoading(false);
      return;
    }
    if (isManualRefresh) setIsRefreshing(true);
    else setIsLoading(true);
    setError(null);
    try {
      const [sum, bnecks, tasks, alerts, surg, disch, rev, escs, dlq] = await Promise.all([
        sentinelApi.getOperationsSummary(),
        sentinelApi.getBottlenecks(),
        sentinelApi.getTasks(),
        sentinelApi.getSafetyAlerts(),
        sentinelApi.getSurgeries(),
        sentinelApi.getDischargePipeline(),
        sentinelApi.getRevenueCases().catch(() => [] as RevenueIntegritySummary[]),
        careCompanionApi.getCareEscalations().catch(() => [] as CareEscalation[]),
        careCompanionApi.getNotificationDLQ().catch(() => [] as NotificationOutboxItem[]),
      ]);

      setSummary(sum);
      setDepartments(sum.departments || []);
      setBottlenecks(bnecks);
      setWorkflowTasks(tasks);
      setSafetyAlerts(alerts);
      setSurgeries(surg);
      setDischargePipeline(disch);
      setRevenueCases(rev);
      setCareEscalations(escs);
      setDlqNotifications(dlq);
    } catch (err: any) {
      console.error('Failed to load operations summary:', err);
      setError(err?.response?.data?.detail || 'Failed to load live hospital operations data.');
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, [hasAccess]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleAcknowledgeEscalation = async (escalationId: string) => {
    try {
      await careCompanionApi.acknowledgeCareEscalation(escalationId, {
        note: `Acknowledged in Sentinel Command Centre by ${user?.full_name || 'Staff'}`
      });
      setActionBanner('Care escalation acknowledged and assigned to your queue.');
      await loadData(true);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to acknowledge escalation.');
    }
  };

  const handleResolveEscalationDirect = async () => {
    if (!selectedEscalationForResolve || !escalationResolveNote.trim()) return;
    setIsResolvingEscalation(true);
    setError(null);
    try {
      await careCompanionApi.resolveCareEscalation(selectedEscalationForResolve.id, {
        resolution_note: escalationResolveNote.trim(),
      });
      setActionBanner(`Escalation ${selectedEscalationForResolve.id.slice(0, 8)} marked as RESOLVED.`);
      setSelectedEscalationForResolve(null);
      setEscalationResolveNote('');
      await loadData(true);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to resolve escalation.');
    } finally {
      setIsResolvingEscalation(false);
    }
  };

  const handleRecordOutreach = async () => {
    const patientId = selectedEscalationForOutreach?.patient_id || selectedOutboxForOutreach?.patient_id;
    if (!patientId || !outreachSummaryNote.trim()) return;

    // CLINICAL SAFETY CHECK: Voicemail or unconfirmed outcomes cannot resolve escalation
    const isConfirmed = outreachOutcome === 'CONTACT_CONFIRMED_PHONE' || outreachOutcome === 'CONTACT_CONFIRMED_SUPERVISED_PORTAL';
    if (outreachResolveEscalation && !isConfirmed) {
      setError('Clinical Safety Rule: An escalation cannot be marked resolved when the phone contact was unsuccessful or unconfirmed.');
      return;
    }

    setIsSubmittingOutreach(true);
    setError(null);
    try {
      const res = await careCompanionApi.recordPatientOutreach({
        patient_id: patientId,
        care_escalation_id: selectedEscalationForOutreach?.id,
        outbox_id: selectedOutboxForOutreach?.id,
        channel: 'PHONE',
        recipient_type: outreachRecipientType,
        verification_method: outreachVerificationMethod,
        spoken_language: outreachSpokenLanguage,
        outcome: outreachOutcome,
        summary_note: outreachSummaryNote.trim(),
        resolve_escalation: outreachResolveEscalation && isConfirmed,
      });

      if (res.escalation_resolved) {
        setActionBanner('Telephone outreach logged and care escalation resolved successfully.');
      } else {
        setActionBanner(`Telephone outreach logged (${outreachOutcome}). Escalation remains open for ongoing follow-up.`);
      }

      setSelectedEscalationForOutreach(null);
      setSelectedOutboxForOutreach(null);
      setOutreachSummaryNote('');
      setOutreachResolveEscalation(false);
      await loadData(true);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to record telephone outreach.');
    } finally {
      setIsSubmittingOutreach(false);
    }
  };

  const handleRetryDLQ = async (outboxId: string) => {
    setRetryingOutboxId(outboxId);
    setError(null);
    try {
      const res = await careCompanionApi.retryFailedNotification(outboxId, {
        reason: `Manual retry dispatched from Sentinel Command Centre by ${user?.full_name || 'Staff'}`
      });
      setActionBanner(res.message);
      await loadData(true);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to retry notification outbox dispatch.');
    } finally {
      setRetryingOutboxId(null);
    }
  };

  const handleSeedDemo = async () => {
    setIsSeedingDemo(true);
    setError(null);
    try {
      const res = await sentinelApi.seedDemoHospital();
      setActionBanner(`Initialized SYNTHETIC_DEMO hospital dataset (${res.total_capacity} beds).`);
      await loadData(true);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to initialize synthetic demo dataset.');
    } finally {
      setIsSeedingDemo(false);
    }
  };

  const handleSelectDept = async (deptId: string) => {
    if (selectedDeptId === deptId) {
      setSelectedDeptId(null);
      setBeds([]);
      return;
    }
    setSelectedDeptId(deptId);
    setIsLoadingBeds(true);
    try {
      const bedList = await sentinelApi.getBeds({ department_id: deptId });
      setBeds(bedList.slice(0, 40));
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to load beds for selected department.');
    } finally {
      setIsLoadingBeds(false);
    }
  };

  const handleBedStatusChange = async (bedId: string, newStatus: string) => {
    setError(null);
    try {
      await sentinelApi.updateBedStatus(bedId, {
        new_status: newStatus,
        notes: 'Turnover cycle updated from Command Centre',
      });
      if (selectedDeptId) {
        const bedList = await sentinelApi.getBeds({ department_id: selectedDeptId });
        setBeds(bedList.slice(0, 40));
      }
      const sum = await sentinelApi.getOperationsSummary();
      setSummary(sum);
      setDepartments(sum.departments || []);
      setActionBanner(`Updated bed status to ${newStatus}.`);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to update bed status.');
    }
  };

  const handleAssignTaskToMe = async (taskId: string) => {
    if (!user?.id) return;
    setError(null);
    try {
      await sentinelApi.assignTask(taskId, { assigned_user_id: user.id });
      setActionBanner(`Assigned task to ${user.first_name} ${user.last_name}.`);
      await loadData(true);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to assign task.');
    }
  };

  const handleEscalateTask = async (taskId: string) => {
    setError(null);
    try {
      await sentinelApi.escalateTask(taskId, 'Escalated to Department Duty Head from Command Centre');
      setActionBanner('Task escalated to Department Duty Head and recorded in hospital audit log.');
      await loadData(true);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to escalate task.');
    }
  };

  const handleResolveTask = async () => {
    if (!selectedTaskForResolve || !resolveActionNote.trim()) return;
    setIsResolvingTask(true);
    setError(null);
    try {
      await sentinelApi.resolveTask(selectedTaskForResolve.id, {
        action_note: resolveActionNote.trim(),
        proof_reference_id: resolveProofRef.trim() || undefined,
      });
      setSelectedTaskForResolve(null);
      setResolveActionNote('');
      setResolveProofRef('');
      setActionBanner('Workflow task completed with resolution evidence and dependent tasks evaluated.');
      await loadData(true);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Unable to resolve task.');
    } finally {
      setIsResolvingTask(false);
    }
  };

  const handleAcknowledgeAlert = async () => {
    if (!selectedAlertForAck || !ackActionText.trim()) return;
    setIsSubmittingAck(true);
    setError(null);
    try {
      await sentinelApi.acknowledgeSafetyAlert(selectedAlertForAck.id, {
        action_taken: ackActionText.trim(),
      });
      setSelectedAlertForAck(null);
      setAckActionText('');
      setActionBanner('Safety surveillance alert acknowledged with clinical bedside intervention.');
      await loadData(true);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to acknowledge safety alert.');
    } finally {
      setIsSubmittingAck(false);
    }
  };

  const handleChecklistToggle = async (caseId: string, field: string, currentValue: boolean) => {
    setError(null);
    try {
      await sentinelApi.updateSurgicalChecklist(caseId, {
        [field]: !currentValue,
      });
      const surg = await sentinelApi.getSurgeries();
      setSurgeries(surg);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to update surgery checklist.');
    }
  };

  if (!hasAccess) {
    return (
      <div className="max-w-xl mx-auto mt-16 p-6 bg-white rounded-2xl border border-rose-200 shadow-sm text-center space-y-2">
        <ShieldAlert className="w-8 h-8 text-rose-600 mx-auto" />
        <h2 className="text-base font-bold text-slate-900">Access Restricted</h2>
        <p className="text-xs text-slate-600">
          Hospital Operations Command Centre is limited to authorized administrative and clinical staff roles (ADMIN, DOCTOR, NURSE).
        </p>
      </div>
    );
  }

  if (isLoading && !summary) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[60vh] space-y-4">
        <div className="w-10 h-10 border-3 border-teal-600 border-t-transparent rounded-full animate-spin" />
        <p className="text-sm font-medium text-slate-500 dark:text-slate-400">Loading MediVora Sentinel 300-Bed Operational Command Centre...</p>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* Top Banner & Control Bar — Midnight Navy */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 bg-[#0F172A] text-white p-6 rounded-xl shadow-sm border border-slate-800">
        <div>
          <div className="flex items-center gap-2">
            <span className="px-2.5 py-0.5 rounded-full text-xs font-bold uppercase tracking-wider bg-teal-500/20 text-teal-200 border border-teal-400/30 flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-emerald-400" />
              Live Hospital Sentinel
            </span>
            <span className="text-xs text-slate-400 tabular-nums">300-Bed Multi-Specialty Facility</span>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white mt-1">
            Hospital Operations Command Centre
          </h1>
          <p className="text-xs text-slate-300 mt-0.5">
            Real-time capacity orchestration, bottleneck dependency trees, safety surveillance & surgical turnover
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={() => loadData(true)}
            disabled={isRefreshing}
            className="flex items-center gap-2 px-4 py-2 bg-teal-600 hover:bg-teal-700 active:scale-95 text-white text-xs font-semibold rounded-lg shadow-xs transition-all disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
            Refresh Telemetry
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-rose-800 dark:text-rose-200 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0" />
            <span>{error}</span>
          </div>
          <button onClick={() => loadData()} className="font-semibold underline">Retry</button>
        </div>
      )}

      {actionBanner && (
        <div className="p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-200 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
            <span>{actionBanner}</span>
          </div>
          <button onClick={() => setActionBanner(null)} className="font-semibold underline">Dismiss</button>
        </div>
      )}

      {/* High-Level Command KPIs */}
      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
          <div className="ui-surface p-4 rounded-xl">
            <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 text-xs font-medium">
              <span>Total Beds</span>
              <Bed className="w-4 h-4 text-slate-400" />
            </div>
            <div className="text-2xl font-bold text-slate-900 dark:text-slate-100 mt-2 tabular-nums">{summary.total_beds}</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">Full multi-wing capacity</div>
          </div>

          <div className="ui-surface p-4 rounded-xl">
            <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 text-xs font-medium">
              <span>Occupancy Rate</span>
              <TrendingUp className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            </div>
            <div className="text-2xl font-bold text-blue-600 dark:text-blue-400 mt-2 tabular-nums">{summary.occupancy_rate}%</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 tabular-nums">{summary.occupied_beds} occupied / {summary.available_beds} free</div>
          </div>

          <div className="ui-surface p-4 rounded-xl border-amber-200/80 dark:border-amber-800/60 bg-amber-50/30 dark:bg-amber-950/20">
            <div className="flex items-center justify-between text-amber-700 dark:text-amber-300 text-xs font-medium">
              <span>Bed Cleaning</span>
              <RefreshCw className="w-4 h-4 text-amber-600 dark:text-amber-400" />
            </div>
            <div className="text-2xl font-bold text-amber-700 dark:text-amber-300 mt-2 tabular-nums">{summary.cleaning_beds}</div>
            <div className="text-[11px] text-amber-700/80 dark:text-amber-400/80 mt-0.5">Housekeeping in turnover</div>
          </div>

          <div className="ui-surface p-4 rounded-xl border-rose-200/80 dark:border-rose-800/60 bg-rose-50/30 dark:bg-rose-950/20">
            <div className="flex items-center justify-between text-rose-700 dark:text-rose-300 text-xs font-medium">
              <span>Critical Safety Alerts</span>
              <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400" />
            </div>
            <div className="text-2xl font-bold text-rose-700 dark:text-rose-300 mt-2 tabular-nums">{summary.critical_unacknowledged_alerts}</div>
            <div className="text-[11px] text-rose-600 dark:text-rose-400 mt-0.5">NEWS2 / Critical Lab Panics</div>
          </div>

          <div className="ui-surface p-4 rounded-xl">
            <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 text-xs font-medium">
              <span>ED Boarding Wait</span>
              <Clock className="w-4 h-4 text-amber-600 dark:text-amber-400" />
            </div>
            <div className="text-2xl font-bold text-amber-700 dark:text-amber-400 mt-2 tabular-nums">{summary.ed_admissions_pending_bed}</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">Patients pending bed assign</div>
          </div>

          <div className="ui-surface p-4 rounded-xl">
            <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 text-xs font-medium">
              <span>Delayed Surgeries</span>
              <Scissors className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            </div>
            <div className="text-2xl font-bold text-teal-700 dark:text-teal-400 mt-2 tabular-nums">{summary.delayed_surgeries_count}</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">Awaiting checklist/PACU</div>
          </div>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        <button
          onClick={() => setActiveTab('overview')}
          className={`px-4 py-2 text-xs font-bold rounded-lg transition-all ${
            activeTab === 'overview'
              ? 'bg-teal-600 text-white shadow-xs'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          Census & Department Bed Grid
        </button>
        <button
          onClick={() => setActiveTab('bottlenecks')}
          className={`px-4 py-2 text-xs font-bold rounded-lg transition-all flex items-center gap-1.5 ${
            activeTab === 'bottlenecks'
              ? 'bg-teal-600 text-white shadow-xs'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          Dependency Bottlenecks
          {bottlenecks.length > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-amber-100 text-amber-800 font-bold tabular-nums">
              {bottlenecks.length}
            </span>
          )}
        </button>
        <button
          onClick={() => setActiveTab('safety')}
          className={`px-4 py-2 text-xs font-bold rounded-lg transition-all flex items-center gap-1.5 ${
            activeTab === 'safety'
              ? 'bg-teal-600 text-white shadow-xs'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          Safety Surveillance (NEWS2)
          {safetyAlerts.filter(a => a.status === 'ACTIVE').length > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-rose-100 text-rose-800 font-bold tabular-nums">
              {safetyAlerts.filter(a => a.status === 'ACTIVE').length}
            </span>
          )}
        </button>
        <button
          onClick={() => setActiveTab('surgery')}
          className={`px-4 py-2 text-xs font-bold rounded-lg transition-all flex items-center gap-1.5 ${
            activeTab === 'surgery'
              ? 'bg-teal-600 text-white shadow-xs'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          Surgical Readiness (OR-01 - 08)
          <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-teal-100 text-teal-800 font-bold tabular-nums">
            {surgeries.length}
          </span>
        </button>
        <button
          onClick={() => setActiveTab('discharge')}
          className={`px-4 py-2 text-xs font-bold rounded-lg transition-all flex items-center gap-1.5 ${
            activeTab === 'discharge'
              ? 'bg-teal-600 text-white shadow-xs'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          Discharge & Revenue Integrity
        </button>
        <button
          onClick={() => setActiveTab('care-companion')}
          className={`px-4 py-2 text-xs font-bold rounded-lg transition-all flex items-center gap-1.5 ${
            activeTab === 'care-companion'
              ? 'bg-teal-600 text-white shadow-xs'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          <PhoneCall className="w-3.5 h-3.5" />
          Care Escalations & Outbox DLQ
          {(careEscalations.filter(e => e.status !== 'RESOLVED').length + dlqNotifications.length) > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-rose-100 text-rose-800 font-bold tabular-nums">
              {careEscalations.filter(e => e.status !== 'RESOLVED').length + dlqNotifications.length}
            </span>
          )}
        </button>
        <button
          onClick={() => setActiveTab('predictive-care-gaps')}
          className={`px-4 py-2 text-xs font-bold rounded-lg transition-all flex items-center gap-1.5 ${
            activeTab === 'predictive-care-gaps'
              ? 'bg-blue-600 text-white shadow-xs'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" />
          Predictive Risk &amp; Care Gaps
          <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-blue-100 text-blue-800 font-bold">
            Phase 5
          </span>
        </button>
      </div>

      {/* TAB 1: OVERVIEW & DEPARTMENT BED GRID */}
      {activeTab === 'overview' && (
        <div className="space-y-6">
          <div className="ui-surface p-5 rounded-xl">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">Hospital Department Capacity Matrix</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">Click a department card to inspect individual beds and control turnover state machine</p>
              </div>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setShow3DWingView((prev) => !prev)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200 transition-colors"
                >
                  <Box className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                  <span>{show3DWingView ? 'Hide 3D Wing View (2D Only)' : 'Optional 3D Wing View'}</span>
                </button>
                <span className="text-xs text-slate-400 tabular-nums">{departments.length} Operating Departments</span>
              </div>
            </div>

            {show3DWingView && departments.length > 0 && (
              <div className="mb-5">
                <React.Suspense
                  fallback={
                    <div className="p-6 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 text-center text-xs text-slate-500">
                      Loading optional 3D spatial wing twin (2D matrix remains active below)...
                    </div>
                  }
                >
                  <Clinical3DTelemetryStage
                    departments={departments.map((d) => ({
                      department_id: d.department_id || d.id || d.code,
                      department_code: d.code,
                      department_name: d.name,
                      department_type: d.department_type || 'GENERAL',
                      total_capacity: d.total_capacity,
                      occupied_beds: d.occupied_beds,
                      available_beds: d.available_beds,
                      cleaning_beds: d.cleaning_beds,
                      current_occupancy_pct: d.occupancy_rate,
                      projected_24h_pct: d.occupancy_rate,
                      projected_48h_pct: d.occupancy_rate,
                      projected_7d_pct: d.occupancy_rate,
                      surge_risk_level:
                        d.occupancy_rate >= 90
                          ? 'CRITICAL_SURGE'
                          : d.occupancy_rate >= 75
                          ? 'WARNING_ELEVATED'
                          : 'NORMAL',
                    }))}
                  />
                </React.Suspense>
              </div>
            )}

            {departments.length === 0 ? (
              <div className="py-10 text-center space-y-3 border border-dashed border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50/50 dark:bg-slate-800/30">
                <Building2 className="w-8 h-8 text-slate-400 mx-auto" />
                <div className="text-xs text-slate-600 dark:text-slate-300">
                  No hospital departments or beds configured yet for this organization.
                </div>
                <button
                  onClick={handleSeedDemo}
                  disabled={isSeedingDemo}
                  className="px-4 py-2 bg-teal-600 hover:bg-teal-700 text-white text-xs font-semibold rounded-lg shadow-xs disabled:opacity-50"
                >
                  {isSeedingDemo ? 'Initializing Synthetic Hospital...' : 'Initialize 300-Bed Synthetic Demo'}
                </button>
              </div>
            ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {departments.map((dept) => {
                const deptKey = dept.id || dept.department_id || dept.code;
                const isSelected = selectedDeptId === deptKey;
                const isHighOccupancy = dept.occupancy_rate >= 90;
                return (
                  <div
                    key={deptKey}
                    onClick={() => handleSelectDept(deptKey)}
                    className={`cursor-pointer p-4 rounded-xl border transition-all ${
                      isSelected
                        ? 'border-teal-600 bg-teal-50/40 dark:bg-teal-950/30 shadow-xs ring-1 ring-teal-500/20'
                        : 'border-slate-200 dark:border-slate-800 hover:border-teal-400 dark:hover:border-teal-700 hover:shadow-xs bg-white dark:bg-slate-900'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                          {dept.code}
                        </span>
                        <h4 className="text-xs font-bold text-slate-800 dark:text-slate-100">{dept.name}</h4>
                      </div>
                      <span className={`text-xs font-extrabold tabular-nums ${isHighOccupancy ? 'text-rose-600 dark:text-rose-400' : 'text-slate-700 dark:text-slate-200'}`}>
                        {dept.occupancy_rate}%
                      </span>
                    </div>

                    {/* Department Capacity Bar */}
                    <div className="w-full bg-slate-100 dark:bg-slate-800 h-2 rounded-full overflow-hidden mt-3">
                      <div
                        className={`h-full rounded-full transition-all ${
                          isHighOccupancy ? 'bg-rose-500' : dept.occupancy_rate > 75 ? 'bg-amber-500' : 'bg-teal-600'
                        }`}
                        style={{ width: `${Math.min(dept.occupancy_rate, 100)}%` }}
                      />
                    </div>

                    <div className="grid grid-cols-4 gap-1 text-[11px] text-center mt-3 pt-2 border-t border-slate-200 dark:border-slate-800 tabular-nums">
                      <div>
                        <div className="font-bold text-slate-900 dark:text-slate-100">{dept.occupied_beds}</div>
                        <div className="text-[10px] text-slate-400">Occupied</div>
                      </div>
                      <div>
                        <div className="font-bold text-emerald-700 dark:text-emerald-400">{dept.available_beds}</div>
                        <div className="text-[10px] text-slate-400">Available</div>
                      </div>
                      <div>
                        <div className="font-bold text-amber-700 dark:text-amber-400">{dept.cleaning_beds}</div>
                        <div className="text-[10px] text-slate-400">Cleaning</div>
                      </div>
                      <div>
                        <div className="font-bold text-blue-600 dark:text-blue-400">{dept.reserved_beds}</div>
                        <div className="text-[10px] text-slate-400">Reserved</div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
            )}
          </div>

          {/* Department Bed Turnover Drawer */}
          {selectedDeptId && (
            <div className="ui-surface p-5 rounded-xl border-teal-300 dark:border-teal-800 shadow-sm">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Bed className="w-5 h-5 text-teal-600 dark:text-teal-400" />
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">
                    Live Beds: {departments.find(d => (d.id || d.department_id) === selectedDeptId)?.name}
                  </h3>
                  <span className="text-xs text-slate-400">Turnover State Machine Controls</span>
                </div>
                <button
                  onClick={() => setSelectedDeptId(null)}
                  className="text-xs text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 font-semibold"
                >
                  Close Grid
                </button>
              </div>

              {isLoadingBeds ? (
                <div className="py-8 text-center text-xs text-slate-400">Loading beds...</div>
              ) : beds.length === 0 ? (
                <div className="py-8 text-center text-xs text-slate-400">No beds configured in this department.</div>
              ) : (
                <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
                  {beds.map((b) => {
                    const st = b.current_status || (b.status as any) || 'AVAILABLE';
                    const statusColor =
                      st === 'AVAILABLE' ? 'border-emerald-200 dark:border-emerald-800 bg-emerald-50/40 dark:bg-emerald-950/20 text-emerald-800 dark:text-emerald-200' :
                      st === 'OCCUPIED' ? 'border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/60 text-slate-900 dark:text-slate-100' :
                      st === 'DISCHARGED_CLEANING' ? 'border-amber-200 dark:border-amber-800 bg-amber-50/50 dark:bg-amber-950/20 text-amber-800 dark:text-amber-200' :
                      st === 'CLEANED_READY' ? 'border-blue-200 dark:border-blue-800 bg-blue-50/50 dark:bg-blue-950/20 text-blue-800 dark:text-blue-200' :
                      'border-teal-200 dark:border-teal-800 bg-teal-50/50 dark:bg-teal-950/20 text-teal-800 dark:text-teal-200';

                    return (
                      <div key={b.id} className={`p-3 rounded-xl border ${statusColor} space-y-2`}>
                        <div className="flex items-center justify-between">
                          <span className="font-bold text-xs tabular-nums">{b.bed_number}</span>
                          <span className="text-[10px] font-extrabold uppercase px-1.5 py-0.2 rounded bg-white/80 dark:bg-slate-900/80 shadow-2xs">
                            {st}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-600 dark:text-slate-300 truncate">
                          {b.patient_name || b.current_patient_name || 'Empty'}
                        </div>

                        {/* Lifecycle transition quick actions */}
                        <div className="pt-2 border-t border-slate-200/60 dark:border-slate-700/60 flex items-center justify-between text-[10px]">
                          {st === 'OCCUPIED' && (
                            <button
                              onClick={() => handleBedStatusChange(b.id, 'DISCHARGED_CLEANING')}
                              className="w-full py-1 rounded-lg bg-amber-600 text-white font-semibold hover:bg-amber-700"
                            >
                              Discharge & Clean
                            </button>
                          )}
                          {st === 'DISCHARGED_CLEANING' && (
                            <button
                              onClick={() => handleBedStatusChange(b.id, 'CLEANED_READY')}
                              className="w-full py-1 rounded-lg bg-blue-600 text-white font-semibold hover:bg-blue-700"
                            >
                              Mark Ready
                            </button>
                          )}
                          {st === 'CLEANED_READY' && (
                            <button
                              onClick={() => handleBedStatusChange(b.id, 'AVAILABLE')}
                              className="w-full py-1 rounded-lg bg-emerald-600 text-white font-semibold hover:bg-emerald-700"
                            >
                              Release Bed
                            </button>
                          )}
                          {st === 'AVAILABLE' && (
                            <button
                              onClick={() => handleBedStatusChange(b.id, 'RESERVED')}
                              className="w-full py-1 rounded-lg bg-teal-600 text-white font-semibold hover:bg-teal-700"
                            >
                              Reserve
                            </button>
                          )}
                          {st === 'RESERVED' && (
                            <button
                              onClick={() => handleBedStatusChange(b.id, 'AVAILABLE')}
                              className="w-full py-1 rounded-lg bg-slate-600 text-white font-semibold hover:bg-slate-700"
                            >
                              Cancel Reserve
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: DEPENDENCY BOTTLENECK MATRIX */}
      {activeTab === 'bottlenecks' && (
        <div className="space-y-4">
          <div className="ui-surface p-5 rounded-xl">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                  <AlertOctagon className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                  Hospital Operational Dependency Graph & Bottleneck Chains
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Detects root blocker tasks, overdue minutes, and downstream blocked hospital workflows across departments
                </p>
              </div>
              <span className="text-xs px-2.5 py-1 rounded-full bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 font-bold border border-amber-200 dark:border-amber-800 tabular-nums">
                {bottlenecks.length} Active Blocker Chains
              </span>
            </div>

            {bottlenecks.length === 0 ? (
              <div className="py-12 text-center text-slate-400 text-xs">
                <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2" />
                All hospital workflow task dependencies are currently flowing without critical bottlenecks.
              </div>
            ) : (
              <div className="space-y-3">
                {bottlenecks.map((bn) => (
                  <div
                    key={bn.task_id}
                    className={`p-4 rounded-xl border transition-all ${
                      bn.impact_level === 'CRITICAL'
                        ? 'border-rose-200 dark:border-rose-800 bg-rose-50/30 dark:bg-rose-950/20'
                        : 'border-amber-200 dark:border-amber-800 bg-amber-50/20 dark:bg-amber-950/20'
                    }`}
                  >
                    <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-extrabold uppercase ${
                            bn.impact_level === 'CRITICAL' ? 'bg-rose-100 text-rose-800' : 'bg-amber-100 text-amber-800'
                          }`}>
                            {bn.impact_level} BLOCKER
                          </span>
                          <span className="text-xs font-bold text-slate-900 dark:text-slate-100">{bn.title || bn.task_title}</span>
                          <span className="text-xs text-slate-400">• Dept: {bn.assigned_department || bn.department_name}</span>
                        </div>
                        <div className="flex items-center gap-3 text-xs text-slate-600 dark:text-slate-300">
                          <span>Role Responsible: <strong className="text-slate-800 dark:text-slate-100">{bn.assigned_role}</strong></span>
                          <span className="tabular-nums">Overdue: <strong className="text-rose-600 dark:text-rose-400">{bn.overdue_minutes} minutes</strong></span>
                        </div>
                      </div>

                      <div className="text-right">
                        <span className="text-xs font-semibold text-slate-500 dark:text-slate-400 tabular-nums">
                          Blocked Workflows ({bn.downstream_blocked_workflows.length}):
                        </span>
                        <div className="flex flex-wrap gap-1 mt-1 justify-end">
                          {bn.downstream_blocked_workflows.map((wf, idx) => (
                            <span key={idx} className="px-2 py-0.5 rounded text-[10px] font-medium bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                              {wf}
                            </span>
                          ))}
                        </div>
                      </div>
                    </div>

                    <div className="mt-3 pt-3 border-t border-slate-200/60 dark:border-slate-800 flex items-center justify-between">
                      <div className="text-xs text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                        <Sparkles className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400 shrink-0" />
                        <span>Recommended Resolution: <strong>{bn.suggested_resolution_action}</strong></span>
                      </div>
                      <button
                        onClick={() => handleEscalateTask(bn.task_id)}
                        className="px-3 py-1 bg-slate-900 hover:bg-slate-800 dark:bg-teal-600 dark:hover:bg-teal-700 text-white text-[11px] font-semibold rounded-lg"
                      >
                        Escalate to Duty Head
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Workflow Task Ownership, Reassignment & Evidence Resolution Queue */}
          <div className="ui-surface p-5 rounded-xl">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                  <UserCheck className="w-4 h-4 text-teal-600 dark:text-teal-400" />
                  Operational Workflow Tasks & Ownership Queue
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Assign ownership, trigger SLA escalation, and close tasks with verified resolution evidence
                </p>
              </div>
              <span className="text-xs px-2.5 py-1 rounded-full bg-teal-50 dark:bg-teal-950/50 text-teal-700 dark:text-teal-300 font-bold border border-teal-200 dark:border-teal-800 tabular-nums">
                {workflowTasks.filter(t => t.status !== 'COMPLETED' && t.status !== 'CANCELLED').length} Unresolved
              </span>
            </div>

            {workflowTasks.length === 0 ? (
              <div className="py-8 text-center text-slate-400 text-xs">
                No operational workflow tasks recorded.
              </div>
            ) : (
              <div className="space-y-3">
                {workflowTasks.map((task) => {
                  const isDone = task.status === 'COMPLETED' || task.status === 'CANCELLED';
                  return (
                    <div
                      key={task.id}
                      data-testid={`workflow-task-${task.id}`}
                      className={`p-4 rounded-xl border flex flex-col md:flex-row md:items-center justify-between gap-3 ${
                        isDone ? 'border-emerald-200 dark:border-emerald-800 bg-emerald-50/20 dark:bg-emerald-950/20' : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900'
                      }`}
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-extrabold uppercase ${
                            task.status === 'COMPLETED' ? 'bg-emerald-100 text-emerald-800' :
                            task.status === 'ESCALATED' ? 'bg-rose-100 text-rose-800' :
                            task.status === 'BLOCKED' ? 'bg-amber-100 text-amber-800' :
                            'bg-blue-100 text-blue-800'
                          }`}>
                            {task.status}
                          </span>
                          <span className="text-xs font-bold text-slate-900 dark:text-slate-100">{task.title}</span>
                          {task.patient_name && (
                            <span className="text-[11px] text-slate-500 dark:text-slate-400">• {task.patient_name}</span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-600 dark:text-slate-300 flex flex-wrap items-center gap-3 tabular-nums">
                          <span>Role: <strong>{task.assigned_role}</strong></span>
                          <span>Assignee: <strong>{task.assigned_user_name || 'Unassigned'}</strong></span>
                          <span>SLA: {task.sla_minutes}m {task.is_overdue && !isDone ? `(${task.overdue_minutes}m overdue)` : ''}</span>
                        </div>
                        {task.blocking_reason && (
                          <div className="text-[11px] text-amber-700 dark:text-amber-400">{task.blocking_reason}</div>
                        )}
                      </div>

                      {!isDone && (
                        <div className="flex flex-wrap items-center gap-2 shrink-0">
                          <button
                            onClick={() => handleAssignTaskToMe(task.id)}
                            className="px-2.5 py-1.5 text-[11px] font-semibold bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 rounded-lg"
                          >
                            Assign to Me
                          </button>
                          {task.status !== 'ESCALATED' && (
                            <button
                              onClick={() => handleEscalateTask(task.id)}
                              className="px-2.5 py-1.5 text-[11px] font-semibold bg-amber-600 hover:bg-amber-700 text-white rounded-lg"
                            >
                              Escalate
                            </button>
                          )}
                          <button
                            onClick={() => {
                              setSelectedTaskForResolve(task);
                              setResolveActionNote('');
                              setResolveProofRef('');
                            }}
                            className="px-3 py-1.5 text-[11px] font-semibold bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg"
                          >
                            Resolve Task
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: HIGH-RISK SAFETY SURVEILLANCE */}
      {activeTab === 'safety' && (
        <div className="space-y-4">
          <div className="ui-surface p-5 rounded-xl">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 text-rose-600 dark:text-rose-400" />
                  Deteriorating Patient Safety Surveillance & NEWS2 Triggers
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Automated clinical early-warning detection, sepsis triggers, and physician bedside review acknowledgement
                </p>
              </div>
              <span className="text-xs text-slate-400">Physician-in-the-Loop Protocol</span>
            </div>

            {safetyAlerts.length === 0 ? (
              <div className="py-12 text-center text-slate-400 text-xs">
                <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2" />
                No active deteriorating patient safety alerts recorded at this time.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {safetyAlerts.map((alt) => {
                  const isCrit = alt.severity === 'CRITICAL';
                  const isAck = alt.status === 'ACKNOWLEDGED' || alt.status === 'RESOLVED';
                  return (
                    <div
                      key={alt.id}
                      className={`p-4 rounded-xl border transition-all ${
                        isAck
                          ? 'border-slate-200 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/50 opacity-85'
                          : isCrit
                          ? 'border-2 border-rose-400 dark:border-rose-700 bg-rose-50/30 dark:bg-rose-950/30 shadow-xs'
                          : 'border-2 border-amber-300 dark:border-amber-700 bg-amber-50/30 dark:bg-amber-950/20'
                      }`}
                    >
                      <div className="flex items-start justify-between">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className={`px-2 py-0.5 rounded text-[10px] font-extrabold uppercase ${
                              isCrit ? 'bg-rose-100 text-rose-800' : 'bg-amber-100 text-amber-800'
                            }`}>
                              {alt.severity}
                            </span>
                            <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">{alt.patient_name}</h4>
                            <span className="text-[11px] text-slate-400 font-mono">MRN: {alt.patient_mrn}</span>
                          </div>
                          <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 mt-1">
                            {alt.alert_category.replace(/_/g, ' ')}
                          </div>
                        </div>

                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          isAck ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'
                        }`}>
                          {alt.status}
                        </span>
                      </div>

                      {/* Trigger Features */}
                      <div className="mt-3 bg-white/90 dark:bg-slate-900/90 p-2.5 rounded-lg border border-slate-200/80 dark:border-slate-700 text-xs text-slate-600 dark:text-slate-300 space-y-1">
                        <div className="font-semibold text-slate-800 dark:text-slate-100 flex items-center justify-between">
                          <span>Clinical Trigger Vitals / Labs:</span>
                          {alt.risk_score && <span className="text-rose-600 dark:text-rose-400 tabular-nums">Risk Score: {alt.risk_score}</span>}
                        </div>
                        <div className="grid grid-cols-2 gap-2 text-[11px] tabular-nums">
                          {Object.entries(alt.trigger_features || {}).map(([k, v]) => (
                            <div key={k} className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-0.5">
                              <span className="capitalize">{k.replace(/_/g, ' ')}:</span>
                              <strong className="text-slate-900 dark:text-slate-100">{String(v)}</strong>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Action status */}
                      <div className="mt-3 pt-2 border-t border-slate-200/60 dark:border-slate-800 flex items-center justify-between text-xs">
                        <div className="text-slate-500 dark:text-slate-400 text-[11px]">
                          {alt.acknowledged_at ? (
                            <span>Ack: <strong>{alt.action_taken}</strong></span>
                          ) : (
                            <span className="text-rose-600 dark:text-rose-400 font-semibold">Requires Bedside Assessment</span>
                          )}
                        </div>

                        {!isAck && (
                          <button
                            onClick={() => setSelectedAlertForAck(alt)}
                            className="px-3 py-1.5 bg-rose-600 hover:bg-rose-700 active:scale-95 text-white text-xs font-semibold rounded-lg shadow-xs"
                          >
                            Bedside Review & Ack
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 4: SURGICAL THEATRE READINESS */}
      {activeTab === 'surgery' && (
        <div className="space-y-4">
          <div className="ui-surface p-5 rounded-xl">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                  <Scissors className="w-4 h-4 text-teal-600 dark:text-teal-400" />
                  Operating Theatre (OR-01 - 08) 5-Point Readiness Engine
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Pre-operative dependency checks preventing costly surgical cancellations and turnaround delays
                </p>
              </div>
              <span className="text-xs px-2 py-1 rounded bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 font-bold border border-teal-200 dark:border-teal-800">
                8 Theatre Suites
              </span>
            </div>

            <div className="space-y-4">
              {surgeries.map((surg) => (
                <div
                  key={surg.id}
                  className={`p-4 rounded-xl border transition-all ${
                    surg.is_ready_for_wheel_in
                      ? 'border-emerald-200 dark:border-emerald-800 bg-emerald-50/20 dark:bg-emerald-950/20'
                      : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900'
                  }`}
                >
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded text-xs font-bold bg-teal-100 dark:bg-teal-950/70 text-teal-800 dark:text-teal-300">
                          {surg.theatre_number}
                        </span>
                        <h4 className="text-sm font-bold text-slate-900 dark:text-slate-100">{surg.procedure_name}</h4>
                        <span className="text-xs text-slate-400">• Patient: {surg.patient_name} (MRN: {surg.patient_mrn})</span>
                      </div>
                      <div className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                        Surgeon: <strong className="text-slate-800 dark:text-slate-100">{surg.lead_surgeon_name}</strong> |
                        Anesthesiologist: <strong className="text-slate-800 dark:text-slate-100">{surg.anesthesiologist_name || 'Assigned on call'}</strong>
                      </div>
                    </div>

                    <div className="flex items-center gap-3">
                      <div className="text-right">
                        <div className="text-xs font-bold text-slate-800 dark:text-slate-200 tabular-nums">Readiness: {surg.readiness_percentage}%</div>
                        <div className="w-24 bg-slate-200 dark:bg-slate-700 h-1.5 rounded-full overflow-hidden mt-1">
                          <div
                            className={`h-full ${surg.is_ready_for_wheel_in ? 'bg-emerald-500' : 'bg-teal-600'}`}
                            style={{ width: `${surg.readiness_percentage}%` }}
                          />
                        </div>
                      </div>

                      <span className={`px-2.5 py-1 rounded-full text-xs font-bold ${
                        surg.is_ready_for_wheel_in
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-amber-100 text-amber-800'
                      }`}>
                        {surg.is_ready_for_wheel_in ? 'Ready for Wheel-in' : 'Pending Checklist'}
                      </span>
                    </div>
                  </div>

                  {/* 5-Point Interactive Checklist */}
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 mt-4 pt-3 border-t border-slate-200 dark:border-slate-800">
                    {[
                      { key: 'consent_verified', label: '1. Surgical Consent', value: surg.consent_verified },
                      { key: 'preop_labs_verified', label: '2. Pre-op Labs', value: surg.preop_labs_verified },
                      { key: 'anesthesia_cleared', label: '3. Anesthesia Clearance', value: surg.anesthesia_cleared },
                      { key: 'equipment_sterilized', label: '4. Equipment Sterile', value: surg.equipment_sterilized },
                      { key: 'postop_pacu_bed_reserved', label: '5. PACU Recovery Bed', value: surg.postop_pacu_bed_reserved },
                    ].map((item) => (
                      <button
                        key={item.key}
                        onClick={() => handleChecklistToggle(surg.id, item.key, item.value)}
                        className={`p-2 rounded-lg text-left text-xs font-medium border flex items-center justify-between transition-all ${
                          item.value
                            ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                            : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-slate-300'
                        }`}
                      >
                        <span className="text-[11px] font-semibold">{item.label}</span>
                        {item.value ? (
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                        ) : (
                          <XCircle className="w-3.5 h-3.5 text-slate-300 dark:text-slate-600 shrink-0" />
                        )}
                      </button>
                    ))}
                  </div>

                  {surg.missing_dependencies.length > 0 && (
                    <div className="mt-2 text-[11px] text-amber-700 dark:text-amber-400 flex items-center gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                      <span>Missing before incision: <strong>{surg.missing_dependencies.join(', ')}</strong></span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 5: DISCHARGE & REVENUE INTEGRITY */}
      {activeTab === 'discharge' && (
        <div className="space-y-6">
          {/* Discharge Pipeline */}
          <div className="ui-surface p-5 rounded-xl">
            <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 mb-1">6-Stage Patient Discharge Flow</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
              Eliminates the 4-hour morning discharge bottleneck through sequential sign-offs
            </p>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300 font-bold uppercase text-[10px] border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="py-2.5 px-3">Patient</th>
                    <th className="py-2.5 px-3">Bed</th>
                    <th className="py-2.5 px-3">Doctor Sign-off</th>
                    <th className="py-2.5 px-3">Med Rec</th>
                    <th className="py-2.5 px-3">Pharmacy</th>
                    <th className="py-2.5 px-3">Patient Ack</th>
                    <th className="py-2.5 px-3">Cleaning</th>
                    <th className="py-2.5 px-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {dischargePipeline.map((dp) => (
                    <tr key={dp.patient_id} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
                      <td className="py-3 px-3 font-bold text-slate-900 dark:text-slate-100">{dp.patient_name}</td>
                      <td className="py-3 px-3 text-slate-600 dark:text-slate-300 tabular-nums">{dp.bed_number} ({dp.department_name})</td>
                      <td className="py-3 px-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${dp.doctor_approval_done ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 dark:bg-slate-800 text-slate-500'}`}>
                          {dp.doctor_approval_done ? 'Approved' : 'Pending'}
                        </span>
                      </td>
                      <td className="py-3 px-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${dp.med_reconciliation_done ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 dark:bg-slate-800 text-slate-500'}`}>
                          {dp.med_reconciliation_done ? 'Reconciled' : 'Pending'}
                        </span>
                      </td>
                      <td className="py-3 px-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${dp.pharmacy_dispense_done ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 dark:bg-slate-800 text-slate-500'}`}>
                          {dp.pharmacy_dispense_done ? 'Dispensed' : 'Pending'}
                        </span>
                      </td>
                      <td className="py-3 px-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${dp.instructions_acknowledged ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 dark:bg-slate-800 text-slate-500'}`}>
                          {dp.instructions_acknowledged ? 'Signed' : 'Awaiting'}
                        </span>
                      </td>
                      <td className="py-3 px-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${dp.bed_cleaning_dispatched ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 dark:bg-slate-800 text-slate-500'}`}>
                          {dp.bed_cleaning_dispatched ? 'Dispatched' : 'Queued'}
                        </span>
                      </td>
                      <td className="py-3 px-3">
                        <span className="font-bold text-teal-700 dark:text-teal-400">{dp.discharge_status}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Revenue Integrity Cases */}
          <div className="ui-surface p-5 rounded-xl">
            <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 mb-1 flex items-center gap-2">
              <DollarSign className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              Insurance Pre-Authorization & Clinical Documentation Integrity
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
              Real-time audit preventing retrospective insurance claim denials before patient departure
            </p>

            <div className="space-y-3">
              {revenueCases.map((rc) => (
                <div key={rc.id} className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">{rc.patient_name}</h4>
                      <span className="text-xs text-slate-400">• Insurer: {rc.insurance_provider || 'Self-Pay / In Review'}</span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-extrabold bg-blue-50 dark:bg-blue-950/60 text-blue-800 dark:text-blue-300">
                        Pre-Auth: {rc.preauth_status}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {rc.flagged_issues.map((iss, i) => (
                        <span key={i} className="px-2 py-0.5 rounded text-[10px] font-medium bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800 flex items-center gap-1">
                          <AlertTriangle className="w-3 h-3 text-amber-600" />
                          {iss}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="text-right">
                    <div className="text-xs text-slate-400">Estimated Case Value</div>
                    <div className="text-sm font-bold text-slate-900 dark:text-slate-100 tabular-nums">${rc.estimated_amount.toLocaleString()}</div>
                    <div className="mt-1 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                      Documentation: {rc.documentation_status}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Care Companion Escalations & Outbox DLQ Tab */}
      {activeTab === 'care-companion' && (
        <div className="space-y-6">
          {/* Header Banner — Midnight Navy */}
          <div className="bg-[#0F172A] border border-slate-800 p-6 rounded-xl text-white shadow-sm">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-300">
                  <ShieldCheck className="w-4 h-4 text-teal-400" />
                  Unified Operations Surveillance
                </div>
                <h2 className="text-lg font-bold text-white mt-1">
                  Care Companion Escalations & Outbox Dead-Letter Queue (DLQ)
                </h2>
                <p className="text-xs text-slate-300 mt-1 max-w-2xl">
                  Real-time clinician surveillance of Teach-Back comprehension deficits, post-discharge recovery red flags, symptom elevations, and failed outbox delivery retry workflows.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => loadData(true)}
                  disabled={isRefreshing}
                  className="px-3 py-2 bg-white/10 hover:bg-white/20 active:scale-95 text-white text-xs font-semibold rounded-lg border border-white/20 flex items-center gap-1.5 transition-all"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
                  Refresh Queue
                </button>
              </div>
            </div>

            {/* Quick Metrics */}
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-6">
              <div className="bg-slate-800/80 p-3.5 rounded-xl border border-slate-700">
                <span className="text-[11px] font-medium text-slate-300">Total Escalations</span>
                <div className="text-2xl font-black text-white mt-0.5 tabular-nums">{careEscalations.length}</div>
                <span className="text-[10px] text-slate-400">Active in hospital system</span>
              </div>
              <div className="bg-rose-500/20 p-3.5 rounded-xl border border-rose-500/30">
                <span className="text-[11px] font-medium text-rose-200">Critical / High Severity</span>
                <div className="text-2xl font-black text-rose-100 mt-0.5 tabular-nums">
                  {careEscalations.filter((e) => e.status !== 'RESOLVED' && (e.severity === 'CRITICAL' || e.severity === 'HIGH')).length}
                </div>
                <span className="text-[10px] text-rose-200/80">Requiring urgent clinician action</span>
              </div>
              <div className="bg-amber-500/20 p-3.5 rounded-xl border border-amber-500/30">
                <span className="text-[11px] font-medium text-amber-200">Comprehension Deficits</span>
                <div className="text-2xl font-black text-amber-100 mt-0.5 tabular-nums">
                  {careEscalations.filter((e) => e.escalation_type === 'COMPREHENSION_DEFICIT' && e.status !== 'RESOLVED').length}
                </div>
                <span className="text-[10px] text-amber-200/80">Failed Teach-Back verification</span>
              </div>
              <div className="bg-blue-500/20 p-3.5 rounded-xl border border-blue-500/30">
                <span className="text-[11px] font-medium text-blue-200">Outbox DLQ Failures</span>
                <div className="text-2xl font-black text-blue-100 mt-0.5 tabular-nums">{dlqNotifications.length}</div>
                <span className="text-[10px] text-blue-200/80">Automated dispatch exhausted</span>
              </div>
            </div>
          </div>

          {/* Active Care Escalations Queue */}
          <div className="ui-surface p-5 rounded-xl space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                  <AlertOctagon className="w-4 h-4 text-rose-600 dark:text-rose-400" />
                  Clinical Escalations Queue ({careEscalations.filter((e) => e.status !== 'RESOLVED').length} Active)
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Escalated patient events requiring nurse navigation, telephone outreach, or bedside physician review.
                </p>
              </div>

              {/* Filters */}
              <div className="flex items-center gap-2">
                <select
                  value={escalationFilter}
                  onChange={(e) => setEscalationFilter(e.target.value as any)}
                  className="text-xs border border-slate-300 dark:border-slate-700 rounded-lg px-2.5 py-1.5 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-teal-600"
                >
                  <option value="ALL">All Categories</option>
                  <option value="COMPREHENSION_DEFICIT">Comprehension Deficit</option>
                  <option value="RECOVERY_RED_FLAG">Recovery Red Flag</option>
                  <option value="SYMPTOM_ELEVATION">Symptom Elevation</option>
                  <option value="OUTBOX_DELIVERY_FAILURE">Outbox Delivery Failure</option>
                </select>

                <select
                  value={escalationStatusFilter}
                  onChange={(e) => setEscalationStatusFilter(e.target.value as any)}
                  className="text-xs border border-slate-300 dark:border-slate-700 rounded-lg px-2.5 py-1.5 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-teal-600"
                >
                  <option value="ALL">All Statuses</option>
                  <option value="OPEN">Open</option>
                  <option value="ACKNOWLEDGED">Acknowledged</option>
                  <option value="RESOLVED">Resolved</option>
                </select>
              </div>
            </div>

            {/* Escalations List */}
            {careEscalations.filter((esc) => {
              if (escalationFilter !== 'ALL' && esc.escalation_type !== escalationFilter) return false;
              if (escalationStatusFilter !== 'ALL' && esc.status !== escalationStatusFilter) return false;
              return true;
            }).length === 0 ? (
              <div className="py-10 text-center text-slate-500">
                <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2 opacity-80" />
                <div className="text-sm font-semibold text-slate-700 dark:text-slate-200">No matching escalations found</div>
                <div className="text-xs text-slate-400 mt-0.5">All clinical escalations for this filter criteria are clear.</div>
              </div>
            ) : (
              <div className="space-y-3">
                {careEscalations
                  .filter((esc) => {
                    if (escalationFilter !== 'ALL' && esc.escalation_type !== escalationFilter) return false;
                    if (escalationStatusFilter !== 'ALL' && esc.status !== escalationStatusFilter) return false;
                    return true;
                  })
                  .map((esc) => {
                    const isCritical = esc.severity === 'CRITICAL' || esc.severity === 'HIGH';
                    return (
                      <div
                        key={esc.id}
                        className={`p-4 rounded-xl border transition-all ${
                          esc.status === 'RESOLVED'
                            ? 'bg-slate-50/70 dark:bg-slate-800/40 border-slate-200 dark:border-slate-800 opacity-75'
                            : isCritical
                            ? 'bg-rose-50/40 dark:bg-rose-950/20 border-rose-200 dark:border-rose-800 shadow-xs'
                            : 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs'
                        } flex flex-col md:flex-row md:items-center justify-between gap-4`}
                      >
                        <div className="space-y-1.5 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-extrabold border ${
                                esc.severity === 'CRITICAL'
                                  ? 'bg-rose-100 text-rose-800 border-rose-300'
                                  : esc.severity === 'HIGH'
                                  ? 'bg-amber-100 text-amber-800 border-amber-300'
                                  : 'bg-blue-100 text-blue-800 border-blue-300'
                              }`}
                            >
                              {esc.severity}
                            </span>
                            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                              {esc.escalation_type}
                            </span>
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-extrabold border ${
                                esc.status === 'RESOLVED'
                                  ? 'bg-emerald-100 text-emerald-800 border-emerald-300'
                                  : esc.status === 'ACKNOWLEDGED'
                                  ? 'bg-amber-100 text-amber-800 border-amber-300'
                                  : 'bg-rose-100 text-rose-800 border-rose-300'
                              }`}
                            >
                              {esc.status}
                            </span>
                            {esc.assigned_role && (
                              <span className="text-[10px] text-slate-500 dark:text-slate-400 font-medium">
                                Assigned: {esc.assigned_role}
                              </span>
                            )}
                          </div>

                          <div className="text-xs font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                            <span>Patient ID: <code className="text-teal-700 dark:text-teal-400 font-mono">{esc.patient_id.slice(0, 8)}</code></span>
                            {esc.patient_instruction_id && (
                              <span className="text-slate-400">• Instruction: <code className="font-mono text-slate-600 dark:text-slate-300">{esc.patient_instruction_id.slice(0, 8)}</code></span>
                            )}
                          </div>

                          <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed font-medium">
                            {esc.reason_summary}
                          </p>

                          <div className="text-[11px] text-slate-400 flex items-center gap-2 pt-0.5 tabular-nums">
                            <span>Created: {new Date(esc.created_at).toLocaleString()}</span>
                            {esc.resolved_at && (
                              <span>• Resolved: {new Date(esc.resolved_at).toLocaleString()}</span>
                            )}
                          </div>
                        </div>

                        {/* Actions */}
                        <div className="flex flex-wrap md:flex-col items-end gap-1.5 justify-end">
                          <button
                            onClick={() => {
                              setSelectedEscalationForOutreach(esc);
                              setSelectedOutboxForOutreach(null);
                              setOutreachOutcome('CONTACT_CONFIRMED_PHONE');
                              setOutreachSummaryNote('');
                              setOutreachResolveEscalation(false);
                            }}
                            className="px-3 py-1.5 text-xs font-semibold bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 hover:bg-teal-100 dark:hover:bg-teal-900/60 rounded-lg flex items-center gap-1.5 transition-colors border border-teal-200 dark:border-teal-800"
                          >
                            <PhoneCall className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400" />
                            Log Outreach
                          </button>

                          {esc.status === 'OPEN' && (
                            <button
                              onClick={() => handleAcknowledgeEscalation(esc.id)}
                              className="px-3 py-1.5 text-xs font-semibold bg-amber-50 text-amber-800 hover:bg-amber-100 rounded-lg flex items-center gap-1.5 transition-colors border border-amber-200"
                            >
                              <CheckCircle2 className="w-3.5 h-3.5 text-amber-700" />
                              Acknowledge
                            </button>
                          )}

                          {esc.status !== 'RESOLVED' && (
                            <button
                              onClick={() => {
                                setSelectedEscalationForResolve(esc);
                                setEscalationResolveNote('');
                              }}
                              className="px-3 py-1.5 text-xs font-semibold bg-emerald-50 text-emerald-800 hover:bg-emerald-100 rounded-lg flex items-center gap-1.5 transition-colors border border-emerald-200"
                            >
                              <Check className="w-3.5 h-3.5 text-emerald-700" />
                              Resolve
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
              </div>
            )}
          </div>

          {/* Outbox Dead-Letter Queue (DLQ) Table */}
          <div className="ui-surface p-5 rounded-xl space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                  <MailWarning className="w-4 h-4 text-blue-600 dark:text-blue-400" />
                  Notification Outbox Dead-Letter Queue (DLQ) ({dlqNotifications.length} Failed Deliveries)
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Critical patient or caregiver notifications that exhausted delivery attempts. Clinicians may re-queue dispatch or conduct direct telephone outreach.
                </p>
              </div>
            </div>

            {dlqNotifications.length === 0 ? (
              <div className="py-8 text-center text-slate-500">
                <CheckCircle2 className="w-7 h-7 text-emerald-500 mx-auto mb-1.5 opacity-80" />
                <div className="text-xs font-semibold text-slate-700 dark:text-slate-200">Dead-Letter Queue is empty</div>
                <div className="text-[11px] text-slate-400 mt-0.5">Zero notification delivery failures recorded.</div>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400 font-semibold bg-slate-50/50 dark:bg-slate-800/50">
                      <th className="py-2.5 px-3">Outbox ID</th>
                      <th className="py-2.5 px-3">Patient ID</th>
                      <th className="py-2.5 px-3">Channel</th>
                      <th className="py-2.5 px-3">Provider</th>
                      <th className="py-2.5 px-3">Attempts</th>
                      <th className="py-2.5 px-3">Status</th>
                      <th className="py-2.5 px-3">Created</th>
                      <th className="py-2.5 px-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                    {dlqNotifications.map((dlq) => (
                      <tr key={dlq.id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/40 transition-colors">
                        <td className="py-3 px-3 font-mono text-teal-700 dark:text-teal-400 font-semibold">
                          {dlq.id.slice(0, 8)}
                        </td>
                        <td className="py-3 px-3 font-mono text-slate-600 dark:text-slate-300">
                          {dlq.patient_id ? dlq.patient_id.slice(0, 8) : '—'}
                        </td>
                        <td className="py-3 px-3">
                          <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                            {dlq.channel}
                          </span>
                        </td>
                        <td className="py-3 px-3 text-slate-600 dark:text-slate-300">
                          {dlq.provider_name}
                        </td>
                        <td className="py-3 px-3 font-bold text-rose-600 dark:text-rose-400 tabular-nums">
                          {dlq.attempt_count} / {dlq.max_attempts}
                        </td>
                        <td className="py-3 px-3">
                          <span className="px-2 py-0.5 rounded text-[10px] font-extrabold bg-rose-100 text-rose-800 border border-rose-300">
                            {dlq.status}
                          </span>
                        </td>
                        <td className="py-3 px-3 text-slate-500 dark:text-slate-400 text-[11px] tabular-nums">
                          {new Date(dlq.created_at).toLocaleString()}
                        </td>
                        <td className="py-3 px-3 text-right">
                          <div className="flex items-center justify-end gap-1.5">
                            <button
                              onClick={() => handleRetryDLQ(dlq.id)}
                              disabled={retryingOutboxId === dlq.id}
                              className="px-2.5 py-1 text-[11px] font-semibold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 hover:bg-blue-100 rounded-lg border border-blue-200 dark:border-blue-800 flex items-center gap-1 transition-colors disabled:opacity-50"
                            >
                              <RefreshCw className={`w-3 h-3 ${retryingOutboxId === dlq.id ? 'animate-spin' : ''}`} />
                              Retry
                            </button>
                            {dlq.patient_id && (
                              <button
                                onClick={() => {
                                  setSelectedOutboxForOutreach(dlq);
                                  setSelectedEscalationForOutreach(null);
                                  setOutreachOutcome('CONTACT_CONFIRMED_PHONE');
                                  setOutreachSummaryNote('');
                                  setOutreachResolveEscalation(false);
                                }}
                                className="px-2.5 py-1 text-[11px] font-semibold bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 hover:bg-teal-100 rounded-lg border border-teal-200 dark:border-teal-800 flex items-center gap-1 transition-colors"
                              >
                                <PhoneCall className="w-3 h-3" />
                                Phone Outreach
                              </button>
                            )}
                          </div>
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

      {/* TAB 7: PREDICTIVE RISK, PROACTIVE CARE GAPS & CAPACITY FORECAST (PHASE 5) */}
      {activeTab === 'predictive-care-gaps' && (
        <SentinelPredictiveCareGapTab />
      )}


      {/* Bedside Review & Acknowledge Modal */}
      {selectedAlertForAck && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-100 space-y-4">
            <div>
              <span className="text-xs font-bold text-rose-600 uppercase tracking-wider">Physician Action Required</span>
              <h3 className="text-base font-bold text-slate-900 mt-1">
                Bedside Review: {selectedAlertForAck.patient_name}
              </h3>
              <p className="text-xs text-slate-500">
                Alert: {selectedAlertForAck.alert_category} (MRN: {selectedAlertForAck.patient_mrn})
              </p>
            </div>

            <div className="bg-slate-50 p-3 rounded-xl border border-slate-200 text-xs text-slate-700">
              <div className="font-semibold text-slate-900 mb-1">Triggering Features:</div>
              {Object.entries(selectedAlertForAck.trigger_features || {}).map(([k, v]) => (
                <div key={k} className="flex justify-between py-0.5">
                  <span className="capitalize">{k.replace(/_/g, ' ')}:</span>
                  <strong className="text-slate-900">{String(v)}</strong>
                </div>
              ))}
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-300">Action Taken / Bedside Orders:</label>
              <textarea
                value={ackActionText}
                onChange={(e) => setAckActionText(e.target.value)}
                placeholder="e.g. Bedside exam conducted. IV saline bolus ordered, repeating lactate in 2 hrs."
                rows={3}
                className="w-full text-xs p-3 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-600"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                onClick={() => setSelectedAlertForAck(null)}
                className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-xl"
              >
                Cancel
              </button>
              <button
                onClick={handleAcknowledgeAlert}
                disabled={!ackActionText.trim() || isSubmittingAck}
                className="px-4 py-2 text-xs font-semibold bg-rose-600 hover:bg-rose-700 active:scale-95 text-white rounded-xl shadow-xs disabled:opacity-50"
              >
                {isSubmittingAck ? 'Recording...' : 'Confirm Bedside Review'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Resolve Workflow Task Modal */}
      {selectedTaskForResolve && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-100 space-y-4">
            <div>
              <span className="text-xs font-bold text-emerald-700 uppercase tracking-wider">Resolution Verification</span>
              <h3 className="text-base font-bold text-slate-900 mt-1">
                Resolve Task: {selectedTaskForResolve.title}
              </h3>
              <p className="text-xs text-slate-500">
                Stage: {selectedTaskForResolve.stage} • Role: {selectedTaskForResolve.assigned_role}
              </p>
            </div>

            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700">Resolution Evidence / Action Taken:</label>
              <textarea
                value={resolveActionNote}
                onChange={(e) => setResolveActionNote(e.target.value)}
                placeholder="Document clinician verification or operational completion evidence..."
                rows={3}
                className="w-full text-xs p-3 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
              />
              <label className="text-xs font-bold text-slate-700 block">Reference ID (Optional):</label>
              <input
                type="text"
                value={resolveProofRef}
                onChange={(e) => setResolveProofRef(e.target.value)}
                placeholder="e.g. PHARM-CLR-104"
                className="w-full text-xs p-2.5 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                onClick={() => setSelectedTaskForResolve(null)}
                className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-xl"
              >
                Cancel
              </button>
              <button
                onClick={handleResolveTask}
                disabled={resolveActionNote.trim().length < 3 || isResolvingTask}
                className="px-4 py-2 text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl shadow-xs disabled:opacity-50"
              >
                {isResolvingTask ? 'Resolving...' : 'Confirm Resolution'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Telephone Outreach Modal */}
      {(selectedEscalationForOutreach || selectedOutboxForOutreach) && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 rounded-xl max-w-lg w-full p-6 shadow-2xl border border-slate-200 dark:border-slate-800 space-y-4 max-h-[90vh] overflow-y-auto">
            <div>
              <div className="flex items-center gap-1.5 text-xs font-bold text-teal-700 dark:text-teal-400 uppercase tracking-wider">
                <PhoneCall className="w-3.5 h-3.5" />
                Clinician Telephone Outreach
              </div>
              <h3 className="text-base font-bold text-slate-900 dark:text-slate-100 mt-1">
                Log Telephone Outreach
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {selectedEscalationForOutreach
                  ? `Active Escalation: ${selectedEscalationForOutreach.escalation_type} (${selectedEscalationForOutreach.severity})`
                  : `Outbox Delivery Failure: ${selectedOutboxForOutreach?.channel} (${selectedOutboxForOutreach?.id.slice(0, 8)})`}
                {' • '}Patient ID: <code className="font-mono text-teal-700 dark:text-teal-400">{(selectedEscalationForOutreach?.patient_id || selectedOutboxForOutreach?.patient_id || '').slice(0, 8)}</code>
              </p>
            </div>

            {/* Clinical Safety Gate Alert Callout */}
            <div className="bg-amber-50 dark:bg-amber-950/40 border-l-4 border-amber-500 p-3.5 rounded-r-xl text-xs text-amber-900 dark:text-amber-200 space-y-1">
              <div className="flex items-center gap-1.5 font-bold text-amber-900 dark:text-amber-200">
                <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 flex-shrink-0" />
                <span>CLINICAL SAFETY MANDATE</span>
              </div>
              <p className="text-[11px] leading-relaxed text-amber-800 dark:text-amber-300">
                An escalation cannot be marked resolved merely because a call was attempted. Resolution strictly requires confirmed clinical contact (<code>CONTACT_CONFIRMED_PHONE</code> or <code>CONTACT_CONFIRMED_SUPERVISED_PORTAL</code>). Unconfirmed attempts (voicemail, no answer) log an immutable audit record, but <strong>will not close</strong> the open escalation.
              </p>
            </div>

            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Recipient Type</label>
                  <select
                    value={outreachRecipientType}
                    onChange={(e) => setOutreachRecipientType(e.target.value as any)}
                    className="w-full p-2.5 rounded-lg border border-slate-300 dark:border-slate-700 focus:outline-none focus:ring-2 focus:ring-teal-600 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  >
                    <option value="PATIENT">Patient</option>
                    <option value="CAREGIVER">Authorized Caregiver</option>
                  </select>
                </div>
                <div>
                  <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Spoken Language</label>
                  <select
                    value={outreachSpokenLanguage}
                    onChange={(e) => setOutreachSpokenLanguage(e.target.value)}
                    className="w-full p-2.5 rounded-lg border border-slate-300 dark:border-slate-700 focus:outline-none focus:ring-2 focus:ring-teal-600 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  >
                    <option value="en">English (en)</option>
                    <option value="es">Spanish (es)</option>
                    <option value="zh">Chinese (zh)</option>
                    <option value="vi">Vietnamese (vi)</option>
                    <option value="ar">Arabic (ar)</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Identity Verification Method</label>
                <select
                  value={outreachVerificationMethod}
                  onChange={(e) => setOutreachVerificationMethod(e.target.value)}
                  className="w-full p-2.5 rounded-lg border border-slate-300 dark:border-slate-700 focus:outline-none focus:ring-2 focus:ring-teal-600 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                >
                  <option value="PATIENT_NAME_AND_DOB_VERIFIED">Full Name & Date of Birth Confirmed</option>
                  <option value="CAREGIVER_GOVERNMENT_ID_AND_AUTH_VERIFIED">Caregiver ID & Legal Consent Confirmed</option>
                  <option value="UNVERIFIED_THIRD_PARTY">Unverified Third-Party / Family Member</option>
                </select>
              </div>

              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Outreach Outcome</label>
                <select
                  value={outreachOutcome}
                  onChange={(e) => {
                    const newOutcome = e.target.value;
                    setOutreachOutcome(newOutcome);
                    const isConfirmed = newOutcome === 'CONTACT_CONFIRMED_PHONE' || newOutcome === 'CONTACT_CONFIRMED_SUPERVISED_PORTAL';
                    if (!isConfirmed) {
                      setOutreachResolveEscalation(false);
                    }
                  }}
                  className="w-full p-2.5 rounded-lg border border-slate-300 dark:border-slate-700 focus:outline-none focus:ring-2 focus:ring-teal-600 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 font-medium"
                >
                  <optgroup label="Confirmed Contact (Eligible for Resolution)">
                    <option value="CONTACT_CONFIRMED_PHONE">CONTACT_CONFIRMED_PHONE (Direct Telephone Discussion)</option>
                    <option value="CONTACT_CONFIRMED_SUPERVISED_PORTAL">CONTACT_CONFIRMED_SUPERVISED_PORTAL (Supervised Portal)</option>
                  </optgroup>
                  <optgroup label="Unconfirmed / Unsuccessful (Cannot Resolve)">
                    <option value="VOICEMAIL_LEFT_DOES_NOT_CLOSE">VOICEMAIL_LEFT_DOES_NOT_CLOSE (Left Voicemail)</option>
                    <option value="NO_ANSWER">NO_ANSWER (Phone Rang Out)</option>
                    <option value="CALL_FAILED">CALL_FAILED (Network / Call Failed)</option>
                    <option value="WRONG_NUMBER">WRONG_NUMBER (Incorrect / Disconnected Number)</option>
                  </optgroup>
                </select>
              </div>

              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Clinical Discussion & Action Notes</label>
                <textarea
                  value={outreachSummaryNote}
                  onChange={(e) => setOutreachSummaryNote(e.target.value)}
                  placeholder="Document clinical assessment, patient status, comprehension reinforcement, advice given..."
                  rows={3}
                  className="w-full text-xs p-3 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-600"
                />
              </div>

              {selectedEscalationForOutreach && (
                <div
                  className={`p-3 rounded-xl border transition-all ${
                    outreachOutcome === 'CONTACT_CONFIRMED_PHONE' || outreachOutcome === 'CONTACT_CONFIRMED_SUPERVISED_PORTAL'
                      ? 'bg-emerald-50/70 dark:bg-emerald-950/30 border-emerald-300 dark:border-emerald-800'
                      : 'bg-slate-50 dark:bg-slate-800/50 border-slate-200 dark:border-slate-700 opacity-60'
                  }`}
                >
                  <label className="flex items-start gap-2.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={outreachResolveEscalation}
                      disabled={outreachOutcome !== 'CONTACT_CONFIRMED_PHONE' && outreachOutcome !== 'CONTACT_CONFIRMED_SUPERVISED_PORTAL'}
                      onChange={(e) => setOutreachResolveEscalation(e.target.checked)}
                      className="mt-0.5 rounded border-slate-300 text-teal-600 focus:ring-teal-500"
                    />
                    <div>
                      <span className="font-bold text-slate-800 dark:text-slate-100 text-xs">Resolve this clinical escalation immediately</span>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                        {outreachOutcome === 'CONTACT_CONFIRMED_PHONE' || outreachOutcome === 'CONTACT_CONFIRMED_SUPERVISED_PORTAL'
                          ? 'Two-way confirmed dialogue verified. Checking this atomically marks the escalation as RESOLVED.'
                          : 'Disabled: Unconfirmed contact (voicemail, no answer) cannot close open clinical escalations.'}
                      </p>
                    </div>
                  </label>
                </div>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-200 dark:border-slate-800">
              <button
                onClick={() => {
                  setSelectedEscalationForOutreach(null);
                  setSelectedOutboxForOutreach(null);
                }}
                className="px-4 py-2 text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={handleRecordOutreach}
                disabled={!outreachSummaryNote.trim() || isSubmittingOutreach}
                className="px-4 py-2 text-xs font-semibold bg-teal-600 hover:bg-teal-700 active:scale-95 text-white rounded-lg shadow-xs disabled:opacity-50 flex items-center gap-1.5"
              >
                {isSubmittingOutreach ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    Recording...
                  </>
                ) : (
                  <>
                    <PhoneForwarded className="w-3.5 h-3.5" />
                    Save Outreach Audit Log
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Direct Escalation Resolve Modal */}
      {selectedEscalationForResolve && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-100 space-y-4">
            <div>
              <span className="text-xs font-bold text-emerald-700 uppercase tracking-wider">Clinician Resolution</span>
              <h3 className="text-base font-bold text-slate-900 mt-1">
                Resolve Escalation: {selectedEscalationForResolve.id.slice(0, 8)}
              </h3>
              <p className="text-xs text-slate-500">
                Type: {selectedEscalationForResolve.escalation_type} • Severity: {selectedEscalationForResolve.severity}
              </p>
            </div>

            <div className="bg-slate-50 p-3 rounded-xl border border-slate-200 text-xs text-slate-700 space-y-1">
              <div className="font-semibold text-slate-900">Original Reason:</div>
              <p className="text-slate-600">{selectedEscalationForResolve.reason_summary}</p>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-slate-700">Resolution Rationale / Clinical Actions Taken:</label>
              <textarea
                value={escalationResolveNote}
                onChange={(e) => setEscalationResolveNote(e.target.value)}
                placeholder="Document clinical resolution justification (e.g. reviewed with patient, adjusted medication dose, safety verified)..."
                rows={3}
                className="w-full text-xs p-3 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                onClick={() => setSelectedEscalationForResolve(null)}
                className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-xl"
              >
                Cancel
              </button>
              <button
                onClick={handleResolveEscalationDirect}
                disabled={escalationResolveNote.trim().length < 3 || isResolvingEscalation}
                className="px-4 py-2 text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 active:scale-95 text-white rounded-xl shadow-xs disabled:opacity-50 flex items-center gap-1.5"
              >
                {isResolvingEscalation ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    Resolving...
                  </>
                ) : (
                  'Confirm Resolution'
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
