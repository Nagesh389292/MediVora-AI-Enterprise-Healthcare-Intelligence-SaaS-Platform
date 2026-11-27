import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  FileCheck2,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  ShieldCheck,
  UserCheck,
  Layers,
  RefreshCw,
  ShieldAlert,
  Hash,
  ChevronRight,
  Eye,
  UserX,
} from 'lucide-react';
import { careCompanionApi, patientApi } from '../../services/api';
import { PatientInstruction, Patient } from '../../types';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';

export const ClinicalApprovalWorkflowPage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams] = useSearchParams();
  const initialInstructionId = searchParams.get('instruction_id');

  const [instructions, setInstructions] = useState<PatientInstruction[]>([]);
  const [selectedInstruction, setSelectedInstruction] = useState<PatientInstruction | null>(null);
  const [patientMap, setPatientMap] = useState<Record<string, Patient>>({});
  const loadedPatientIdsRef = useRef<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<'DRAFT' | 'ACTIVE' | 'ALL'>('DRAFT');

  // Rejection Modal State
  const [isRejectOpen, setIsRejectOpen] = useState(false);
  const [rejectionReason, setRejectionReason] = useState('');
  const [rejectingInstructionId, setRejectingInstructionId] = useState<string | null>(null);

  // Fetch pending instructions
  const loadInstructions = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const params: { status?: 'DRAFT' | 'ACTIVE' | 'SUPERSEDED' } = {};
      if (filterStatus === 'DRAFT') params.status = 'DRAFT';
      else if (filterStatus === 'ACTIVE') params.status = 'ACTIVE';

      const res = await careCompanionApi.getInstructions(params);
      setInstructions(res);

      // Auto-select initial or first instruction
      if (res.length > 0) {
        if (initialInstructionId) {
          const match = res.find((i) => i.id === initialInstructionId);
          setSelectedInstruction(match || res[0]);
        } else {
          setSelectedInstruction((prev) => {
            if (prev) {
              const existing = res.find((i) => i.id === prev.id);
              if (existing) return existing;
            }
            return res[0];
          });
        }
      } else {
        setSelectedInstruction(null);
      }

      // Fetch patient details for loaded instructions
      const uniquePatientIds = Array.from(new Set(res.map((i) => i.patient_id)));
      uniquePatientIds.forEach(async (pId) => {
        if (!loadedPatientIdsRef.current.has(pId)) {
          loadedPatientIdsRef.current.add(pId);
          try {
            const pat = await patientApi.getPatient(pId);
            setPatientMap((prev) => ({ ...prev, [pId]: pat }));
          } catch {
            // Patient lookup silent fail fallback
          }
        }
      });
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load instructions for clinical approval.');
    } finally {
      setLoading(false);
    }
  }, [filterStatus, initialInstructionId]);

  useEffect(() => {
    loadInstructions();
  }, [loadInstructions]);

  // Handle Approve Action
  const handleApprove = async (instruction: PatientInstruction) => {
    if (!user) return;
    if (instruction.author_user_id === user.id) {
      setError('Dual-Clinician Policy Active: You authored this instruction draft. A distinct secondary clinician must approve it.');
      return;
    }

    try {
      setActionLoading(true);
      setError(null);
      setSuccessMsg(null);

      await careCompanionApi.approveInstruction(instruction.id);

      setSuccessMsg(`Instruction series ${instruction.instruction_series_id.slice(0, 8)}... (v${instruction.version_number}) successfully approved and published.`);
      await loadInstructions();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to approve instruction.');
    } finally {
      setActionLoading(false);
    }
  };

  // Open Rejection Modal
  const handleOpenReject = (instructionId: string) => {
    setRejectingInstructionId(instructionId);
    setRejectionReason('');
    setIsRejectOpen(true);
  };

  // Submit Rejection Action
  const handleSubmitReject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rejectingInstructionId || !rejectionReason.trim() || !user) return;

    try {
      setActionLoading(true);
      setError(null);
      setSuccessMsg(null);

      await careCompanionApi.rejectInstruction(rejectingInstructionId, rejectionReason.trim());

      setSuccessMsg('Instruction revision rejected with clinical feedback recorded in audit log.');
      setIsRejectOpen(false);
      setRejectingInstructionId(null);
      setRejectionReason('');
      await loadInstructions();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to reject instruction draft.');
    } finally {
      setActionLoading(false);
    }
  };

  const isAuthor = selectedInstruction && user && selectedInstruction.author_user_id === user.id;

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* Top Header & Governance Navigation */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-200/80 pb-5">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200">
              <FileCheck2 className="w-5 h-5" />
            </span>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              Clinical Approval Workflow
            </h1>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Enforce mandatory dual-clinician review, inspect clinical content integrity, and publish verified care instructions.
          </p>
        </div>

        {/* Global Governance Quick Navigation */}
        <div className="flex items-center gap-1.5 bg-slate-100/80 p-1 rounded-xl border border-slate-200 text-xs font-medium">
          <Link
            to="/care-companion"
            className="px-3 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-white transition-all"
          >
            Dashboard
          </Link>
          <Link
            to="/care-companion/instructions"
            className="px-3 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-white transition-all"
          >
            Instructions
          </Link>
          <span className="px-3 py-1.5 rounded-lg bg-white text-purple-700 shadow-2xs font-semibold">
            Approvals
          </span>
          <Link
            to="/care-companion/translations"
            className="px-3 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-white transition-all"
          >
            Translations
          </Link>
          <Link
            to="/care-companion/emergency-profile"
            className="px-3 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-white transition-all"
          >
            Emergency Profile
          </Link>
        </div>
      </div>

      {/* Notifications */}
      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-3 text-rose-800 text-xs">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" />
          <div className="flex-1">
            <p className="font-semibold">Workflow Action Notice</p>
            <p className="mt-0.5">{error}</p>
          </div>
          <button onClick={() => setError(null)} className="text-rose-500 hover:text-rose-700">
            <XCircle className="w-4 h-4" />
          </button>
        </div>
      )}

      {successMsg && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-3 text-emerald-800 text-xs">
          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-emerald-600" />
          <div className="flex-1">
            <p className="font-semibold">Approval Success</p>
            <p className="mt-0.5">{successMsg}</p>
          </div>
          <button onClick={() => setSuccessMsg(null)} className="text-emerald-500 hover:text-emerald-700">
            <XCircle className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Filter Tabs & Status Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white p-3 rounded-xl border border-slate-200 shadow-2xs">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider pl-1">
            Queue Filter:
          </span>
          <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-xs font-medium">
            <button
              onClick={() => setFilterStatus('DRAFT')}
              className={`px-3 py-1 rounded-md transition-all ${
                filterStatus === 'DRAFT'
                  ? 'bg-white text-purple-700 shadow-2xs font-semibold'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Pending Approval (Drafts)
            </button>
            <button
              onClick={() => setFilterStatus('ACTIVE')}
              className={`px-3 py-1 rounded-md transition-all ${
                filterStatus === 'ACTIVE'
                  ? 'bg-white text-emerald-700 shadow-2xs font-semibold'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Active / Published
            </button>
            <button
              onClick={() => setFilterStatus('ALL')}
              className={`px-3 py-1 rounded-md transition-all ${
                filterStatus === 'ALL'
                  ? 'bg-white text-slate-900 shadow-2xs font-semibold'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              All Records
            </button>
          </div>
        </div>

        <button
          onClick={loadInstructions}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh Queue
        </button>
      </div>

      {/* Main Split Layout: Left List, Right Review Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Instruction Queue */}
        <div className="lg:col-span-5 space-y-3">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold text-slate-500 uppercase tracking-wider">
              {filterStatus === 'DRAFT' ? 'Drafts Awaiting Review' : 'Instruction Documents'} ({instructions.length})
            </h2>
            <span className="text-2xs text-slate-400">
              Active User: <span className="font-semibold text-slate-700">{user?.first_name ? `${user.first_name} ${user.last_name}` : user?.id || 'Clinician'}</span>
            </span>
          </div>

          {loading ? (
            <div className="p-8 text-center bg-white rounded-xl border border-slate-200 text-xs text-slate-400">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto text-purple-600 mb-2" />
              Loading clinical queue...
            </div>
          ) : instructions.length === 0 ? (
            <div className="p-8 text-center bg-white rounded-xl border border-dashed border-slate-300 text-xs text-slate-500">
              <CheckCircle2 className="w-8 h-8 mx-auto text-emerald-500 mb-2" />
              <p className="font-semibold text-slate-700">All Caught Up</p>
              <p className="mt-1 text-slate-400">
                {filterStatus === 'DRAFT'
                  ? 'No pending instruction drafts requiring clinical review at this time.'
                  : 'No instruction records match the selected filter.'}
              </p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {instructions.map((inst) => {
                const patient = patientMap[inst.patient_id];
                const isSelected = selectedInstruction?.id === inst.id;
                const userIsAuthor = user && inst.author_user_id === user.id;

                return (
                  <div
                    key={inst.id}
                    onClick={() => setSelectedInstruction(inst)}
                    className={`p-4 rounded-xl border cursor-pointer transition-all ${
                      isSelected
                        ? 'border-purple-500 bg-purple-50/30 shadow-xs ring-1 ring-purple-400/40'
                        : 'border-slate-200 bg-white hover:border-slate-300 hover:shadow-2xs'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold text-slate-900">
                            {patient ? `${patient.first_name} ${patient.last_name}` : `Patient #${inst.patient_id.slice(0, 8)}`}
                          </span>
                          <span className="text-2xs font-semibold px-1.5 py-0.5 rounded bg-purple-100 text-purple-700">
                            v{inst.version_number}
                          </span>
                          <Badge
                            variant={
                              inst.status === 'ACTIVE'
                                ? 'success'
                                : inst.status === 'DRAFT'
                                ? 'warning'
                                : 'default'
                            }
                          >
                            {inst.status}
                          </Badge>
                        </div>
                        <p className="text-xs font-medium text-slate-700 mt-1 line-clamp-1">
                          {inst.title || 'Post-Discharge Instructions'}
                        </p>
                      </div>

                      <ChevronRight
                        className={`w-4 h-4 mt-1 transition-transform ${
                          isSelected ? 'text-purple-600 translate-x-0.5' : 'text-slate-300'
                        }`}
                      />
                    </div>

                    <div className="mt-3 pt-2.5 border-t border-slate-100 flex flex-wrap items-center justify-between text-2xs text-slate-500 gap-2">
                      <span className="flex items-center gap-1 font-mono">
                        <Layers className="w-3 h-3 text-slate-400" />
                        Series: {inst.instruction_series_id.slice(0, 8)}...
                      </span>

                      {userIsAuthor ? (
                        <span className="inline-flex items-center gap-1 font-semibold text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded border border-amber-200">
                          <UserX className="w-3 h-3 text-amber-600" />
                          Authored by You
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-slate-500">
                          <UserCheck className="w-3 h-3 text-slate-400" />
                          Author: {(inst.author_user_id || 'System').slice(0, 8)}...
                        </span>
                      )}
                    </div>

                    {inst.revision_reason && (
                      <p className="mt-2 text-2xs text-rose-600 bg-rose-50/80 px-2 py-1 rounded border border-rose-100 line-clamp-1">
                        Revision note: {inst.revision_reason}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right Column: Detailed Document Review & Dual-Clinician Safety Gate */}
        <div className="lg:col-span-7">
          {selectedInstruction ? (
            <div className="bg-white rounded-xl border border-slate-200 shadow-2xs divide-y divide-slate-100">
              {/* Document Header */}
              <div className="p-6">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-lg font-bold text-slate-900">
                        {selectedInstruction.title || 'Post-Discharge Care Plan'}
                      </h2>
                      <span className="text-xs font-semibold px-2 py-0.5 rounded bg-purple-100 text-purple-700">
                        Version {selectedInstruction.version_number}
                      </span>
                      <Badge
                        variant={
                          selectedInstruction.status === 'ACTIVE'
                            ? 'success'
                            : selectedInstruction.status === 'DRAFT'
                            ? 'warning'
                            : 'default'
                        }
                      >
                        {selectedInstruction.status}
                      </Badge>
                    </div>
                    <p className="text-xs text-slate-500 mt-1">
                      Patient ID: <span className="font-mono text-slate-700">{selectedInstruction.patient_id}</span> • Series ID: <span className="font-mono text-slate-700">{selectedInstruction.instruction_series_id}</span>
                    </p>
                  </div>

                  <div className="text-right">
                    <span className="text-2xs uppercase tracking-wider text-slate-400 font-bold block">
                      Encounter Reference
                    </span>
                    <span className="text-xs font-mono text-slate-700">
                      {selectedInstruction.encounter_id ? selectedInstruction.encounter_id.slice(0, 12) + '...' : 'Standalone Care Plan'}
                    </span>
                  </div>
                </div>

                {/* Dual-Clinician Governance Safety Banner */}
                <div className="mt-5">
                  {isAuthor ? (
                    <div className="p-4 rounded-xl bg-amber-50 border border-amber-300 text-amber-900 text-xs space-y-1.5 shadow-2xs">
                      <div className="flex items-center gap-2 font-bold text-amber-950">
                        <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                        Dual-Clinician Governance Gate: Author Conflict
                      </div>
                      <p className="text-amber-800 leading-relaxed">
                        You authored this instruction draft (Clinician ID: <span className="font-mono font-semibold">{user?.id}</span>). MediVora's enterprise clinical safety policy mandates that a <strong>distinct secondary clinician</strong> must review and approve this document before activation.
                      </p>
                      <p className="text-2xs text-amber-700/90 font-medium">
                        * The "Approve & Publish" action is disabled for this draft to prevent single-provider self-approval.
                      </p>
                    </div>
                  ) : (
                    <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-300 text-emerald-900 text-xs space-y-1.5 shadow-2xs">
                      <div className="flex items-center gap-2 font-bold text-emerald-950">
                        <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
                        Dual-Clinician Governance Gate: Verified Reviewer
                      </div>
                      <p className="text-emerald-800 leading-relaxed">
                        You are reviewing this draft as an independent secondary clinician (Reviewer ID: <span className="font-mono font-semibold">{user?.id}</span>, Author ID: <span className="font-mono font-semibold">{selectedInstruction.author_user_id}</span>). You have full authority to certify and publish this care plan.
                      </p>
                    </div>
                  )}
                </div>
              </div>

              {/* Cryptographic Hash & Provenance Fingerprint */}
              <div className="px-6 py-4 bg-slate-50/70 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-2">
                  <Hash className="w-4 h-4 text-purple-600 shrink-0" />
                  <div>
                    <span className="font-bold text-slate-700 block text-2xs uppercase tracking-wider">
                      SHA-256 Content Fingerprint
                    </span>
                    <span className="font-mono text-2xs text-slate-600 break-all select-all">
                      {selectedInstruction.content_sha256 || selectedInstruction.content_hash || selectedInstruction.source_content_hash || 'SHA-256 Calculated at DB Layer (Pre-Publication Verified)'}
                    </span>
                  </div>
                </div>

                <div className="text-right sm:text-right shrink-0">
                  <span className="text-2xs uppercase tracking-wider text-slate-400 font-bold block">
                    Created Timestamp
                  </span>
                  <span className="text-xs text-slate-600">
                    {new Date(selectedInstruction.created_at).toLocaleString()}
                  </span>
                </div>
              </div>

              {/* Structured Clinical Content Display */}
              <div className="p-6 space-y-6">
                {/* Clinical Summary */}
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                    Clinical Condition Summary
                  </h3>
                  <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-800 whitespace-pre-wrap leading-relaxed">
                    {selectedInstruction.condition_summary_plain ||
                      selectedInstruction.clinical_summary_plain ||
                      'No condition summary recorded.'}
                  </div>
                </div>

                {/* Emergency Instructions */}
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-rose-600 mb-2 flex items-center gap-1.5">
                    <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
                    Emergency Directives & Red Flags
                  </h3>
                  <div className="p-4 rounded-lg bg-rose-50/50 border border-rose-200 text-xs text-rose-950 whitespace-pre-wrap leading-relaxed">
                    {selectedInstruction.emergency_instructions_plain ||
                      'In case of emergency, contact local emergency services immediately.'}
                  </div>
                </div>

                {/* Structured Care Items */}
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                    Care Items & Actionable Directives ({selectedInstruction.items?.length || 0})
                  </h3>
                  {selectedInstruction.items && selectedInstruction.items.length > 0 ? (
                    <div className="border border-slate-200 rounded-lg overflow-hidden divide-y divide-slate-200">
                      {selectedInstruction.items.map((item, idx) => (
                        <div key={idx} className="p-3.5 bg-white flex items-start gap-3 text-xs">
                          <span className="w-6 h-6 rounded-full bg-slate-100 text-slate-700 font-bold flex items-center justify-center shrink-0 text-2xs">
                            {item.priority_rank || idx + 1}
                          </span>
                          <div className="flex-1">
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-slate-900">{item.title}</span>
                              <span className="px-1.5 py-0.5 rounded text-2xs font-semibold bg-slate-100 text-slate-700">
                                {item.item_type}
                              </span>
                              {item.frequency_schedule && (
                                <span className="text-2xs text-slate-400">
                                  Freq: {item.frequency_schedule}
                                </span>
                              )}
                            </div>
                            <p className="mt-1 text-slate-600 leading-relaxed">
                              {item.instruction_body}
                            </p>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-400 text-center">
                      No distinct instruction items in this plan.
                    </div>
                  )}
                </div>

                {/* Revision Reason if present */}
                {selectedInstruction.revision_reason && (
                  <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-1">
                    <span className="font-bold text-slate-700 block">Revision Audit Trail:</span>
                    <p className="text-slate-600">{selectedInstruction.revision_reason}</p>
                  </div>
                )}
              </div>

              {/* Action Toolbar */}
              <div className="p-6 bg-slate-50/50 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="text-2xs text-slate-500">
                  <span className="font-semibold text-slate-700">Audit Compliance:</span> Actions are cryptographically logged with reviewer identity & timestamp.
                </div>

                <div className="flex items-center gap-3">
                  {/* Reject Action */}
                  <button
                    onClick={() => handleOpenReject(selectedInstruction.id)}
                    disabled={actionLoading || selectedInstruction.status === 'SUPERSEDED'}
                    className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold rounded-lg border border-rose-300 text-rose-700 bg-white hover:bg-rose-50 transition-colors shadow-2xs disabled:opacity-50"
                  >
                    <XCircle className="w-4 h-4 text-rose-600" />
                    Reject Draft
                  </button>

                  {/* Approve & Publish Action */}
                  <button
                    onClick={() => handleApprove(selectedInstruction)}
                    disabled={actionLoading || isAuthor || selectedInstruction.status === 'ACTIVE' || selectedInstruction.status === 'SUPERSEDED'}
                    title={isAuthor ? 'Dual-Clinician Policy: Author cannot approve their own instruction draft' : 'Publish instruction'}
                    className={`inline-flex items-center gap-2 px-5 py-2 text-xs font-bold rounded-lg shadow-sm transition-all ${
                      isAuthor || selectedInstruction.status !== 'DRAFT'
                        ? 'bg-slate-300 text-slate-500 cursor-not-allowed'
                        : 'bg-emerald-600 text-white hover:bg-emerald-700'
                    }`}
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    {actionLoading ? 'Processing...' : 'Approve & Publish'}
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-slate-200 p-12 text-center text-slate-400">
              <Eye className="w-10 h-10 mx-auto text-slate-300 mb-3" />
              <p className="font-semibold text-slate-600">Select an Instruction Draft</p>
              <p className="text-xs mt-1">Choose a record from the left queue to review its clinical directives and governance safety status.</p>
            </div>
          )}
        </div>
      </div>

      {/* Reject Reason Modal */}
      {isRejectOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-2xl border border-slate-200 space-y-4">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <XCircle className="w-5 h-5 text-rose-600" />
                  Reject Instruction Draft
                </h3>
                <p className="text-xs text-slate-500 mt-1">
                  Specify the clinical rationale for rejecting this instruction. The draft status will remain in DRAFT revision mode and the author will be notified.
                </p>
              </div>
              <button
                onClick={() => setIsRejectOpen(false)}
                className="text-slate-400 hover:text-slate-600"
              >
                <XCircle className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSubmitReject} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                  Clinical Rejection Justification <span className="text-rose-500">*</span>
                </label>
                <textarea
                  rows={4}
                  required
                  value={rejectionReason}
                  onChange={(e) => setRejectionReason(e.target.value)}
                  placeholder="e.g. Activity restriction contradicts recent orthopedic report; clarify wound dressing change frequency..."
                  className="w-full text-xs p-3 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-rose-500"
                />
              </div>

              <div className="flex items-center justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setIsRejectOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={actionLoading || !rejectionReason.trim()}
                  className="px-4 py-2 text-xs font-bold rounded-lg bg-rose-600 text-white hover:bg-rose-700 disabled:opacity-50 shadow-sm"
                >
                  {actionLoading ? 'Recording...' : 'Confirm Rejection'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
