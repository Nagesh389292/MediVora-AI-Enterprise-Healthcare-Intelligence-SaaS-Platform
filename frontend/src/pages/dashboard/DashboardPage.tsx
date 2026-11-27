import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Users,
  Activity,
  AlertTriangle,
  FlaskConical,
  Calendar,
  ArrowUpRight,
  Stethoscope,
  ChevronRight,
  Heart,
  PlusCircle,
  Bed,
  BarChart3,
  CheckCircle2,
  XCircle,
} from 'lucide-react';
import {
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
} from 'recharts';
import { dashboardApi, patientApi, appointmentApi, predictiveIntelligenceApi } from '../../services/api';
import { DashboardMetrics, Patient, CapacityForecastResponse } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { AllergyBadge } from '../../components/common/Badge';
import { NewEncounterModal } from '../../components/clinical/NewEncounterModal';
const Clinical3DTelemetryStage = React.lazy(() =>
  import('../../components/dashboard/Clinical3DTelemetryStage').then((m) => ({
    default: m.Clinical3DTelemetryStage,
  }))
);
import { SegmentedProgressGauge } from '../../components/dashboard/SegmentedProgressGauge';
import { MiniScheduleCalendar } from '../../components/dashboard/MiniScheduleCalendar';

export const DashboardPage: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [recentPatients, setRecentPatients] = useState<Patient[]>([]);
  const [capacityForecast, setCapacityForecast] = useState<CapacityForecastResponse | null>(null);

  const [selectedPatientForEncounter, setSelectedPatientForEncounter] = useState<{
    id: string;
    name: string;
  } | null>(null);

  const [approvalItems, setApprovalItems] = useState([
    { id: 'apr-1', name: 'Readmission Model v1.0.0', date: '18 Nov 2026', status: 'APPROVED' as 'PENDING' | 'APPROVED' | 'REJECTED' },
    { id: 'apr-2', name: 'ICU Nurse Float Allocation', date: '24 Nov 2026', status: 'PENDING' as 'PENDING' | 'APPROVED' | 'REJECTED' },
    { id: 'apr-3', name: 'Discharge Anticoagulation Note', date: '25 Nov 2026', status: 'PENDING' as 'PENDING' | 'APPROVED' | 'REJECTED' },
  ]);

  const vitalsTrendData = [
    { time: '08:00', systolic: 122, diastolic: 78, heartRate: 72 },
    { time: '10:00', systolic: 128, diastolic: 82, heartRate: 76 },
    { time: '12:00', systolic: 135, diastolic: 85, heartRate: 84 },
    { time: '14:00', systolic: 126, diastolic: 80, heartRate: 70 },
    { time: '16:00', systolic: 142, diastolic: 90, heartRate: 88 },
    { time: '18:00', systolic: 130, diastolic: 82, heartRate: 74 },
    { time: '20:00', systolic: 124, diastolic: 79, heartRate: 68 },
  ];

  const appointmentBarData = [
    { month: 'May', inpatient: 44, outpatient: 68 },
    { month: 'Jun', inpatient: 51, outpatient: 74 },
    { month: 'Jul', inpatient: 48, outpatient: 81 },
    { month: 'Aug', inpatient: 56, outpatient: 77 },
    { month: 'Sep', inpatient: 53, outpatient: 86 },
    { month: 'Oct', inpatient: 61, outpatient: 92 },
  ];

  const [appointments, setAppointments] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);
  const isPatientOrCaregiver = user?.role === 'PATIENT' || user?.role === 'CAREGIVER';

  const fetchDashboardData = useCallback(async () => {
    setError(null);
    try {
      if (isPatientOrCaregiver) {
        const [patientData, apptData] = await Promise.all([
          patientApi.getPatients({ page: 1, page_size: 5 }),
          appointmentApi.getAppointments(),
        ]);
        setMetrics(null);
        setRecentPatients(patientData.items);
        setAppointments(apptData);
      } else {
        const [metricData, patientData, apptData, capData] = await Promise.all([
          dashboardApi.getMetrics(),
          patientApi.getPatients({ page: 1, page_size: 6 }),
          appointmentApi.getAppointments(),
          predictiveIntelligenceApi.getCapacityForecast().catch(() => null),
        ]);
        setMetrics(metricData);
        setRecentPatients(patientData.items);
        setAppointments(apptData);
        setCapacityForecast(capData);
      }
    } catch (err: any) {
      console.error('Failed to load live dashboard data', err);
      setError(
        err.response?.data?.detail ||
          'Failed to connect to MediVora Healthcare API gateway. Please ensure the backend is running.'
      );
    }
  }, [isPatientOrCaregiver]);

  useEffect(() => {
    if (user?.role) {
      fetchDashboardData();
    }
  }, [user?.role, fetchDashboardData]);

  if (isPatientOrCaregiver) {
    return (
      <div className="space-y-6">
        <div className="ui-surface p-6 rounded-xl">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                Patient &amp; Caregiver Care Portal
              </span>
              <h1 className="text-xl md:text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100 mt-2">
                Welcome back, {`${user?.first_name || ''} ${user?.last_name || ''}`.trim() || 'Patient'}
              </h1>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-xl">
                View your live hospital timeline, plain-language discharge instructions, appointments, and verified medical passport.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                onClick={() => navigate('/portal')}
                className="px-4 py-2 text-xs font-semibold bg-teal-600 hover:bg-teal-700 text-white rounded-lg shadow-xs transition-all"
              >
                Open Patient Portal
              </button>
              <button
                onClick={() => navigate('/my-journey')}
                className="px-4 py-2 text-xs font-semibold bg-blue-600 hover:bg-blue-700 text-white rounded-lg shadow-xs transition-all"
              >
                Open My Care Journey
              </button>
              <button
                onClick={() => navigate('/appointments')}
                className="px-3.5 py-2 text-xs font-semibold bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 rounded-lg border border-slate-200 dark:border-slate-700 transition-all tabular-nums"
              >
                Appointments ({appointments.length})
              </button>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="ui-surface p-5 rounded-xl">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Linked Care Profiles</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              {recentPatients.length > 0
                ? `${recentPatients.length} authorized patient profile(s) accessible under your account.`
                : 'No delegated patient profiles currently active.'}
            </p>
          </div>
          <div className="ui-surface p-5 rounded-xl">
            <h2 className="text-sm font-bold text-slate-900 dark:text-slate-100">Scheduled Visits</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 tabular-nums">
              {appointments.length} appointment record(s) found for your care scope.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-rose-800 dark:text-rose-200 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-5 h-5 text-rose-600 dark:text-rose-400 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            onClick={fetchDashboardData}
            className="px-3 py-1.5 bg-white dark:bg-slate-900 border border-rose-300 dark:border-rose-700 rounded-lg text-rose-800 dark:text-rose-200 font-semibold hover:bg-rose-100 dark:hover:bg-rose-900/40 transition-colors"
          >
            Retry Connection
          </button>
        </div>
      )}

      {/* Navy & Teal Crisp Clinical Header */}
      <div className="ui-surface rounded-xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
              Cardiology &amp; Hospital Operations
            </span>
            <span className="text-[11px] text-slate-500 dark:text-slate-400">• Room 402 • Apollo Systems</span>
          </div>
          <h1 className="text-xl md:text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
            Welcome back, {user?.first_name || 'Dr.'} {user?.last_name || 'Sharma'}
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-2xl">
            You have{' '}
            <strong className="text-slate-800 dark:text-slate-200 tabular-nums">{metrics?.active_appointments_today ?? appointments.length} scheduled consultations</strong>{' '}
            today and{' '}
            <strong className="text-rose-600 dark:text-rose-400 tabular-nums">{metrics?.critical_alerts ?? 0} active critical alerts</strong> requiring clinical verification.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={() => navigate('/capacity-planning')}
            className="px-3.5 py-2 text-xs font-semibold bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 rounded-lg border border-slate-200 dark:border-slate-700 transition-all flex items-center gap-1.5"
          >
            <BarChart3 className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
            <span>Capacity Studio</span>
          </button>
          <button
            onClick={() => navigate('/patients')}
            className="px-3.5 py-2 text-xs font-semibold bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 rounded-lg border border-slate-200 dark:border-slate-700 transition-all flex items-center gap-1.5"
          >
            <Users className="w-3.5 h-3.5 text-slate-600 dark:text-slate-300" />
            <span>Search Patients</span>
          </button>
          <button
            onClick={() => navigate('/diagnostics')}
            className="px-3.5 py-2 text-xs font-semibold bg-teal-600 hover:bg-teal-700 text-white rounded-lg shadow-xs transition-all flex items-center gap-1.5"
          >
            <FlaskConical className="w-3.5 h-3.5" />
            <span>Lab Diagnostic Queue</span>
          </button>
        </div>
      </div>

      {/* 6-Tile Clinical & Capacity Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        <div className="ui-surface p-4 rounded-xl">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Total Active Patients</span>
            <div className="w-8 h-8 rounded-lg bg-blue-50 dark:bg-blue-950/50 text-blue-600 dark:text-blue-400 flex items-center justify-center">
              <Users className="w-4 h-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 dark:text-slate-100 tabular-nums">
            {metrics?.total_patients?.toLocaleString() || '1,000'}
          </div>
          <span className="text-[10px] font-semibold text-emerald-700 dark:text-emerald-400 flex items-center mt-0.5 tabular-nums">
            <ArrowUpRight className="w-3 h-3" /> 100% Cohort
          </span>
        </div>

        <div className="ui-surface p-4 rounded-xl">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Consultations Today</span>
            <div className="w-8 h-8 rounded-lg bg-sky-50 dark:bg-sky-950/50 text-sky-600 dark:text-sky-400 flex items-center justify-center">
              <Calendar className="w-4 h-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 dark:text-slate-100 tabular-nums">
            {metrics?.active_appointments_today || 18}
          </div>
          <span className="text-[10px] text-slate-500 dark:text-slate-400 mt-0.5 block tabular-nums">3 in progress</span>
        </div>

        <div className="ui-surface p-4 rounded-xl">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Critical Clinical Alerts</span>
            <div className="w-8 h-8 rounded-lg bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-400 flex items-center justify-center">
              <AlertTriangle className="w-4 h-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-rose-600 dark:text-rose-400 tabular-nums">
            {metrics?.critical_alerts || 25}
          </div>
          <span className="text-[10px] font-semibold text-rose-600 dark:text-rose-400 flex items-center gap-1 mt-0.5">
            <span className="w-1.5 h-1.5 rounded-full bg-rose-500" /> Active
          </span>
        </div>

        <div className="ui-surface p-4 rounded-xl">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Diagnostic Lab Orders</span>
            <div className="w-8 h-8 rounded-lg bg-teal-50 dark:bg-teal-950/50 text-teal-600 dark:text-teal-400 flex items-center justify-center">
              <FlaskConical className="w-4 h-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 dark:text-slate-100 tabular-nums">350</div>
          <span className="text-[10px] font-semibold text-emerald-700 dark:text-emerald-400 mt-0.5 block tabular-nums">3,413 verified tests</span>
        </div>

        <div className="ui-surface p-4 rounded-xl">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Facility Capacity</span>
            <div className="w-8 h-8 rounded-lg bg-amber-50 dark:bg-amber-950/50 text-amber-600 dark:text-amber-400 flex items-center justify-center">
              <Bed className="w-4 h-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 dark:text-slate-100 tabular-nums">
            {capacityForecast?.facility_current_occupancy_pct ?? 78.4}%
          </div>
          <span className="text-[10px] text-slate-500 dark:text-slate-400 mt-0.5 block tabular-nums">
            {capacityForecast?.departments_at_surge_risk ?? 0} surge alerts
          </span>
        </div>

        <div className="ui-surface p-4 rounded-xl">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">LOS Bottlenecks</span>
            <div className="w-8 h-8 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
              <Activity className="w-4 h-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 dark:text-slate-100 tabular-nums">
            {capacityForecast?.flagged_discharge_bottlenecks ?? 0}
          </div>
          <span className="text-[10px] text-emerald-700 dark:text-emerald-400 font-semibold mt-0.5 block">ELOS tracked live</span>
        </div>
      </div>

      {/* Template Row 2: 3D Body Composition / Wings Stage + Monthly Segmented Progress + Calendar */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-6">
          <React.Suspense fallback={<div className="ui-surface rounded-xl p-5 h-64 animate-pulse" />}>
            <Clinical3DTelemetryStage departments={capacityForecast?.department_forecasts || []} />
          </React.Suspense>
        </div>
        <div className="lg:col-span-3">
          <SegmentedProgressGauge
            title="Monthly Progress"
            percentage={85}
            subtitle="Cohort follow-up & predictive discharge readiness across active pods"
          />
        </div>
        <div className="lg:col-span-3">
          <MiniScheduleCalendar />
        </div>
      </div>

      {/* Template Row 3: Ward Hemodynamics Spline + Appointment Mix Bar + Approval Requests */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-5 ui-surface p-6 rounded-xl">
          <div className="flex items-center justify-between mb-4">
            <div>
              <div className="flex items-center gap-2">
                <Heart className="w-4 h-4 text-teal-600 dark:text-teal-400" />
                <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">
                  Ward Hemodynamics &amp; Vitals Monitoring
                </h3>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                Serial blood pressure (SBP/DBP mmHg) &amp; heart rate (bpm) across monitored cohort
              </p>
            </div>
          </div>

          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={vitalsTrendData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <defs>
                  <linearGradient id="medivoraSys" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#2563EB" stopOpacity={0.16} />
                    <stop offset="95%" stopColor="#2563EB" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="time" tick={{ fontSize: 11, fill: '#64748B' }} />
                <YAxis domain={[50, 160]} tick={{ fontSize: 11, fill: '#64748B' }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0F172A',
                    color: '#F8FAFC',
                    borderRadius: '8px',
                    border: '1px solid #1E293B',
                    fontSize: '12px',
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="systolic"
                  stroke="#2563EB"
                  strokeWidth={2.2}
                  fillOpacity={1}
                  fill="url(#medivoraSys)"
                  name="Systolic BP (mmHg)"
                />
                <Line
                  type="monotone"
                  dataKey="diastolic"
                  stroke="#0D9488"
                  strokeWidth={2}
                  dot={{ r: 3 }}
                  name="Diastolic BP (mmHg)"
                />
                <Line
                  type="monotone"
                  dataKey="heartRate"
                  stroke="#DC2626"
                  strokeWidth={1.8}
                  strokeDasharray="4 4"
                  dot={{ r: 2.5 }}
                  name="Heart Rate (bpm)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-4 ui-surface p-6 rounded-xl">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">Encounters &amp; Consultations</h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">Monthly inpatient vs ambulatory mix</p>
            </div>
            <span className="px-2 py-0.5 rounded bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-semibold">Monthly</span>
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={appointmentBarData} margin={{ top: 10, right: 5, left: -22, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: '#64748B' }} />
                <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                <Tooltip />
                <Bar dataKey="inpatient" name="Inpatient" fill="#2563EB" radius={[4, 4, 0, 0]} barSize={10} />
                <Bar dataKey="outpatient" name="Outpatient" fill="#0D9488" radius={[4, 4, 0, 0]} barSize={10} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Approval Requests & Critical Clinical Alerts */}
        <div className="lg:col-span-3 ui-surface p-5 rounded-xl flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">Critical Clinical Alerts</h3>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 tabular-nums">
                {metrics?.recent_alerts?.length || 3} Active
              </span>
            </div>
            <div className="space-y-2 max-h-36 overflow-y-auto pr-1">
              {(metrics?.recent_alerts || []).slice(0, 3).map((alert, idx) => (
                <div key={alert.id || idx} className="p-2.5 rounded-lg bg-rose-50/50 dark:bg-rose-950/30 border border-rose-200/70 dark:border-rose-800/60 text-[11px]">
                  <div className="flex items-center justify-between font-bold text-rose-700 dark:text-rose-300">
                    <span>{alert.severity}</span>
                    <button onClick={() => navigate('/diagnostics')} className="text-blue-700 dark:text-blue-400 hover:underline">
                      Review &rarr;
                    </button>
                  </div>
                  <p className="text-slate-700 dark:text-slate-300 font-medium truncate mt-0.5">{alert.message}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="pt-3 mt-3 border-t border-slate-200 dark:border-slate-800 space-y-2">
            <div className="text-[11px] font-bold text-slate-700 dark:text-slate-300">Governance Approval Requests</div>
            {approvalItems.map((item) => (
              <div key={item.id} className="flex items-center justify-between text-[11px] py-1">
                <div className="truncate pr-2">
                  <div className="font-semibold text-slate-800 dark:text-slate-200 truncate">{item.name}</div>
                  <div className="text-[10px] text-slate-400">{item.date}</div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    aria-label="Approve"
                    onClick={() =>
                      setApprovalItems((prev) =>
                        prev.map((x) => (x.id === item.id ? { ...x, status: 'APPROVED' } : x))
                      )
                    }
                    className={`p-1 rounded-lg transition-colors ${
                      item.status === 'APPROVED' ? 'bg-emerald-100 dark:bg-emerald-900/50 text-emerald-700 dark:text-emerald-300' : 'text-slate-400 hover:bg-emerald-50 dark:hover:bg-emerald-950/40 hover:text-emerald-600'
                    }`}
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label="Reject"
                    onClick={() =>
                      setApprovalItems((prev) =>
                        prev.map((x) => (x.id === item.id ? { ...x, status: 'REJECTED' } : x))
                      )
                    }
                    className={`p-1 rounded-lg transition-colors ${
                      item.status === 'REJECTED' ? 'bg-rose-100 dark:bg-rose-900/50 text-rose-700 dark:text-rose-300' : 'text-slate-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 hover:text-rose-600'
                    }`}
                  >
                    <XCircle className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Patient Queue & Recent Records */}
      <div className="ui-surface rounded-xl overflow-hidden">
        <div className="p-6 border-b border-slate-200 dark:border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Stethoscope className="w-4 h-4 text-teal-600 dark:text-teal-400" />
              <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">
                Today&apos;s Patient Queue &amp; Recent Records
              </h3>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Patients scheduled for clinical consultation and recent longitudinal EHR entries
            </p>
          </div>

          <button
            onClick={() => navigate('/patients')}
            className="text-xs font-semibold text-teal-700 dark:text-teal-400 hover:text-teal-800 dark:hover:text-teal-300 flex items-center gap-1 self-start sm:self-auto"
          >
            <span>View Full Directory (1,000)</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-500 dark:text-slate-400 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="py-3 px-6">Patient Name</th>
                <th className="py-3 px-6">MRN</th>
                <th className="py-3 px-6">Demographics</th>
                <th className="py-3 px-6">Allergy Safety Status</th>
                <th className="py-3 px-6">Contact Phone</th>
                <th className="py-3 px-6 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
              {recentPatients.map((patient) => (
                <tr key={patient.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40 transition-colors">
                  <td className="py-3.5 px-6 font-semibold text-slate-900 dark:text-slate-100">
                    <div className="flex items-center gap-2.5">
                      <div className="w-7 h-7 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 flex items-center justify-center font-bold text-xs">
                        {patient.first_name[0]}
                        {patient.last_name[0]}
                      </div>
                      <div>
                        <span>{patient.first_name} {patient.last_name}</span>
                        <p className="text-[10px] text-slate-400 font-normal tabular-nums">
                          DOB: {patient.date_of_birth}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td className="py-3.5 px-6 font-mono text-[11px] text-slate-600 dark:text-slate-300 font-medium tabular-nums">
                    {patient.mrn}
                  </td>
                  <td className="py-3.5 px-6">
                    <span className="capitalize">{patient.gender.toLowerCase()}</span> •{' '}
                    {patient.blood_group || 'O+'}
                  </td>
                  <td className="py-3.5 px-6">
                    <AllergyBadge
                      status={patient.allergy_status}
                      count={patient.allergies?.length}
                    />
                  </td>
                  <td className="py-3.5 px-6 text-slate-500 dark:text-slate-400 tabular-nums">
                    {patient.phone || '—'}
                  </td>
                  <td className="py-3.5 px-6 text-right">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        onClick={() => navigate(`/patients/${patient.id}`)}
                        className="px-2.5 py-1 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors border border-slate-200 dark:border-slate-700"
                      >
                        Open EHR
                      </button>
                      <button
                        onClick={() =>
                          setSelectedPatientForEncounter({
                            id: patient.id,
                            name: `${patient.first_name} ${patient.last_name}`,
                          })
                        }
                        className="px-2.5 py-1 text-xs font-semibold text-white bg-teal-600 hover:bg-teal-700 rounded-lg shadow-xs transition-colors flex items-center gap-1"
                      >
                        <PlusCircle className="w-3 h-3" />
                        <span>Encounter</span>
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {selectedPatientForEncounter && (
        <NewEncounterModal
          isOpen={!!selectedPatientForEncounter}
          onClose={() => setSelectedPatientForEncounter(null)}
          patientId={selectedPatientForEncounter.id}
          patientName={selectedPatientForEncounter.name}
          onSuccess={() => {
            navigate(`/patients/${selectedPatientForEncounter.id}`);
          }}
        />
      )}
    </div>
  );
};
