import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  FileText,
  Search,
  Plus,
  GitBranch,
  Clock,
  AlertTriangle,
  History,
  Lock,
  Edit3,
  PlusCircle,
  X,
} from 'lucide-react';
import { careCompanionApi, patientApi } from '../../services/api';
import { Patient, PatientInstruction, InstructionItem, InstructionCreatePayload } from '../../types';
import { Badge } from '../../components/common/Badge';
import { Modal } from '../../components/common/Modal';

export const PatientInstructionManagementPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const initialPatientId = searchParams.get('patientId') || '';

  // Patient selection state
  const [patientSearch, setPatientSearch] = useState('');
  const [patients, setPatients] = useState<Patient[]>([]);
  const [selectedPatient, setSelectedPatient] = useState<Patient | null>(null);
  const [loadingPatients, setLoadingPatients] = useState(false);

  // Instructions state
  const [instructions, setInstructions] = useState<PatientInstruction[]>([]);
  const [selectedInstruction, setSelectedInstruction] = useState<PatientInstruction | null>(null);
  const [loadingInstructions, setLoadingInstructions] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Compose / Revision Modal state
  const [isComposeOpen, setIsComposeOpen] = useState(false);
  const [composeMode, setComposeMode] = useState<'NEW_SERIES' | 'NEW_VERSION'>('NEW_SERIES');
  const [revisionSeriesId, setRevisionSeriesId] = useState<string | undefined>(undefined);
  const [revisionReason, setRevisionReason] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // Form Fields
  const [formTitle, setFormTitle] = useState('Discharge & Care Plan');
  const [formSummary, setFormSummary] = useState('');
  const [formEmergency, setFormEmergency] = useState('');
  const [formItems, setFormItems] = useState<InstructionItem[]>([
    {
      item_type: 'ACTIVITY',
      title: 'Activity Level',
      instruction_body: 'Rest for 24 hours. No strenuous exercise for 1 week.',
      frequency_schedule: 'DAILY',
      priority_rank: 1,
    },
  ]);

  // Search patients
  const handleSearchPatients = async (query: string) => {
    setPatientSearch(query);
    if (!query || query.length < 2) return;
    try {
      setLoadingPatients(true);
      const res = await patientApi.getPatients({ search: query, page_size: 10 });
      setPatients(res.items || []);
    } catch (err: any) {
      console.error('Error searching patients:', err);
    } finally {
      setLoadingPatients(false);
    }
  };

  const loadPatientInstructions = useCallback(async (patientId: string) => {
    try {
      setLoadingInstructions(true);
      setError(null);
      const res = await careCompanionApi.getInstructions({ patient_id: patientId });
      setInstructions(res);
      if (res.length > 0) {
        setSelectedInstruction(res[0]);
      } else {
        setSelectedInstruction(null);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load instructions for patient.');
    } finally {
      setLoadingInstructions(false);
    }
  }, []);

  // Select patient and load instructions
  const handleSelectPatient = useCallback(async (patient: Patient) => {
    setSelectedPatient(patient);
    setPatients([]);
    setPatientSearch(`${patient.first_name} ${patient.last_name} (${patient.mrn})`);
    loadPatientInstructions(patient.id);
  }, [loadPatientInstructions]);

  // Initial load if patientId param provided
  useEffect(() => {
    if (initialPatientId) {
      patientApi.getPatient(initialPatientId).then((pat: Patient) => {
        handleSelectPatient(pat);
      }).catch((e: any) => console.error(e));
    }
  }, [initialPatientId, handleSelectPatient]);

  // Open Compose Modal for New Series
  const handleOpenNewSeries = () => {
    setComposeMode('NEW_SERIES');
    setRevisionSeriesId(undefined);
    setRevisionReason('');
    setFormTitle('Post-Discharge Care Plan');
    setFormSummary('');
    setFormEmergency('');
    setFormItems([
      {
        item_type: 'ACTIVITY',
        title: 'Activity Restrictions',
        instruction_body: 'Light ambulation only for 48 hours.',
        frequency_schedule: 'AS_NEEDED',
        priority_rank: 1,
      },
    ]);
    setIsComposeOpen(true);
  };

  // Open Compose Modal for New Version in same series
  const handleOpenNewRevision = (source: PatientInstruction) => {
    setComposeMode('NEW_VERSION');
    setRevisionSeriesId(source.instruction_series_id);
    setRevisionReason('');
    setFormTitle(source.title || 'Updated Care Instructions');
    setFormSummary(source.clinical_summary_plain || source.condition_summary_plain || '');
    setFormEmergency(source.emergency_instructions_plain || '');
    setFormItems(
      source.items && source.items.length > 0
        ? source.items.map((it) => ({ ...it }))
        : [
            {
              item_type: 'ACTIVITY',
              title: 'Activity Guidelines',
              instruction_body: '',
              frequency_schedule: 'DAILY',
              priority_rank: 1,
            },
          ]
    );
    setIsComposeOpen(true);
  };

  // Submit Draft
  const handleSubmitInstruction = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPatient) return;
    if (composeMode === 'NEW_VERSION' && !revisionReason.trim()) {
      alert('Revision reason is required when creating a new instruction version.');
      return;
    }

    try {
      setSubmitting(true);
      setError(null);
      const payload: InstructionCreatePayload = {
        title: formTitle,
        clinical_summary_plain: formSummary,
        emergency_instructions_plain: formEmergency,
        instruction_series_id: revisionSeriesId,
        structured_action_plan_json: {
          revision_notes: revisionReason,
          action_items: formItems.map((it) => it.title),
        },
        red_flag_warnings_json: {
          emergency_guideline: formEmergency,
        },
        items: formItems,
      };

      const created = await careCompanionApi.createInstruction(selectedPatient.id, payload);
      setIsComposeOpen(false);
      await loadPatientInstructions(selectedPatient.id);
      setSelectedInstruction(created);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to submit instruction draft.');
    } finally {
      setSubmitting(false);
    }
  };

  // Group instructions by series
  const groupedSeries: Record<string, PatientInstruction[]> = {};
  instructions.forEach((inst) => {
    const sId = inst.instruction_series_id;
    if (!groupedSeries[sId]) groupedSeries[sId] = [];
    groupedSeries[sId].push(inst);
  });

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-200/80 pb-5">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-purple-50 text-purple-700 border border-purple-200">
              <FileText className="w-5 h-5" />
            </span>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              Patient Instruction Management
            </h1>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Browse version lineage, draft revisions with provenance tracking, and inspect content hashes.
          </p>
        </div>

        {selectedPatient && (
          <button
            onClick={handleOpenNewSeries}
            className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold rounded-lg bg-purple-600 text-white hover:bg-purple-700 transition-colors shadow-sm"
          >
            <Plus className="w-4 h-4" />
            New Instruction Series
          </button>
        )}
      </div>

      {/* Patient Search & Bar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-2xs relative">
        <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
          Select Patient Chart
        </label>
        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
          <input
            type="text"
            value={patientSearch}
            onChange={(e) => handleSearchPatients(e.target.value)}
            placeholder="Search patient by MRN, First or Last Name (min 2 chars)..."
            className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-purple-500 focus:border-transparent"
          />
          {loadingPatients && (
            <span className="absolute right-3 top-2.5 text-xs text-slate-400 animate-pulse">
              Searching...
            </span>
          )}
        </div>

        {/* Dropdown search results */}
        {patients.length > 0 && (
          <div className="absolute left-4 right-4 mt-1 bg-white border border-slate-200 rounded-lg shadow-lg z-30 max-h-56 overflow-y-auto divide-y divide-slate-100">
            {patients.map((p) => (
              <div
                key={p.id}
                onClick={() => handleSelectPatient(p)}
                className="p-3 hover:bg-purple-50 cursor-pointer flex items-center justify-between text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-900">
                    {p.first_name} {p.last_name}
                  </span>
                  <span className="text-slate-500 ml-2">MRN: {p.mrn}</span>
                </div>
                <span className="text-slate-400">DOB: {p.date_of_birth}</span>
              </div>
            ))}
          </div>
        )}

        {/* Selected Patient Banner */}
        {selectedPatient && (
          <div className="mt-3 p-3 bg-purple-50/60 border border-purple-200/80 rounded-lg flex items-center justify-between text-xs">
            <div className="flex items-center gap-3">
              <span className="w-8 h-8 rounded-full bg-purple-200 text-purple-800 font-bold flex items-center justify-center">
                {selectedPatient.first_name[0]}{selectedPatient.last_name[0]}
              </span>
              <div>
                <span className="font-bold text-slate-900">
                  {selectedPatient.first_name} {selectedPatient.last_name}
                </span>
                <span className="text-slate-500 ml-2">MRN: {selectedPatient.mrn}</span>
                <span className="text-slate-500 ml-2">• DOB: {selectedPatient.date_of_birth}</span>
              </div>
            </div>
            <Badge variant="purple">Active Chart</Badge>
          </div>
        )}
      </div>

      {/* Error Banner */}
      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
          <div className="flex-1">
            <h4 className="font-semibold text-rose-900">Error</h4>
            <p className="mt-0.5 text-xs text-rose-700">{error}</p>
          </div>
        </div>
      )}

      {/* Main Content: Instruction Series Browser & Inspector */}
      {!selectedPatient ? (
        <div className="p-12 text-center bg-white rounded-xl border border-slate-200 text-slate-500">
          <FileText className="w-12 h-12 text-slate-300 mx-auto mb-3" />
          <h3 className="font-semibold text-slate-700 text-sm">No Patient Selected</h3>
          <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">
            Search and select an active patient chart above to inspect their care instructions and version history.
          </p>
        </div>
      ) : loadingInstructions ? (
        <div className="p-12 text-center bg-white rounded-xl border border-slate-200 text-slate-400 text-xs animate-pulse">
          Loading instruction history from clinical database...
        </div>
      ) : instructions.length === 0 ? (
        <div className="p-12 text-center bg-white rounded-xl border border-slate-200 text-slate-500">
          <History className="w-10 h-10 text-slate-300 mx-auto mb-2" />
          <h3 className="font-semibold text-slate-700 text-sm">No Care Instructions Found</h3>
          <p className="text-xs text-slate-400 mt-1">
            This patient has no recorded care instructions in this organization.
          </p>
          <button
            onClick={handleOpenNewSeries}
            className="mt-4 px-3 py-1.5 text-xs font-semibold rounded-lg bg-purple-600 text-white hover:bg-purple-700 transition-colors"
          >
            Draft First Instruction Series
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left Column: Version History Tree (4 cols) */}
          <div className="lg:col-span-4 space-y-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 px-1">
              Instruction Series Lineage
            </h3>

            <div className="space-y-4">
              {Object.entries(groupedSeries).map(([seriesId, seriesItems]) => {
                // Sort descending by version number
                const sorted = [...seriesItems].sort((a, b) => b.version_number - a.version_number);
                const activeVersion = sorted.find((s) => s.status === 'ACTIVE');

                return (
                  <div
                    key={seriesId}
                    className="bg-white rounded-xl border border-slate-200/90 shadow-2xs overflow-hidden"
                  >
                    <div className="px-4 py-3 bg-slate-50 border-b border-slate-100 flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <GitBranch className="w-3.5 h-3.5 text-purple-600" />
                        <span className="font-bold text-xs text-slate-800">
                          Series {seriesId.slice(0, 8)}...
                        </span>
                      </div>
                      {activeVersion ? (
                        <span className="text-2xs font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                          v{activeVersion.version_number} Active
                        </span>
                      ) : (
                        <span className="text-2xs font-semibold text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full">
                          No Active v
                        </span>
                      )}
                    </div>

                    <div className="divide-y divide-slate-100">
                      {sorted.map((item) => {
                        const isSelected = selectedInstruction?.id === item.id;
                        return (
                          <div
                            key={item.id}
                            onClick={() => setSelectedInstruction(item)}
                            className={`p-3 text-xs cursor-pointer transition-colors flex items-center justify-between ${
                              isSelected
                                ? 'bg-purple-50/80 border-l-4 border-purple-600'
                                : 'hover:bg-slate-50'
                            }`}
                          >
                            <div>
                              <div className="flex items-center gap-2">
                                <span className="font-semibold text-slate-900">
                                  v{item.version_number}
                                </span>
                                <Badge
                                  variant={
                                    item.status === 'ACTIVE'
                                      ? 'success'
                                      : item.status === 'SUPERSEDED'
                                      ? 'default'
                                      : 'warning'
                                  }
                                >
                                  {item.status}
                                </Badge>
                              </div>
                              <p className="text-2xs text-slate-500 mt-1 line-clamp-1">
                                {item.title}
                              </p>
                              {item.revision_reason && (
                                <p className="text-2xs text-purple-700 mt-0.5 italic">
                                  "{item.revision_reason}"
                                </p>
                              )}
                            </div>
                            <span className="text-2xs text-slate-400">
                              {new Date(item.created_at).toLocaleDateString()}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right Column: Detailed Instruction Inspector (8 cols) */}
          <div className="lg:col-span-8">
            {selectedInstruction ? (
              <div className="bg-white rounded-xl border border-slate-200 shadow-2xs overflow-hidden">
                {/* Header Strip */}
                <div className="p-6 border-b border-slate-100 bg-slate-50/30">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2.5">
                        <h2 className="text-lg font-bold text-slate-900">
                          {selectedInstruction.title}
                        </h2>
                        <Badge
                          variant={
                            selectedInstruction.status === 'ACTIVE'
                              ? 'success'
                              : selectedInstruction.status === 'SUPERSEDED'
                              ? 'default'
                              : 'warning'
                          }
                          size="md"
                        >
                          Version {selectedInstruction.version_number} • {selectedInstruction.status}
                        </Badge>
                      </div>
                      <p className="text-xs text-slate-500 mt-1">
                        Series ID: <code className="bg-slate-100 px-1 py-0.5 rounded text-slate-700">{selectedInstruction.instruction_series_id}</code>
                        {' • '}
                        Instruction ID: <code className="bg-slate-100 px-1 py-0.5 rounded text-slate-700">{selectedInstruction.id}</code>
                      </p>
                    </div>

                    {/* Action buttons */}
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        onClick={() => handleOpenNewRevision(selectedInstruction)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-purple-600 text-white hover:bg-purple-700 transition-colors shadow-2xs"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                        Create Revision (v{selectedInstruction.version_number + 1})
                      </button>
                    </div>
                  </div>

                  {/* Metadata Provenance Bar */}
                  <div className="mt-4 pt-3 border-t border-slate-200/60 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs text-slate-600">
                    <div>
                      <span className="text-2xs text-slate-400 block uppercase font-semibold">Author</span>
                      <span className="font-medium text-slate-800">{selectedInstruction.author_user_id || 'System Clinician'}</span>
                    </div>
                    <div>
                      <span className="text-2xs text-slate-400 block uppercase font-semibold">Approver</span>
                      <span className="font-medium text-slate-800">
                        {selectedInstruction.approved_by_user_id || (
                          <span className="text-amber-600 font-semibold">Pending Approval</span>
                        )}
                      </span>
                    </div>
                    <div>
                      <span className="text-2xs text-slate-400 block uppercase font-semibold">Effective Date</span>
                      <span className="font-medium text-slate-800">
                        {selectedInstruction.effective_at
                          ? new Date(selectedInstruction.effective_at).toLocaleDateString()
                          : 'Not Activated'}
                      </span>
                    </div>
                    <div>
                      <span className="text-2xs text-slate-400 block uppercase font-semibold">Language</span>
                      <span className="font-medium text-slate-800 uppercase">{selectedInstruction.language_code || 'EN'}</span>
                    </div>
                  </div>

                  {/* Content Fingerprint */}
                  <div className="mt-3 p-2 bg-slate-100 rounded-lg text-2xs text-slate-600 flex items-center justify-between font-mono">
                    <span className="text-slate-400">SHA-256 Digest:</span>
                    <span className="truncate max-w-md text-slate-700">{selectedInstruction.content_hash || selectedInstruction.source_content_hash || 'Verified on write'}</span>
                  </div>
                </div>

                {/* Content Inspector Body */}
                <div className="p-6 space-y-6">
                  {/* Status Banner */}
                  {selectedInstruction.status === 'DRAFT' && (
                    <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-800 flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <Clock className="w-4 h-4 text-amber-600 shrink-0" />
                        <span>This instruction is currently in <strong>DRAFT</strong> status and has not been approved for patient visibility.</span>
                      </div>
                      <a
                        href={`/care-companion/approvals?id=${selectedInstruction.id}`}
                        className="px-2.5 py-1 bg-amber-600 text-white rounded font-medium hover:bg-amber-700 text-2xs"
                      >
                        Clinical Approval Queue
                      </a>
                    </div>
                  )}

                  {selectedInstruction.status === 'SUPERSEDED' && (
                    <div className="p-3 bg-slate-100 border border-slate-200 rounded-lg text-xs text-slate-600 flex items-center gap-2">
                      <Lock className="w-4 h-4 text-slate-400 shrink-0" />
                      <span>This instruction is <strong>SUPERSEDED</strong>. A newer approved revision is currently active. Historical records remain strictly immutable.</span>
                    </div>
                  )}

                  {/* Clinical Summary */}
                  <div>
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
                      Clinical & Patient Condition Summary
                    </h4>
                    <div className="p-4 bg-slate-50 rounded-xl border border-slate-200/80 text-xs text-slate-800 leading-relaxed">
                      {selectedInstruction.clinical_summary_plain || selectedInstruction.condition_summary_plain || 'No narrative provided.'}
                    </div>
                  </div>

                  {/* Structured Action Items */}
                  <div>
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
                      Action Items & Treatment Directives ({selectedInstruction.items?.length || 0})
                    </h4>
                    {!selectedInstruction.items?.length ? (
                      <p className="text-xs text-slate-400 italic">No structured items recorded in this version.</p>
                    ) : (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        {selectedInstruction.items.map((it, idx) => (
                          <div key={idx} className="p-3 bg-white rounded-lg border border-slate-200 shadow-2xs">
                            <div className="flex items-center justify-between text-2xs mb-1">
                              <Badge variant="purple">{it.item_type}</Badge>
                              <span className="text-slate-400">Freq: {it.frequency_schedule || 'Standard'}</span>
                            </div>
                            <h5 className="font-bold text-xs text-slate-900 mt-1">{it.title}</h5>
                            <p className="text-xs text-slate-600 mt-0.5">{it.instruction_body}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Red Flag Warnings & Emergency Directives */}
                  <div>
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
                      Red Flag Warning Signs & Emergency Protocols
                    </h4>
                    <div className="p-4 bg-rose-50/60 rounded-xl border border-rose-200 text-xs text-rose-900 leading-relaxed">
                      <div className="font-semibold flex items-center gap-1.5 text-rose-700 mb-1">
                        <AlertTriangle className="w-3.5 h-3.5" />
                        Patient Red Flags
                      </div>
                      <p>{selectedInstruction.emergency_instructions_plain || selectedInstruction.condition_summary_plain || 'Standard hospital emergency instructions apply.'}</p>
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="p-12 text-center bg-white rounded-xl border border-slate-200 text-slate-400 text-xs">
                Select an instruction version on the left to inspect its complete clinical plan.
              </div>
            )}
          </div>
        </div>
      )}

      {/* Compose / Revision Modal */}
      <Modal
        isOpen={isComposeOpen}
        onClose={() => setIsComposeOpen(false)}
        title={composeMode === 'NEW_SERIES' ? 'Draft New Instruction Series' : `Draft Revision for Series ${revisionSeriesId?.slice(0, 8)}...`}
        subtitle="Clinical instructions must be reviewed and approved by an independent clinician before publication."
        maxWidth="2xl"
      >
        <form onSubmit={handleSubmitInstruction} className="space-y-4 text-xs">
          {composeMode === 'NEW_VERSION' && (
            <div className="p-3 bg-purple-50 border border-purple-200 rounded-lg space-y-1">
              <label className="block font-bold text-purple-900">
                Revision Reason (Required for Audit Trail) *
              </label>
              <input
                type="text"
                required
                value={revisionReason}
                onChange={(e) => setRevisionReason(e.target.value)}
                placeholder="e.g., Updated post-op diet schedule after day 3 follow-up"
                className="w-full p-2 border border-purple-300 rounded focus:ring-2 focus:ring-purple-500 bg-white"
              />
            </div>
          )}

          <div>
            <label className="block font-bold text-slate-700 mb-1">Instruction Title *</label>
            <input
              type="text"
              required
              value={formTitle}
              onChange={(e) => setFormTitle(e.target.value)}
              className="w-full p-2 border border-slate-300 rounded focus:ring-2 focus:ring-purple-500"
            />
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Clinical Summary & Recovery Goals *</label>
            <textarea
              required
              rows={3}
              value={formSummary}
              onChange={(e) => setFormSummary(e.target.value)}
              placeholder="Plain language explanation of condition, treatment, and expected recovery milestones..."
              className="w-full p-2 border border-slate-300 rounded focus:ring-2 focus:ring-purple-500"
            />
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Red Flags & Emergency Guidance *</label>
            <textarea
              required
              rows={2}
              value={formEmergency}
              onChange={(e) => setFormEmergency(e.target.value)}
              placeholder="Specific symptoms requiring urgent ED evaluation..."
              className="w-full p-2 border border-slate-300 rounded focus:ring-2 focus:ring-purple-500"
            />
          </div>

          {/* Action Items List */}
          <div className="space-y-2 pt-2 border-t border-slate-200">
            <div className="flex items-center justify-between">
              <label className="font-bold text-slate-700">Structured Action Directives</label>
              <button
                type="button"
                onClick={() =>
                  setFormItems([
                    ...formItems,
                    {
                      item_type: 'MEDICATION',
                      title: 'Medication Step',
                      instruction_body: '',
                      frequency_schedule: 'DAILY',
                      priority_rank: formItems.length + 1,
                    },
                  ])
                }
                className="text-purple-600 hover:text-purple-700 text-2xs font-semibold flex items-center gap-1"
              >
                <PlusCircle className="w-3.5 h-3.5" /> Add Directive
              </button>
            </div>

            {formItems.map((item, idx) => (
              <div key={idx} className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-2">
                <div className="grid grid-cols-3 gap-2">
                  <select
                    value={item.item_type}
                    onChange={(e) => {
                      const updated = [...formItems];
                      updated[idx].item_type = e.target.value;
                      setFormItems(updated);
                    }}
                    className="p-1.5 border border-slate-300 rounded text-xs bg-white"
                  >
                    <option value="ACTIVITY">ACTIVITY</option>
                    <option value="MEDICATION">MEDICATION</option>
                    <option value="WOUND_CARE">WOUND_CARE</option>
                    <option value="DIET">DIET</option>
                    <option value="FOLLOW_UP">FOLLOW_UP</option>
                    <option value="WARNING_SIGN">WARNING_SIGN</option>
                  </select>

                  <input
                    type="text"
                    placeholder="Directive Title"
                    value={item.title}
                    onChange={(e) => {
                      const updated = [...formItems];
                      updated[idx].title = e.target.value;
                      setFormItems(updated);
                    }}
                    className="col-span-2 p-1.5 border border-slate-300 rounded text-xs"
                  />
                </div>

                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    placeholder="Plain Language Instruction Body"
                    value={item.instruction_body}
                    onChange={(e) => {
                      const updated = [...formItems];
                      updated[idx].instruction_body = e.target.value;
                      setFormItems(updated);
                    }}
                    className="flex-1 p-1.5 border border-slate-300 rounded text-xs"
                  />
                  {formItems.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setFormItems(formItems.filter((_, i) => i !== idx))}
                      className="text-rose-500 hover:text-rose-700 p-1"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200">
            <button
              type="button"
              onClick={() => setIsComposeOpen(false)}
              className="px-4 py-2 border border-slate-300 rounded-lg text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 font-semibold disabled:opacity-50"
            >
              {submitting ? 'Saving Draft...' : 'Save Draft for Clinical Review'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
