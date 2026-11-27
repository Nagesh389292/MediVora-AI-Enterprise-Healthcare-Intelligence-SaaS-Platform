import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ShieldAlert,
  PhoneCall,
  Ambulance,
  Building2,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Save,
  HelpCircle,
} from 'lucide-react';
import { careCompanionApi } from '../../services/api';
import { EmergencyProfileUpdatePayload } from '../../types';
import { Badge } from '../../components/common/Badge';

export const EmergencyProfileAdminPage: React.FC = () => {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Form Fields
  const [jurisdictionCode, setJurisdictionCode] = useState('IN-TS');
  const [primaryNumber, setPrimaryNumber] = useState('');
  const [ambulanceNumber, setAmbulanceNumber] = useState('');
  const [edHotline, setEdHotline] = useState('');
  const [erRoutingPath, setErRoutingPath] = useState('EMERGENCY_DEPARTMENT_MAIN');
  const [isActive, setIsActive] = useState(true);
  const [bannersJsonStr, setBannersJsonStr] = useState('{}');
  const [keywordsJsonStr, setKeywordsJsonStr] = useState('[]');
  const [jsonError, setJsonError] = useState<string | null>(null);

  const loadProfile = async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await careCompanionApi.getEmergencyProfile();
      setJurisdictionCode(res.jurisdiction_code || 'IN-TS');
      setPrimaryNumber(res.primary_emergency_number || '');
      setAmbulanceNumber(res.ambulance_dispatch_number || '');
      setEdHotline(res.hospital_ed_hotline || '');
      setErRoutingPath(res.er_routing_path || 'EMERGENCY_DEPARTMENT_MAIN');
      setIsActive(res.is_active);
      setBannersJsonStr(JSON.stringify(res.localized_emergency_banners_json || {}, null, 2));
      setKeywordsJsonStr(JSON.stringify(res.emergency_trigger_keywords_json || [], null, 2));
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load hospital emergency profile.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProfile();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setJsonError(null);
    setError(null);
    setSuccessMsg(null);

    // Validate JSON fields
    let parsedBanners = {};
    let parsedKeywords = [];
    try {
      parsedBanners = JSON.parse(bannersJsonStr);
    } catch {
      setJsonError('Invalid JSON format in Localized Emergency Banners.');
      return;
    }

    try {
      parsedKeywords = JSON.parse(keywordsJsonStr);
      if (!Array.isArray(parsedKeywords)) {
        setJsonError('Trigger keywords must be a JSON array of strings.');
        return;
      }
    } catch {
      setJsonError('Invalid JSON format in Emergency Trigger Keywords.');
      return;
    }

    try {
      setSaving(true);
      const payload: EmergencyProfileUpdatePayload = {
        jurisdiction_code: jurisdictionCode.trim(),
        primary_emergency_number: primaryNumber.trim() || undefined,
        ambulance_dispatch_number: ambulanceNumber.trim() || undefined,
        hospital_ed_hotline: edHotline.trim() || undefined,
        er_routing_path: erRoutingPath.trim(),
        localized_emergency_banners_json: parsedBanners,
        emergency_trigger_keywords_json: parsedKeywords,
        is_active: isActive,
      };

      await careCompanionApi.updateEmergencyProfile(payload);
      setSuccessMsg('Hospital emergency profile and fallback routing updated successfully.');
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to update emergency profile.');
    } finally {
      setSaving(false);
    }
  };

  // Preview of emergency banner based on current form / profile state
  const isProfileOperational = isActive && (primaryNumber || ambulanceNumber || edHotline);

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* Top Header & Governance Navigation */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-200/80 pb-5">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-rose-50 text-rose-700 border border-rose-200">
              <ShieldAlert className="w-5 h-5" />
            </span>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              Emergency Profile Administration
            </h1>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Configure jurisdictional emergency dispatch, ED escalation hotlines, and number-free fallback safety directives.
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
          <Link
            to="/care-companion/translations"
            className="px-3 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-white transition-all"
          >
            Translations
          </Link>
          <span className="px-3 py-1.5 rounded-lg bg-white text-rose-700 shadow-2xs font-semibold">
            Emergency Profile
          </span>
        </div>
      </div>

      {/* Notifications */}
      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-3 text-rose-800 text-xs">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" />
          <div className="flex-1">
            <p className="font-semibold">Administration Error</p>
            <p className="mt-0.5">{error}</p>
          </div>
          <button onClick={() => setError(null)} className="text-rose-500 hover:text-rose-700">
            <XCircle className="w-4 h-4" />
          </button>
        </div>
      )}

      {jsonError && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 flex items-start gap-3 text-amber-800 text-xs">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
          <div className="flex-1">
            <p className="font-semibold">Schema Syntax Warning</p>
            <p className="mt-0.5">{jsonError}</p>
          </div>
          <button onClick={() => setJsonError(null)} className="text-amber-500 hover:text-amber-700">
            <XCircle className="w-4 h-4" />
          </button>
        </div>
      )}

      {successMsg && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-3 text-emerald-800 text-xs">
          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-emerald-600" />
          <div className="flex-1">
            <p className="font-semibold">Configuration Synchronized</p>
            <p className="mt-0.5">{successMsg}</p>
          </div>
          <button onClick={() => setSuccessMsg(null)} className="text-emerald-500 hover:text-emerald-700">
            <XCircle className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Safety Boundary Directives & Diagnostic Clarification */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Safety Rule Card */}
        <div className="p-4 rounded-xl bg-rose-50/70 border border-rose-200 text-xs text-rose-950 space-y-2">
          <div className="flex items-center gap-2 font-bold text-rose-900">
            <ShieldAlert className="w-4 h-4 text-rose-600 shrink-0" />
            Safety Boundary: Zero Hardcoded Emergency Numbers
          </div>
          <p className="text-rose-800 leading-relaxed text-2xs">
            MediVora strictly forbids hardcoding default emergency numbers (such as 911). All emergency numbers must be explicitly configured per organization. If unconfigured or inactive, the system strictly falls back to safe <strong>number-free emergency directives</strong>:
          </p>
          <div className="p-2.5 rounded bg-white/80 border border-rose-200 font-medium text-rose-900 text-2xs italic">
            "In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services."
          </div>
        </div>

        {/* Escalation Score Heuristic Card */}
        <div className="p-4 rounded-xl bg-purple-50/70 border border-purple-200 text-xs text-purple-950 space-y-2">
          <div className="flex items-center gap-2 font-bold text-purple-900">
            <HelpCircle className="w-4 h-4 text-purple-600 shrink-0" />
            Clinical Clarification: 8.0 Score Threshold
          </div>
          <p className="text-purple-800 leading-relaxed text-2xs">
            The <strong>8.0 escalation threshold</strong> is an internal administrative heuristic escalation aid designed to prioritize clinician review for patients exhibiting severe teach-back misunderstanding.
          </p>
          <div className="p-2.5 rounded bg-white/80 border border-purple-200 text-2xs text-purple-900 font-semibold">
            It is NOT a validated diagnostic model, predictive triage score, or clinical prognostic tool. It does not replace medical judgment.
          </div>
        </div>
      </div>

      {/* Live Emergency Directive Preview Banner */}
      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-2xs space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
            <PhoneCall className="w-4 h-4 text-rose-600" />
            Live Emergency Directive Preview (Patient Viewport)
          </h2>
          <Badge variant={isProfileOperational ? 'success' : 'warning'}>
            {isProfileOperational ? 'Active Configured Profile' : 'Safe Number-Free Fallback'}
          </Badge>
        </div>

        {isProfileOperational ? (
          <div className="p-4 rounded-lg bg-rose-600 text-white flex flex-col md:flex-row md:items-center justify-between gap-4 shadow-sm">
            <div className="space-y-1">
              <div className="flex items-center gap-2 font-bold text-sm">
                <ShieldAlert className="w-5 h-5 text-rose-200" />
                Medical Emergency Assistance ({jurisdictionCode})
              </div>
              <p className="text-xs text-rose-100">
                If you experience severe chest pain, shortness of breath, sudden weakness, or acute distress:
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {primaryNumber && (
                <div className="px-3 py-1.5 rounded-md bg-white/20 backdrop-blur-xs text-xs font-bold text-white flex items-center gap-1.5">
                  <PhoneCall className="w-3.5 h-3.5 text-rose-200" />
                  Primary: {primaryNumber}
                </div>
              )}
              {ambulanceNumber && (
                <div className="px-3 py-1.5 rounded-md bg-white/20 backdrop-blur-xs text-xs font-bold text-white flex items-center gap-1.5">
                  <Ambulance className="w-3.5 h-3.5 text-rose-200" />
                  Ambulance: {ambulanceNumber}
                </div>
              )}
              {edHotline && (
                <div className="px-3 py-1.5 rounded-md bg-white text-rose-900 text-xs font-bold flex items-center gap-1.5 shadow-2xs">
                  <Building2 className="w-3.5 h-3.5 text-rose-600" />
                  Hospital ED: {edHotline}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="p-4 rounded-lg bg-amber-500 text-slate-950 flex items-center gap-3 font-semibold text-xs shadow-2xs">
            <ShieldAlert className="w-5 h-5 shrink-0 text-slate-950" />
            <div>
              <p className="font-bold">Medical Emergency Fallback Active</p>
              <p className="font-normal text-xs mt-0.5">
                "In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services."
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Configuration Form */}
      <form onSubmit={handleSave} className="bg-white rounded-xl border border-slate-200 shadow-2xs divide-y divide-slate-100">
        <div className="p-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Facility Emergency Configuration
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Maintain facility emergency routing, dispatch numbers, and multilingual alert banners.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <label className="text-xs font-semibold text-slate-700 cursor-pointer" htmlFor="is-active-toggle">
                Profile Active:
              </label>
              <input
                id="is-active-toggle"
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-purple-600 focus:ring-purple-500 cursor-pointer"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Jurisdiction Code */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                Jurisdiction Code (ISO 3166-2) <span className="text-rose-500">*</span>
              </label>
              <input
                type="text"
                required
                value={jurisdictionCode}
                onChange={(e) => setJurisdictionCode(e.target.value)}
                placeholder="e.g. IN-TS, US-CA, GB-ENG"
                className="w-full text-xs p-2.5 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-purple-500 uppercase"
              />
            </div>

            {/* ER Routing Path */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                Emergency Department Routing Path <span className="text-rose-500">*</span>
              </label>
              <input
                type="text"
                required
                value={erRoutingPath}
                onChange={(e) => setErRoutingPath(e.target.value)}
                placeholder="e.g. EMERGENCY_DEPARTMENT_MAIN"
                className="w-full text-xs p-2.5 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-purple-500 font-mono"
              />
            </div>

            {/* Primary Emergency Number */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                Primary Regional Emergency Number (e.g. 112, 108)
              </label>
              <input
                type="text"
                value={primaryNumber}
                onChange={(e) => setPrimaryNumber(e.target.value)}
                placeholder="Leave blank to trigger number-free fallback"
                className="w-full text-xs p-2.5 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-purple-500"
              />
            </div>

            {/* Ambulance Dispatch Number */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                Ambulance Dispatch Number (e.g. 108, 102)
              </label>
              <input
                type="text"
                value={ambulanceNumber}
                onChange={(e) => setAmbulanceNumber(e.target.value)}
                placeholder="Direct EMS hotline"
                className="w-full text-xs p-2.5 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-purple-500"
              />
            </div>

            {/* Hospital ED Hotline */}
            <div className="md:col-span-2">
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                Facility Emergency Department Rapid Response Hotline
              </label>
              <input
                type="text"
                value={edHotline}
                onChange={(e) => setEdHotline(e.target.value)}
                placeholder="e.g. +91-40-2360-7777 (24/7 Triage Desk)"
                className="w-full text-xs p-2.5 rounded-lg border border-slate-300 focus:outline-hidden focus:ring-2 focus:ring-purple-500"
              />
            </div>
          </div>
        </div>

        {/* JSON Configurations */}
        <div className="p-6 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Localized Emergency Banners JSON */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                Localized Emergency Banners (JSON Map)
              </label>
              <p className="text-2xs text-slate-400 mb-1.5">
                Keyed by ISO language code (e.g. "en", "hi", "te") with localized emergency wording.
              </p>
              <textarea
                rows={6}
                value={bannersJsonStr}
                onChange={(e) => setBannersJsonStr(e.target.value)}
                className="w-full text-xs p-3 font-mono rounded-lg border border-slate-300 bg-slate-50 focus:outline-hidden focus:ring-2 focus:ring-purple-500"
              />
            </div>

            {/* Emergency Trigger Keywords JSON */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1">
                Emergency Trigger Keywords (JSON Array)
              </label>
              <p className="text-2xs text-slate-400 mb-1.5">
                Symptom keywords that immediately trigger urgent review escalation if mentioned in teach-back.
              </p>
              <textarea
                rows={6}
                value={keywordsJsonStr}
                onChange={(e) => setKeywordsJsonStr(e.target.value)}
                className="w-full text-xs p-3 font-mono rounded-lg border border-slate-300 bg-slate-50 focus:outline-hidden focus:ring-2 focus:ring-purple-500"
              />
            </div>
          </div>
        </div>

        {/* Footer & Submit */}
        <div className="p-6 bg-slate-50/50 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="text-2xs text-slate-500">
            <span className="font-semibold text-slate-700">Governance Policy:</span> Changes are immediately active across all connected patient channels.
          </div>

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={loadProfile}
              disabled={loading || saving}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold rounded-lg border border-slate-300 text-slate-700 bg-white hover:bg-slate-50 transition-colors shadow-2xs"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Reset
            </button>

            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 px-5 py-2 text-xs font-bold rounded-lg bg-purple-600 text-white hover:bg-purple-700 shadow-sm transition-all disabled:opacity-50"
            >
              <Save className="w-4 h-4" />
              {saving ? 'Saving...' : 'Save Emergency Profile'}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
};
