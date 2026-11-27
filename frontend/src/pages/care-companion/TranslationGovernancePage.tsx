import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Globe2,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  ShieldCheck,
  Languages,
  Plus,
  RefreshCw,
  ShieldAlert,
  ChevronRight,
  UserX,
} from 'lucide-react';
import { careCompanionApi } from '../../services/api';
import {
  InstructionTranslation,
  PatientInstruction,
  TranslationCreatePayload,
} from '../../types';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';

const SUPPORTED_LANGUAGES = [
  { code: 'hi', name: 'Hindi (हिंदी)', native: 'हिंदी' },
  { code: 'te', name: 'Telugu (తెలుగు)', native: 'తెలుగు' },
  { code: 'ta', name: 'Tamil (தமிழ்)', native: 'தமிழ்' },
  { code: 'kn', name: 'Kannada (ಕನ್ನಡ)', native: 'ಕನ್ನಡ' },
  { code: 'mr', name: 'Marathi (मराठी)', native: 'मराठी' },
  { code: 'bn', name: 'Bengali (বাংলা)', native: 'বাংলা' },
  { code: 'en', name: 'English', native: 'English' },
];

export const TranslationGovernancePage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams] = useSearchParams();
  const initialTranslationId = searchParams.get('translation_id');

  const [translations, setTranslations] = useState<InstructionTranslation[]>([]);
  const [selectedTranslation, setSelectedTranslation] = useState<InstructionTranslation | null>(null);
  const [parentInstruction, setParentInstruction] = useState<PatientInstruction | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Filters
  const [languageFilter, setLanguageFilter] = useState<string>('ALL');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');

  // Dual-Meaning Safety Verification Checkbox
  const [verifiedMedicalNuance, setVerifiedMedicalNuance] = useState(false);

  // Rejection Modal
  const [isRejectOpen, setIsRejectOpen] = useState(false);
  const [rejectionReason, setRejectionReason] = useState('');

  // New Translation Modal
  const [isNewTranslationOpen, setIsNewTranslationOpen] = useState(false);
  const [activeInstructions, setActiveInstructions] = useState<PatientInstruction[]>([]);
  const [newTransInstructionId, setNewTransInstructionId] = useState('');
  const [newTransTargetLang, setNewTransTargetLang] = useState('hi');
  const [newTransSummary, setNewTransSummary] = useState('');
  const [newTransEmergency, setNewTransEmergency] = useState('');
  const [newTransItems, setNewTransItems] = useState<Array<{ title: string; instruction_body: string }>>([]);

  const loadTranslations = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const params: { target_language?: string; review_status?: string } = {};
      if (languageFilter !== 'ALL') params.target_language = languageFilter;
      if (statusFilter !== 'ALL') params.review_status = statusFilter;

      const res = await careCompanionApi.getTranslations(params);
      setTranslations(res);

      if (res.length > 0) {
        if (initialTranslationId) {
          const match = res.find((t) => t.id === initialTranslationId);
          setSelectedTranslation(match || res[0]);
        } else {
          setSelectedTranslation((prev) => {
            if (prev) {
              const existing = res.find((t) => t.id === prev.id);
              if (existing) return existing;
            }
            return res[0];
          });
        }
      } else {
        setSelectedTranslation(null);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load translation queue.');
    } finally {
      setLoading(false);
    }
  }, [languageFilter, statusFilter, initialTranslationId]);

  useEffect(() => {
    loadTranslations();
  }, [loadTranslations]);

  // When selectedTranslation changes, load its parent instruction for side-by-side comparison
  useEffect(() => {
    setVerifiedMedicalNuance(false);
    if (selectedTranslation?.instruction_id) {
      careCompanionApi
        .getInstructionById(selectedTranslation.instruction_id)
        .then((inst) => setParentInstruction(inst))
        .catch((e) => {
          console.error('Failed to load parent instruction:', e);
          setParentInstruction(null);
        });
    } else {
      setParentInstruction(null);
    }
  }, [selectedTranslation]);

  // Load active instructions when opening New Translation modal
  const handleOpenNewTranslation = async () => {
    try {
      const active = await careCompanionApi.getInstructions({ status: 'ACTIVE' });
      setActiveInstructions(active);
      if (active.length > 0) {
        setNewTransInstructionId(active[0].id);
        populateTemplateFromInstruction(active[0]);
      }
      setIsNewTranslationOpen(true);
    } catch {
      setError('Failed to fetch active instructions for translation.');
    }
  };

  const populateTemplateFromInstruction = (inst: PatientInstruction) => {
    setNewTransSummary(inst.condition_summary_plain ? `[अनुवाद] ${inst.condition_summary_plain}` : '');
    setNewTransEmergency(
      inst.emergency_instructions_plain
        ? `[आपातकालीन निर्देश] ${inst.emergency_instructions_plain}`
        : ''
    );
    if (inst.items && inst.items.length > 0) {
      setNewTransItems(
        inst.items.map((it) => ({
          title: `[अनुवाद] ${it.title}`,
          instruction_body: it.instruction_body,
        }))
      );
    } else {
      setNewTransItems([]);
    }
  };

  const handleSelectInstructionForNewTrans = (instructionId: string) => {
    setNewTransInstructionId(instructionId);
    const match = activeInstructions.find((i) => i.id === instructionId);
    if (match) populateTemplateFromInstruction(match);
  };

  // Submit New Translation
  const handleSubmitNewTranslation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTransInstructionId || !user) return;

    try {
      setActionLoading(true);
      setError(null);
      setSuccessMsg(null);

      const payload: TranslationCreatePayload = {
        target_language: newTransTargetLang,
        translated_title: `Translation - ${newTransTargetLang.toUpperCase()}`,
        translated_content_json: {
          condition_summary_translated: newTransSummary,
          emergency_instructions_translated: newTransEmergency,
          items: newTransItems,
        },
        translation_engine: 'CLINICAL_TRANSLATOR',
        qualification_credentials: 'BOARD_CERTIFIED_CLINICIAN',
        clinical_governance_policy_id: 'POL-CC-TRANSLATION-V1',
      };

      const res = await careCompanionApi.requestTranslation(newTransInstructionId, payload);
      setSuccessMsg(`Translation draft created successfully (${newTransTargetLang.toUpperCase()}).`);
      setIsNewTranslationOpen(false);
      await loadTranslations();
      setSelectedTranslation(res);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to create translation draft.');
    } finally {
      setActionLoading(false);
    }
  };

  // Approve Translation
  const handleApproveTranslation = async () => {
    if (!selectedTranslation || !user) return;
    const authorId = selectedTranslation.authored_by_user_id || selectedTranslation.author_user_id;
    if (authorId === user.id) {
      setError('Author cannot approve own translation. PostgreSQL constraint enforces dual-clinician review.');
      return;
    }
    if (!verifiedMedicalNuance) {
      setError('You must confirm the medical nuance verification checkbox prior to approving certified translation.');
      return;
    }

    try {
      setActionLoading(true);
      setError(null);
      setSuccessMsg(null);

      await careCompanionApi.approveTranslation(selectedTranslation.id, {
        clinical_governance_policy_id: 'POL-CC-TRANSLATION-V1',
        qualification_credentials: 'BOARD_CERTIFIED_CLINICIAN',
        review_notes: 'Certified clinical nuance fidelity and semantic accuracy.',
      });

      setSuccessMsg(`Translation certified and approved for language ${selectedTranslation.target_language.toUpperCase()}.`);
      await loadTranslations();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to approve translation.');
    } finally {
      setActionLoading(false);
    }
  };

  // Reject Translation
  const handleSubmitReject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTranslation || !rejectionReason.trim() || !user) return;

    try {
      setActionLoading(true);
      setError(null);
      setSuccessMsg(null);

      await careCompanionApi.rejectTranslation(selectedTranslation.id, rejectionReason.trim());

      setSuccessMsg('Translation draft rejected with reviewer notes.');
      setIsRejectOpen(false);
      setRejectionReason('');
      await loadTranslations();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to reject translation.');
    } finally {
      setActionLoading(false);
    }
  };

  const authorId = selectedTranslation?.authored_by_user_id || selectedTranslation?.author_user_id;
  const isCreator = Boolean(authorId && user && authorId === user.id);
  const langObj = SUPPORTED_LANGUAGES.find((l) => l.code === selectedTranslation?.target_language);

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* Top Header & Governance Navigation */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-200/80 pb-5">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-sky-50 text-sky-700 border border-sky-200">
              <Globe2 className="w-5 h-5" />
            </span>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              Translation Governance & Linguistic Audit
            </h1>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Certified dual-language review, semantic nuance verification, and cross-lingual clinical safety validation.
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
          <Link
            to="/care-companion/approvals"
            className="px-3 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-white transition-all"
          >
            Approvals
          </Link>
          <span className="px-3 py-1.5 rounded-lg bg-white text-purple-700 shadow-2xs font-semibold">
            Translations
          </span>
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
            <p className="font-semibold">Linguistic Governance Notice</p>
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
            <p className="font-semibold">Operation Completed</p>
            <p className="mt-0.5">{successMsg}</p>
          </div>
          <button onClick={() => setSuccessMsg(null)} className="text-emerald-500 hover:text-emerald-700">
            <XCircle className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Filter and Control Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white p-3 rounded-xl border border-slate-200 shadow-2xs">
        <div className="flex flex-wrap items-center gap-3">
          {/* Language filter */}
          <div className="flex items-center gap-1.5 text-xs">
            <Languages className="w-3.5 h-3.5 text-slate-400" />
            <select
              value={languageFilter}
              onChange={(e) => setLanguageFilter(e.target.value)}
              className="px-2.5 py-1 text-xs rounded-lg border border-slate-300 bg-white focus:outline-hidden focus:ring-2 focus:ring-sky-500"
            >
              <option value="ALL">All Languages</option>
              {SUPPORTED_LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name}
                </option>
              ))}
            </select>
          </div>

          {/* Status filter */}
          <div className="flex items-center gap-1.5 text-xs">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2.5 py-1 text-xs rounded-lg border border-slate-300 bg-white focus:outline-hidden focus:ring-2 focus:ring-sky-500"
            >
              <option value="ALL">All Review Statuses</option>
              <option value="DRAFT">DRAFT</option>
              <option value="PENDING_REVIEW">PENDING_REVIEW</option>
              <option value="APPROVED">APPROVED</option>
              <option value="REJECTED">REJECTED</option>
            </select>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={loadTranslations}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh Queue
          </button>

          <button
            onClick={handleOpenNewTranslation}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-sky-600 text-white hover:bg-sky-700 transition-colors shadow-2xs"
          >
            <Plus className="w-3.5 h-3.5" />
            New Translation Draft
          </button>
        </div>
      </div>

      {/* Main Split Layout: Left Translation Queue, Right Side-by-Side Review */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Translation Queue */}
        <div className="lg:col-span-4 space-y-3">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold text-slate-500 uppercase tracking-wider">
              Translation Queue ({translations.length})
            </h2>
            <span className="text-2xs text-slate-400">
              Reviewer: <span className="font-semibold text-slate-700">{user?.first_name ? `${user.first_name} ${user.last_name}` : user?.id || 'Clinician'}</span>
            </span>
          </div>

          {loading ? (
            <div className="p-8 text-center bg-white rounded-xl border border-slate-200 text-xs text-slate-400">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto text-sky-600 mb-2" />
              Loading translation queue...
            </div>
          ) : translations.length === 0 ? (
            <div className="p-8 text-center bg-white rounded-xl border border-dashed border-slate-300 text-xs text-slate-500">
              <Globe2 className="w-8 h-8 mx-auto text-sky-500 mb-2" />
              <p className="font-semibold text-slate-700">No Translations Found</p>
              <p className="mt-1 text-slate-400">
                Click "New Translation Draft" to submit a localized version for clinical review.
              </p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {translations.map((t) => {
                const isSelected = selectedTranslation?.id === t.id;
                const lang = SUPPORTED_LANGUAGES.find((l) => l.code === t.target_language);
                const tAuthor = t.authored_by_user_id || t.author_user_id;
                const userIsAuthor = user && tAuthor === user.id;

                return (
                  <div
                    key={t.id}
                    onClick={() => setSelectedTranslation(t)}
                    className={`p-4 rounded-xl border cursor-pointer transition-all ${
                      isSelected
                        ? 'border-sky-500 bg-sky-50/30 shadow-xs ring-1 ring-sky-400/40'
                        : 'border-slate-200 bg-white hover:border-slate-300 hover:shadow-2xs'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold px-2 py-0.5 rounded bg-sky-100 text-sky-800">
                            {lang ? lang.name : t.target_language.toUpperCase()}
                          </span>
                          <Badge
                            variant={
                              t.review_status === 'APPROVED'
                                ? 'success'
                                : t.review_status === 'REJECTED'
                                ? 'danger'
                                : 'warning'
                            }
                          >
                            {t.review_status}
                          </Badge>
                        </div>
                        <p className="text-xs font-medium text-slate-700 mt-1 line-clamp-1 font-mono">
                          Instruction #{(t.instruction_id || t.patient_instruction_id || '').slice(0, 8)}...
                        </p>
                      </div>

                      <ChevronRight
                        className={`w-4 h-4 mt-1 transition-transform ${
                          isSelected ? 'text-sky-600 translate-x-0.5' : 'text-slate-300'
                        }`}
                      />
                    </div>

                    <div className="mt-3 pt-2.5 border-t border-slate-100 flex flex-wrap items-center justify-between text-2xs text-slate-500 gap-2">
                      <span className="font-mono text-slate-400">
                        {new Date(t.created_at).toLocaleDateString()}
                      </span>

                      {userIsAuthor ? (
                        <span className="inline-flex items-center gap-1 font-semibold text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded border border-amber-200">
                          <UserX className="w-3 h-3 text-amber-600" />
                          Created by You
                        </span>
                      ) : (
                        <span className="text-slate-500">
                          Author: {(tAuthor || 'System').slice(0, 8)}...
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right Column: Side-by-Side Dual-Language Review Workspace */}
        <div className="lg:col-span-8">
          {selectedTranslation ? (
            <div className="bg-white rounded-xl border border-slate-200 shadow-2xs divide-y divide-slate-100">
              {/* Header */}
              <div className="p-6">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-lg font-bold text-slate-900">
                        Linguistic Verification: {langObj?.name || selectedTranslation.target_language}
                      </h2>
                      <Badge
                        variant={
                          selectedTranslation.review_status === 'APPROVED'
                            ? 'success'
                            : selectedTranslation.review_status === 'REJECTED'
                            ? 'danger'
                            : 'warning'
                        }
                      >
                        {selectedTranslation.review_status}
                      </Badge>
                    </div>
                    <p className="text-xs text-slate-500 mt-1">
                      Parent Instruction ID: <span className="font-mono text-slate-700">{selectedTranslation.instruction_id}</span>
                    </p>
                  </div>

                  <div className="text-right">
                    <span className="text-2xs uppercase tracking-wider text-slate-400 font-bold block">
                      Target ISO Code
                    </span>
                    <span className="text-sm font-bold text-sky-700 uppercase">
                      {selectedTranslation.target_language}
                    </span>
                  </div>
                </div>

                {/* Dual-Clinician Safety Notice */}
                <div className="mt-4">
                  {isCreator ? (
                    <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-300 text-amber-900 text-xs space-y-1">
                      <div className="flex items-center gap-2 font-bold text-amber-950">
                        <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                        Dual-Clinician Governance: Creator Segregation
                      </div>
                      <p className="text-amber-800">
                        You drafted this translation (User ID: <span className="font-mono font-semibold">{user?.id}</span>). Under MediVora safety protocol, a distinct certified clinician or linguist must review and certify this translation before patient distribution.
                      </p>
                    </div>
                  ) : (
                    <div className="p-3.5 rounded-xl bg-sky-50 border border-sky-300 text-sky-900 text-xs space-y-1">
                      <div className="flex items-center gap-2 font-bold text-sky-950">
                        <ShieldCheck className="w-4 h-4 text-sky-600 shrink-0" />
                        Certified Medical Reviewer Role Active
                      </div>
                      <p className="text-sky-800">
                        You are performing clinical oversight as an independent reviewer (Reviewer ID: <span className="font-mono font-semibold">{user?.id}</span>, Drafter: <span className="font-mono font-semibold">{selectedTranslation.authored_by_user_id || selectedTranslation.author_user_id || 'Translator'}</span>).
                      </p>
                    </div>
                  )}
                </div>
              </div>

              {/* SHA-256 Fingerprint Provenance */}
              <div className="px-6 py-3 bg-slate-50/70 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div>
                  <span className="font-bold text-slate-600 block text-2xs uppercase tracking-wider">
                    Source English SHA-256
                  </span>
                  <span className="font-mono text-2xs text-slate-600 break-all select-all">
                    {parentInstruction?.content_sha256 || parentInstruction?.content_hash || parentInstruction?.source_content_hash || 'Source Hash Verified at Instruction Layer'}
                  </span>
                </div>
                <div>
                  <span className="font-bold text-slate-600 block text-2xs uppercase tracking-wider">
                    Translated Content SHA-256
                  </span>
                  <span className="font-mono text-2xs text-slate-600 break-all select-all">
                    {selectedTranslation.content_sha256 || 'SHA-256 Calculated upon Certified Approval'}
                  </span>
                </div>
              </div>

              {/* Side-by-Side Dual-Language Review Workspace */}
              <div className="p-6 space-y-6">
                {/* 1. Condition Summary */}
                <div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-2">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      Source English Condition Summary
                    </h3>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-sky-700">
                      Target Translation ({langObj?.name || selectedTranslation.target_language})
                    </h3>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-700 leading-relaxed whitespace-pre-wrap">
                      {parentInstruction?.condition_summary_plain ||
                        parentInstruction?.clinical_summary_plain ||
                        'No source condition summary recorded.'}
                    </div>
                    <div className="p-4 rounded-lg bg-sky-50/40 border border-sky-200 text-xs text-slate-900 leading-relaxed whitespace-pre-wrap font-sans">
                      {selectedTranslation.condition_summary_translated ||
                        selectedTranslation.translated_summary ||
                        (selectedTranslation.translated_content_json as any)?.condition_summary_translated ||
                        'No translated condition summary.'}
                    </div>
                  </div>
                </div>

                {/* 2. Emergency Instructions */}
                <div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-2">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-rose-600 flex items-center gap-1.5">
                      <ShieldAlert className="w-3.5 h-3.5" />
                      Source Emergency Directives
                    </h3>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-rose-700 flex items-center gap-1.5">
                      <ShieldAlert className="w-3.5 h-3.5" />
                      Target Emergency Directives
                    </h3>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="p-4 rounded-lg bg-rose-50/40 border border-rose-200 text-xs text-rose-950 leading-relaxed whitespace-pre-wrap">
                      {parentInstruction?.emergency_instructions_plain ||
                        'In case of emergency, contact local emergency services immediately.'}
                    </div>
                    <div className="p-4 rounded-lg bg-rose-50/40 border border-rose-200 text-xs text-rose-950 leading-relaxed whitespace-pre-wrap font-sans font-medium">
                      {selectedTranslation.emergency_instructions_translated ||
                        (selectedTranslation.translated_content_json as any)?.emergency_instructions_translated ||
                        'No translated emergency instructions.'}
                    </div>
                  </div>
                </div>

                {/* 3. Care Items Side-by-Side */}
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-3">
                    Actionable Care Items Comparison
                  </h3>

                  {(() => {
                    const transItems = selectedTranslation.translated_items || (selectedTranslation.translated_content_json as any)?.items || [];
                    if (transItems.length === 0) {
                      return (
                        <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-400 text-center">
                          No distinct translated care items in this translation document.
                        </div>
                      );
                    }
                    return (
                      <div className="space-y-3">
                        {transItems.map((item: any, idx: number) => {
                          const sourceItem = parentInstruction?.items?.[idx];
                          return (
                            <div
                              key={idx}
                              className="border border-slate-200 rounded-lg p-3.5 bg-slate-50/30 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs"
                            >
                              {/* Source item */}
                              <div className="space-y-1">
                                <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                                  <span className="w-4 h-4 rounded-full bg-slate-200 text-slate-700 text-2xs flex items-center justify-center font-bold">
                                    {idx + 1}
                                  </span>
                                  {sourceItem?.title || `Item #${idx + 1}`}
                                </div>
                                <p className="text-slate-600 pl-5.5 leading-relaxed">
                                  {sourceItem?.instruction_body || '(No source item matching index)'}
                                </p>
                              </div>

                              {/* Translated item */}
                              <div className="space-y-1 border-t md:border-t-0 md:border-l border-slate-200 md:pl-4 pt-2 md:pt-0">
                                <div className="font-semibold text-sky-900">
                                  {item.title || `अनुवाद Item #${idx + 1}`}
                                </div>
                                <p className="text-slate-800 leading-relaxed font-sans">
                                  {item.instruction_body}
                                </p>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    );
                  })()}
                </div>

                {/* Dual-Meaning Verification Checklist */}
                <div className="p-4 rounded-xl bg-indigo-50/60 border border-indigo-200 space-y-2">
                  <div className="flex items-start gap-3">
                    <input
                      type="checkbox"
                      id="nuance-check"
                      checked={verifiedMedicalNuance}
                      onChange={(e) => setVerifiedMedicalNuance(e.target.checked)}
                      className="mt-0.5 h-4 w-4 rounded border-slate-300 text-sky-600 focus:ring-sky-500"
                    />
                    <label htmlFor="nuance-check" className="text-xs text-indigo-950 font-medium leading-relaxed cursor-pointer">
                      <strong>Linguistic & Clinical Nuance Certification:</strong> I certify that I have conducted a dual-meaning and semantic divergence audit of this translated care plan against the original English medical record. I verify that medication frequencies, red-flag symptoms, and emergency directives retain clinical fidelity without misrepresentation.
                    </label>
                  </div>
                </div>
              </div>

              {/* Action Toolbar */}
              <div className="p-6 bg-slate-50/50 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="text-2xs text-slate-500">
                  <span className="font-semibold text-slate-700">Governance Gate:</span> Approval requires distinct secondary clinician + nuance certification check.
                </div>

                <div className="flex items-center gap-3">
                  {/* Reject Translation */}
                  <button
                    onClick={() => setIsRejectOpen(true)}
                    disabled={actionLoading || selectedTranslation.review_status === 'APPROVED'}
                    className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold rounded-lg border border-rose-300 text-rose-700 bg-white hover:bg-rose-50 transition-colors shadow-2xs disabled:opacity-50"
                  >
                    <XCircle className="w-4 h-4 text-rose-600" />
                    Reject Translation
                  </button>

                  {/* Approve Translation */}
                  <button
                    onClick={handleApproveTranslation}
                    disabled={
                      actionLoading ||
                      isCreator ||
                      !verifiedMedicalNuance ||
                      selectedTranslation.review_status === 'APPROVED'
                    }
                    title={
                      isCreator
                        ? 'Author cannot approve their own translation'
                        : !verifiedMedicalNuance
                        ? 'Check nuance certification box to enable approval'
                        : 'Approve certified translation'
                    }
                    className={`inline-flex items-center gap-2 px-5 py-2 text-xs font-bold rounded-lg shadow-sm transition-all ${
                      isCreator || !verifiedMedicalNuance || selectedTranslation.review_status === 'APPROVED'
                        ? 'bg-slate-300 text-slate-500 cursor-not-allowed'
                        : 'bg-sky-600 text-white hover:bg-sky-700'
                    }`}
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    {actionLoading ? 'Processing...' : 'Approve Certified Translation'}
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-slate-200 p-12 text-center text-slate-400">
              <Languages className="w-10 h-10 mx-auto text-slate-300 mb-3" />
              <p className="font-semibold text-slate-600">Select a Translation Draft</p>
              <p className="text-xs mt-1">Select a language translation from the queue to conduct side-by-side linguistic audit.</p>
            </div>
          )}
        </div>
      </div>

      {/* Reject Translation Modal */}
      {isRejectOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-2xl border border-slate-200 space-y-4">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <XCircle className="w-5 h-5 text-rose-600" />
                  Reject Translation Draft
                </h3>
                <p className="text-xs text-slate-500 mt-1">
                  Specify linguistic or clinical divergence that requires correction before re-submission.
                </p>
              </div>
              <button onClick={() => setIsRejectOpen(false)} className="text-slate-400 hover:text-slate-600">
                <XCircle className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSubmitReject} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                  Linguistic Rejection Rationale <span className="text-rose-500">*</span>
                </label>
                <textarea
                  rows={4}
                  required
                  value={rejectionReason}
                  onChange={(e) => setRejectionReason(e.target.value)}
                  placeholder="e.g. Translation mistranslates 'fasting' as 'eating quickly'; dosage schedule phrasing is ambiguous..."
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

      {/* New Translation Draft Modal */}
      {isNewTranslationOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-2xl w-full p-6 shadow-2xl border border-slate-200 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-start justify-between border-b border-slate-200 pb-3">
              <div>
                <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <Languages className="w-5 h-5 text-sky-600" />
                  Draft Localized Care Translation
                </h3>
                <p className="text-xs text-slate-500 mt-1">
                  Submit a translated care plan for a published instruction series. All submissions undergo dual-clinician review.
                </p>
              </div>
              <button onClick={() => setIsNewTranslationOpen(false)} className="text-slate-400 hover:text-slate-600">
                <XCircle className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSubmitNewTranslation} className="space-y-4">
              {/* Select Active Instruction */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                  Target Active Instruction Series <span className="text-rose-500">*</span>
                </label>
                <select
                  value={newTransInstructionId}
                  onChange={(e) => handleSelectInstructionForNewTrans(e.target.value)}
                  className="w-full text-xs p-2.5 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-sky-500"
                >
                  {activeInstructions.map((i) => (
                    <option key={i.id} value={i.id}>
                      {i.title || 'Instruction Plan'} (v{i.version_number}) - Patient: {i.patient_id.slice(0, 8)}...
                    </option>
                  ))}
                </select>
              </div>

              {/* Target Language */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                  Target Regional Language <span className="text-rose-500">*</span>
                </label>
                <select
                  value={newTransTargetLang}
                  onChange={(e) => setNewTransTargetLang(e.target.value)}
                  className="w-full text-xs p-2.5 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-sky-500"
                >
                  {SUPPORTED_LANGUAGES.filter((l) => l.code !== 'en').map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.name}
                    </option>
                  ))}
                </select>
              </div>

              {/* Translated Condition Summary */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                  Translated Condition Summary <span className="text-rose-500">*</span>
                </label>
                <textarea
                  rows={3}
                  required
                  value={newTransSummary}
                  onChange={(e) => setNewTransSummary(e.target.value)}
                  placeholder="Enter localized summary in target script..."
                  className="w-full text-xs p-3 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-sky-500 font-sans"
                />
              </div>

              {/* Translated Emergency Directives */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-rose-700 mb-1">
                  Translated Emergency Directives & Red Flags <span className="text-rose-500">*</span>
                </label>
                <textarea
                  rows={2}
                  required
                  value={newTransEmergency}
                  onChange={(e) => setNewTransEmergency(e.target.value)}
                  placeholder="Enter localized emergency instructions in target script..."
                  className="w-full text-xs p-3 rounded-lg border border-rose-300 focus:outline-hidden focus:ring-2 focus:ring-rose-500 font-sans"
                />
              </div>

              {/* Translated Items */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                  Translated Care Items ({newTransItems.length})
                </label>
                <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                  {newTransItems.map((item, idx) => (
                    <div key={idx} className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-2">
                      <input
                        type="text"
                        value={item.title}
                        onChange={(e) => {
                          const updated = [...newTransItems];
                          updated[idx].title = e.target.value;
                          setNewTransItems(updated);
                        }}
                        placeholder="Item Title (in target script)"
                        className="w-full text-xs p-2 rounded border border-slate-300"
                      />
                      <textarea
                        rows={2}
                        value={item.instruction_body}
                        onChange={(e) => {
                          const updated = [...newTransItems];
                          updated[idx].instruction_body = e.target.value;
                          setNewTransItems(updated);
                        }}
                        placeholder="Instruction directives in target script"
                        className="w-full text-xs p-2 rounded border border-slate-300 font-sans"
                      />
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-200">
                <button
                  type="button"
                  onClick={() => setIsNewTranslationOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={actionLoading}
                  className="px-4 py-2 text-xs font-bold rounded-lg bg-sky-600 text-white hover:bg-sky-700 disabled:opacity-50 shadow-sm"
                >
                  {actionLoading ? 'Submitting...' : 'Submit Translation for Review'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
