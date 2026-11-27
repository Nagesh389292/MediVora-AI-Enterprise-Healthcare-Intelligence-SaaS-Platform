import React, { useState, useEffect } from 'react';
import { Calendar, Clock, Plus, AlertCircle, RefreshCw } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import { useNavigate } from 'react-router-dom';
import { appointmentApi } from '../../services/api';

export const AppointmentsPage: React.FC = () => {
  const navigate = useNavigate();

  const [appointments, setAppointments] = useState<any[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchAppointments = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await appointmentApi.getAppointments();
      setAppointments(data);
    } catch (err: any) {
      console.error('Failed to load appointments from API', err);
      setError(err.response?.data?.detail || 'Unable to load scheduled appointments.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchAppointments();
  }, []);

  const handleUpdateStatus = async (id: string, newStatus: string) => {
    try {
      await appointmentApi.updateStatus(id, newStatus);
      fetchAppointments();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to update appointment status.');
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Calendar className="w-5 h-5 text-teal-600 dark:text-teal-400" />
            <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100 tracking-tight">
              Clinician Scheduling & Appointments Queue
            </h1>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Real-time outpatient consultation schedule for Apollo Hospital Systems
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={fetchAppointments}
            className="p-2 text-slate-500 dark:text-slate-300 hover:text-teal-700 dark:hover:text-teal-400 hover:bg-teal-50 dark:hover:bg-teal-950/50 rounded-lg border border-slate-200 dark:border-slate-700 transition-colors"
            title="Refresh Queue"
            aria-label="Refresh Queue"
          >
            <RefreshCw className={`w-4 h-4 ${isLoading ? 'animate-spin' : ''}`} />
          </button>
          <button
            onClick={() => navigate('/patients')}
            className="px-4 py-2 text-xs font-semibold text-white bg-teal-600 hover:bg-teal-700 rounded-lg shadow-xs transition-colors flex items-center gap-2 self-start sm:self-auto"
          >
            <Plus className="w-4 h-4" />
            <span>Schedule New Appointment</span>
          </button>
        </div>
      </div>

      {/* Loading state */}
      {isLoading && (
        <div className="p-12 text-center ui-surface rounded-xl">
          <div className="w-8 h-8 border-2 border-teal-600 border-t-transparent rounded-full animate-spin mx-auto mb-2" />
          <p className="text-xs text-slate-500 dark:text-slate-400">Loading appointment schedule from hospital database...</p>
        </div>
      )}

      {/* Error state */}
      {error && !isLoading && (
        <div className="p-6 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-rose-800 dark:text-rose-200 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-5 h-5 text-rose-600 dark:text-rose-400 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            onClick={fetchAppointments}
            className="px-3 py-1 bg-white dark:bg-slate-900 border border-rose-300 dark:border-rose-700 rounded-lg text-rose-800 dark:text-rose-200 font-semibold hover:bg-rose-100 dark:hover:bg-rose-900/40"
          >
            Retry
          </button>
        </div>
      )}

      {/* Empty state */}
      {!isLoading && !error && appointments.length === 0 && (
        <div className="p-12 text-center ui-surface rounded-xl text-slate-400">
          <Calendar className="w-8 h-8 mx-auto mb-2 text-slate-300 dark:text-slate-600" />
          <h3 className="text-sm font-semibold text-slate-700 dark:text-slate-200">No Scheduled Appointments</h3>
          <p className="text-xs text-slate-400 mt-1">There are no consultations scheduled in this department queue today.</p>
        </div>
      )}

      {/* Appointments List */}
      {!isLoading && !error && appointments.length > 0 && (
        <div className="ui-surface rounded-xl divide-y divide-slate-200 dark:divide-slate-800 overflow-hidden">
          {appointments.map((apt) => {
            const patientName = apt.patient ? `${apt.patient.first_name} ${apt.patient.last_name}` : 'Registered Patient';
            const doctorName = apt.doctor?.full_name || 'Attending Physician';
            const scheduledStart = new Date(apt.scheduled_start).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            const scheduledEnd = new Date(apt.scheduled_end).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

            return (
              <div
                key={apt.id}
                className="p-5 flex flex-col md:flex-row md:items-center justify-between gap-4 hover:bg-slate-50/70 dark:hover:bg-slate-800/40 transition-colors"
              >
                <div className="flex items-start gap-4">
                  <div className="w-10 h-10 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 flex items-center justify-center font-bold text-xs shrink-0">
                    <Clock className="w-5 h-5" />
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">{patientName}</h3>
                      <Badge variant={apt.status === 'IN_CONSULTATION' ? 'info' : apt.status === 'COMPLETED' ? 'success' : 'default'}>
                        {apt.status}
                      </Badge>
                      <span className="text-xs px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-medium">
                        Outpatient Consultation
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                      Reason: <strong className="text-slate-700 dark:text-slate-200">{apt.reason_for_visit || 'Clinical evaluation'}</strong>
                    </p>
                    <div className="flex items-center gap-4 text-[11px] text-slate-400 mt-1.5">
                      <span className="flex items-center gap-1 font-semibold text-teal-700 dark:text-teal-400 tabular-nums">
                        <Clock className="w-3.5 h-3.5" /> {scheduledStart} - {scheduledEnd}
                      </span>
                      <span>•</span>
                      <span>Attending: {doctorName}</span>
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 self-end md:self-auto">
                  {apt.patient_id && (
                    <button
                      onClick={() => navigate(`/patients/${apt.patient_id}`)}
                      className="px-3.5 py-1.5 text-xs font-semibold text-slate-700 dark:text-slate-200 bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 rounded-lg transition-colors border border-slate-200 dark:border-slate-700"
                    >
                      Open Patient EHR
                    </button>
                  )}
                  {apt.status === 'SCHEDULED' && (
                    <button
                      onClick={() => handleUpdateStatus(apt.id, 'IN_CONSULTATION')}
                      className="px-3.5 py-1.5 text-xs font-semibold text-white bg-teal-600 hover:bg-teal-700 rounded-lg shadow-xs transition-colors"
                    >
                      Start Consultation
                    </button>
                  )}
                  {apt.status === 'IN_CONSULTATION' && (
                    <button
                      onClick={() => handleUpdateStatus(apt.id, 'COMPLETED')}
                      className="px-3.5 py-1.5 text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg shadow-xs transition-colors"
                    >
                      Mark Completed
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
