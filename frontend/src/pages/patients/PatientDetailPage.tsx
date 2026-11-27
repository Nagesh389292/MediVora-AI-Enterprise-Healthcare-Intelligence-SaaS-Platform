import React, { useCallback, useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  Activity,
  FileText,
  AlertTriangle,
  ShieldAlert,
  FlaskConical,
  Stethoscope,
  Plus,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import { patientApi } from '../../services/api';
import { LongitudinalPatientChart } from '../../types';
import { Badge, AllergyBadge } from '../../components/common/Badge';
import { NewEncounterModal } from '../../components/clinical/NewEncounterModal';
import { NewLabOrderModal } from '../../components/clinical/NewLabOrderModal';
import { AllergyReconciliationModal } from '../../components/clinical/AllergyReconciliationModal';
import { PatientRiskInsightCard } from '../../components/predictive/PatientRiskInsightCard';

export const PatientDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const [chart, setChart] = useState<LongitudinalPatientChart | null>(null);
  const [activeTab, setActiveTab] = useState<'encounters' | 'vitals' | 'conditions' | 'labs'>('encounters');
  const [expandedEncounterId, setExpandedEncounterId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Modal triggers
  const [isEncounterModalOpen, setIsEncounterModalOpen] = useState(false);
  const [isLabOrderModalOpen, setIsLabOrderModalOpen] = useState(false);
  const [isAllergyModalOpen, setIsAllergyModalOpen] = useState(false);

  const loadChart = useCallback(async () => {
    if (!id) return;
    setIsLoading(true);
    try {
      const data = await patientApi.getPatientChart(id);
      setChart(data);
      if (data.encounters.length > 0) {
        setExpandedEncounterId(data.encounters[0].id);
      }
    } catch (err) {
      console.error('Failed to load patient chart', err);
    } finally {
      setIsLoading(false);
    }
  }, [id]);

  useEffect(() => {
    loadChart();
  }, [loadChart]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-[400px]">
        <div className="text-center space-y-2">
          <div className="w-10 h-10 border-3 border-teal-600 border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-xs text-slate-500 dark:text-slate-400 font-medium">Loading longitudinal clinical EHR...</p>
        </div>
      </div>
    );
  }

  if (!chart) {
    return (
      <div className="p-8 text-center ui-surface rounded-xl">
        <AlertTriangle className="w-8 h-8 text-amber-500 mx-auto mb-2" />
        <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">Patient Record Not Accessible</h3>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
          The requested patient chart could not be retrieved or is restricted under role scoping.
        </p>
        <button
          onClick={() => navigate('/patients')}
          className="mt-4 px-4 py-2 text-xs font-semibold text-teal-700 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/60 border border-teal-200 dark:border-teal-800 rounded-lg hover:bg-teal-100 dark:hover:bg-teal-900/50"
        >
          Return to Patient Directory
        </button>
      </div>
    );
  }

  const { patient, encounters, vitals_history, active_allergies, conditions } = chart;
  const isAllergyUnreconciled = patient.allergy_status === 'NOT_RECORDED';

  // Format vitals for Recharts
  const vitalsChartData = [...vitals_history]
    .reverse()
    .slice(-10)
    .map((v) => ({
      date: new Date(v.recorded_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }),
      systolic: v.systolic_bp,
      diastolic: v.diastolic_bp,
      heartRate: v.heart_rate,
      spo2: v.oxygen_saturation,
    }));

  return (
    <div className="space-y-6">
      {/* Persistent Patient Identity & Action Header */}
      <div className="sticky top-0 z-20 ui-surface rounded-xl px-5 py-3.5 shadow-sm backdrop-blur-sm bg-white/95 dark:bg-slate-900/95">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              onClick={() => navigate('/patients')}
              className="flex items-center gap-1.5 text-xs font-semibold text-slate-600 dark:text-slate-300 hover:text-teal-700 dark:hover:text-teal-400 transition-colors"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back to Patient Directory</span>
            </button>
            <span className="text-slate-300 dark:text-slate-700 hidden sm:inline">|</span>
            <div className="hidden sm:flex items-center gap-2 text-xs">
              <span className="font-bold text-slate-900 dark:text-slate-100">
                {patient.first_name} {patient.last_name}
              </span>
              <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 tabular-nums">
                {patient.mrn}
              </span>
              <span className="text-slate-500 dark:text-slate-400 tabular-nums">
                DOB: {patient.date_of_birth}
              </span>
              <span className="px-2 py-0.5 rounded bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 font-semibold border border-blue-200 dark:border-blue-800">
                {patient.blood_group || 'O+'}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setIsLabOrderModalOpen(true)}
              className="px-3.5 py-2 text-xs font-semibold text-teal-700 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/50 hover:bg-teal-100 dark:hover:bg-teal-900/50 border border-teal-200 dark:border-teal-800 rounded-lg transition-all flex items-center gap-1.5"
            >
              <FlaskConical className="w-3.5 h-3.5" />
              <span>Order Lab Panel</span>
            </button>
            <button
              onClick={() => setIsEncounterModalOpen(true)}
              className="px-4 py-2 text-xs font-semibold text-white bg-teal-600 hover:bg-teal-700 rounded-lg shadow-xs transition-all flex items-center gap-1.5"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>New Consultation</span>
            </button>
          </div>
        </div>
      </div>

      {/* Patient Master Demographics Card */}
      <div className="ui-surface p-6 rounded-xl">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="flex items-start gap-4">
            <div className="w-16 h-16 rounded-xl bg-slate-900 dark:bg-teal-700 text-white flex items-center justify-center font-bold text-2xl shadow-xs shrink-0 border border-slate-800 dark:border-teal-600">
              {patient.first_name[0]}
              {patient.last_name[0]}
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100 tracking-tight">
                  {patient.first_name} {patient.last_name}
                </h1>
                <span className="font-mono text-xs px-2.5 py-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-semibold border border-slate-200 dark:border-slate-700 tabular-nums">
                  {patient.mrn}
                </span>
                <AllergyBadge
                  status={patient.allergy_status}
                  count={active_allergies.length}
                />
              </div>

              <div className="flex flex-wrap items-center gap-y-1 gap-x-4 text-xs text-slate-500 dark:text-slate-400 mt-2">
                <span className="tabular-nums">
                  DOB: <strong className="text-slate-700 dark:text-slate-200 font-semibold">{patient.date_of_birth}</strong>
                </span>
                <span>•</span>
                <span>
                  Gender: <strong className="text-slate-700 dark:text-slate-200 font-semibold capitalize">{patient.gender.toLowerCase()}</strong>
                </span>
                <span>•</span>
                <span>
                  Blood Group: <strong className="text-slate-700 dark:text-slate-200 font-semibold">{patient.blood_group || 'O+'}</strong>
                </span>
                <span>•</span>
                <span className="tabular-nums">
                  Phone: <strong className="text-slate-700 dark:text-slate-200 font-semibold">{patient.phone || 'N/A'}</strong>
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3 self-start md:self-auto border-t md:border-t-0 pt-3 md:pt-0 border-slate-200 dark:border-slate-800">
            <div className="text-left md:text-right">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">
                Total Visits
              </span>
              <span className="text-xl font-bold text-slate-900 dark:text-slate-100 tabular-nums">
                {encounters.length} Encounters
              </span>
            </div>
          </div>
        </div>

        {/* Prominent Allergy Safety Warning Banner */}
        {isAllergyUnreconciled ? (
          <div className="mt-5 p-4 rounded-xl bg-amber-50 dark:bg-amber-950/40 border-2 border-amber-400 dark:border-amber-700 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <ShieldAlert className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
              <div>
                <h4 className="text-xs font-bold text-amber-900 dark:text-amber-200">
                  Mandatory Clinical Safety Alert: Unreconciled Allergy Status
                </h4>
                <p className="text-[11px] text-amber-800 dark:text-amber-300 mt-0.5 max-w-2xl leading-relaxed">
                  This patient record has not completed formal allergy screening. Under MediVora AI Clinical Safety Protocol,
                  electronic prescribing (e-Rx) is blocked until allergy status is verified and recorded.
                </p>
              </div>
            </div>
            <button
              onClick={() => setIsAllergyModalOpen(true)}
              className="px-3.5 py-2 text-xs font-semibold text-white bg-amber-700 hover:bg-amber-800 rounded-lg shadow-xs transition-colors shrink-0"
            >
              Reconcile Allergies Now
            </button>
          </div>
        ) : patient.allergy_status === 'KNOWN_ALLERGY' && active_allergies.length > 0 ? (
          <div className="mt-4 p-4 rounded-xl bg-rose-50 dark:bg-rose-950/40 border-2 border-rose-300 dark:border-rose-800">
            <div className="flex items-center gap-2 mb-2">
              <ShieldAlert className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0" />
              <span className="text-xs font-bold text-rose-800 dark:text-rose-200 tabular-nums">
                CLINICAL ALLERGY WARNING — Active Documented Hypersensitivities ({active_allergies.length}):
              </span>
            </div>
            <div className="flex flex-wrap gap-2">
              {active_allergies.map((allergy, i) => (
                <div
                  key={i}
                  className="px-2.5 py-1 rounded-lg bg-white dark:bg-slate-900 border border-rose-200 dark:border-rose-800 text-rose-900 dark:text-rose-200 text-xs shadow-xs flex items-center gap-1.5"
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-rose-500"></span>
                  <span className="font-semibold">{allergy.allergen}</span>
                  <span className="text-[10px] text-rose-600 dark:text-rose-400">({allergy.severity})</span>
                  {allergy.reaction && (
                    <span className="text-[10px] text-slate-500 dark:text-slate-400">• {allergy.reaction}</span>
                  )}
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {/* Inline Phase 5 Predictive Risk & SHAP Card */}
        <PatientRiskInsightCard patientId={patient.id} />
      </div>

      {/* Navigation Tabs */}
      <div className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-semibold">
        {[
          { id: 'encounters', label: `Encounters & SOAP Notes (${encounters.length})`, icon: Stethoscope },
          { id: 'vitals', label: `Hemodynamics & Vitals (${vitals_history.length})`, icon: Activity },
          { id: 'conditions', label: `Conditions & Problem List (${conditions.length})`, icon: FileText },
        ].map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as any)}
              className={`flex items-center gap-2 pb-3 border-b-2 transition-all tabular-nums ${
                isActive
                  ? 'border-teal-600 text-teal-700 dark:text-teal-400'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Icon className="w-4 h-4" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Tab 1: Longitudinal Encounters & SOAP Notes */}
      {activeTab === 'encounters' && (
        <div className="space-y-4">
          {encounters.length === 0 ? (
            <div className="p-8 text-center ui-surface rounded-xl text-slate-400 text-xs">
              No clinical encounters recorded yet. Start a consultation above.
            </div>
          ) : (
            encounters.map((enc) => {
              const isExpanded = expandedEncounterId === enc.id;
              const dateStr = new Date(enc.started_at).toLocaleDateString(undefined, {
                weekday: 'short',
                year: 'numeric',
                month: 'short',
                day: 'numeric',
              });

              return (
                <div
                  key={enc.id}
                  className="ui-surface rounded-xl overflow-hidden transition-all"
                >
                  {/* Encounter Header Bar */}
                  <div
                    onClick={() => setExpandedEncounterId(isExpanded ? null : enc.id)}
                    className="p-4 flex items-center justify-between cursor-pointer hover:bg-slate-50/70 dark:hover:bg-slate-800/40 transition-colors"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 flex items-center justify-center font-bold text-xs shrink-0">
                        <Stethoscope className="w-4 h-4" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="text-xs font-bold text-slate-800 dark:text-slate-100">
                            {enc.chief_complaint || 'Clinical Consultation'}
                          </h3>
                          <Badge variant="info">{enc.encounter_type}</Badge>
                          <Badge variant={enc.status === 'COMPLETED' ? 'success' : 'info'}>
                            {enc.status}
                          </Badge>
                        </div>
                        <p className="text-[11px] text-slate-400 mt-0.5 tabular-nums">
                          Encounter Date: {dateStr} • ID: {enc.id.slice(0, 8)}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 text-slate-400">
                      <span className="text-[11px] font-medium hidden sm:inline-block">
                        {isExpanded ? 'Collapse Record' : 'Expand SOAP'}
                      </span>
                      {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </div>
                  </div>

                  {/* Expanded SOAP Notes and Clinical Data */}
                  {isExpanded && (
                    <div className="p-5 border-t border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-950/40 space-y-4">
                      {/* SOAP Grid */}
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div className="bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 space-y-1">
                          <span className="text-[11px] font-bold text-teal-700 dark:text-teal-400 uppercase tracking-wider block">
                            S — Subjective
                          </span>
                          <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
                            {enc.notes?.subjective || 'No subjective statements recorded.'}
                          </p>
                        </div>

                        <div className="bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 space-y-1">
                          <span className="text-[11px] font-bold text-teal-700 dark:text-teal-400 uppercase tracking-wider block">
                            O — Objective & Physical Exam
                          </span>
                          <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
                            {enc.notes?.objective || 'Vital signs stable. Physical exam normal.'}
                          </p>
                        </div>

                        <div className="bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 space-y-1">
                          <span className="text-[11px] font-bold text-blue-700 dark:text-blue-400 uppercase tracking-wider block">
                            A — Assessment & Clinical Impression
                          </span>
                          <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
                            {enc.notes?.assessment || 'Clinical evaluation completed.'}
                          </p>
                        </div>

                        <div className="bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 space-y-1">
                          <span className="text-[11px] font-bold text-blue-700 dark:text-blue-400 uppercase tracking-wider block">
                            P — Plan & Therapeutic Course
                          </span>
                          <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
                            {enc.notes?.plan || 'Continue prescribed therapy and observation.'}
                          </p>
                        </div>
                      </div>

                      {/* Associated Conditions in Encounter */}
                      {enc.conditions && enc.conditions.length > 0 && (
                        <div className="bg-white dark:bg-slate-900 p-3.5 rounded-xl border border-slate-200 dark:border-slate-800">
                          <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-2">
                            Encounter Diagnoses (ICD Codes)
                          </span>
                          <div className="flex flex-wrap gap-2">
                            {enc.conditions.map((c) => (
                              <span
                                key={c.id}
                                className="px-2.5 py-1 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-800 dark:text-teal-300 border border-teal-200 dark:border-teal-800 text-xs font-medium"
                              >
                                {c.code ? `[${c.code}] ` : ''}{c.description}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Tab 2: Vitals History & Hemodynamics Chart */}
      {activeTab === 'vitals' && (
        <div className="space-y-6">
          {/* Chart */}
          {vitalsChartData.length > 0 && (
            <div className="ui-surface p-6 rounded-xl">
              <h3 className="text-xs font-bold text-slate-800 dark:text-slate-100 mb-1">
                Longitudinal Hemodynamics Trajectory (Last 10 Measurements)
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-4">
                Systolic/Diastolic BP (mmHg) and Heart Rate (bpm)
              </p>
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={vitalsChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis domain={[50, 160]} tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0F172A',
                        color: '#F8FAFC',
                        borderRadius: '8px',
                        border: '1px solid #1E293B',
                        fontSize: '11px',
                      }}
                    />
                    <Line
                      type="monotone"
                      dataKey="systolic"
                      stroke="#2563EB"
                      strokeWidth={2}
                      name="Systolic BP (mmHg)"
                    />
                    <Line
                      type="monotone"
                      dataKey="diastolic"
                      stroke="#0D9488"
                      strokeWidth={2}
                      name="Diastolic BP (mmHg)"
                    />
                    <Line
                      type="monotone"
                      dataKey="heartRate"
                      stroke="#DC2626"
                      strokeWidth={1.5}
                      name="Heart Rate (bpm)"
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {/* Vitals Table */}
          <div className="ui-surface rounded-xl overflow-hidden">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-500 dark:text-slate-400 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="py-3 px-6">Recorded Date</th>
                  <th className="py-3 px-6">Blood Pressure (mmHg)</th>
                  <th className="py-3 px-6">Heart Rate (bpm)</th>
                  <th className="py-3 px-6">SpO2 (%)</th>
                  <th className="py-3 px-6">Temperature (°C)</th>
                  <th className="py-3 px-6">BMI (kg/m²)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300 tabular-nums">
                {vitals_history.map((v) => (
                  <tr key={v.id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/40">
                    <td className="py-3 px-6 font-medium text-slate-900 dark:text-slate-100">
                      {new Date(v.recorded_at).toLocaleString()}
                    </td>
                    <td className="py-3 px-6">
                      {v.systolic_bp && v.diastolic_bp ? (
                        <span className="font-semibold text-slate-900 dark:text-slate-100">
                          {v.systolic_bp} / {v.diastolic_bp} mmHg
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-3 px-6">
                      {v.heart_rate ? `${v.heart_rate} bpm` : '—'}
                    </td>
                    <td className="py-3 px-6">
                      {v.oxygen_saturation ? (
                        <span
                          className={
                            v.oxygen_saturation < 92
                              ? 'text-rose-600 dark:text-rose-400 font-bold'
                              : 'text-slate-700 dark:text-slate-300'
                          }
                        >
                          {v.oxygen_saturation}%
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-3 px-6">
                      {v.temperature_c ? `${v.temperature_c} °C` : '—'}
                    </td>
                    <td className="py-3 px-6">{v.bmi ? `${v.bmi.toFixed(1)} kg/m²` : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 3: Active Conditions & Problem List */}
      {activeTab === 'conditions' && (
        <div className="ui-surface rounded-xl overflow-hidden">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-500 dark:text-slate-400 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="py-3.5 px-6">Condition Description</th>
                <th className="py-3.5 px-6">ICD-10 Code</th>
                <th className="py-3.5 px-6">Clinical Status</th>
                <th className="py-3.5 px-6">Onset / Recorded Date</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
              {conditions.length === 0 ? (
                <tr>
                  <td colSpan={4} className="text-center py-8 text-slate-400">
                    No active chronic conditions on file.
                  </td>
                </tr>
              ) : (
                conditions.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/40">
                    <td className="py-3.5 px-6 font-semibold text-slate-900 dark:text-slate-100">
                      {c.description}
                    </td>
                    <td className="py-3.5 px-6 font-mono text-teal-700 dark:text-teal-400 font-medium">
                      {c.code || '—'}
                    </td>
                    <td className="py-3.5 px-6">
                      <Badge variant={c.clinical_status === 'ACTIVE' ? 'info' : 'default'}>
                        {c.clinical_status}
                      </Badge>
                    </td>
                    <td className="py-3.5 px-6 text-slate-500 dark:text-slate-400 tabular-nums">
                      {new Date(c.recorded_at).toLocaleDateString()}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Modals */}
      <NewEncounterModal
        isOpen={isEncounterModalOpen}
        onClose={() => setIsEncounterModalOpen(false)}
        patientId={patient.id}
        patientName={`${patient.first_name} ${patient.last_name}`}
        onSuccess={loadChart}
      />

      <NewLabOrderModal
        isOpen={isLabOrderModalOpen}
        onClose={() => setIsLabOrderModalOpen(false)}
        patientId={patient.id}
        patientName={`${patient.first_name} ${patient.last_name}`}
        onSuccess={loadChart}
      />

      <AllergyReconciliationModal
        isOpen={isAllergyModalOpen}
        onClose={() => setIsAllergyModalOpen(false)}
        patientId={patient.id}
        patientName={`${patient.first_name} ${patient.last_name}`}
        currentStatus={patient.allergy_status}
        onSuccess={loadChart}
      />
    </div>
  );
};

