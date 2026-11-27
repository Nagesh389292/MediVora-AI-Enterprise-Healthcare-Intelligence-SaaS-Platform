import React, { useState } from 'react';
import { LifeBuoy, Plus, Send } from 'lucide-react';

interface SupportTicket {
  id: string;
  subject: string;
  priority: 'Low' | 'Medium' | 'High';
  status: 'Open' | 'In Progress' | 'Resolved';
  updatedAt: string;
}

const INITIAL_TICKETS: SupportTicket[] = [
  {
    id: 'TKT-1042',
    subject: 'Configure HL7 FHIR R4 webhook endpoint',
    priority: 'High',
    status: 'In Progress',
    updatedAt: '2026-11-25',
  },
  {
    id: 'TKT-1038',
    subject: 'Add 15 clinical nurse seats to Mercy General',
    priority: 'Medium',
    status: 'Resolved',
    updatedAt: '2026-11-21',
  },
];

export const SupportTicketsPage: React.FC = () => {
  const [tickets, setTickets] = useState<SupportTicket[]>(INITIAL_TICKETS);
  const [subject, setSubject] = useState<string>('');
  const [priority, setPriority] = useState<'Low' | 'Medium' | 'High'>('Medium');

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!subject.trim()) return;
    const newTicket: SupportTicket = {
      id: `TKT-${1043 + tickets.length}`,
      subject: subject.trim(),
      priority,
      status: 'Open',
      updatedAt: '2026-11-27',
    };
    setTickets((prev) => [newTicket, ...prev]);
    setSubject('');
  };

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center gap-3">
        <LifeBuoy className="w-6 h-6 text-teal-600 dark:text-teal-400" />
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white">Support Tickets</h1>
          <p className="text-sm text-slate-500">
            Submit and track platform support requests for your tenant workspace.
          </p>
        </div>
      </div>

      <form
        onSubmit={handleCreate}
        className="rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 flex flex-col sm:flex-row gap-3"
      >
        <input
          type="text"
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
          placeholder="Describe your issue or request..."
          className="flex-1 px-3.5 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-300 dark:border-slate-700 text-sm text-slate-900 dark:text-white"
        />
        <select
          value={priority}
          onChange={(e) => setPriority(e.target.value as 'Low' | 'Medium' | 'High')}
          className="px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-300 dark:border-slate-700 text-sm text-slate-900 dark:text-white"
        >
          <option value="Low">Low</option>
          <option value="Medium">Medium</option>
          <option value="High">High</option>
        </select>
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-sm font-semibold transition-colors"
        >
          <Plus className="w-4 h-4" />
          New Ticket
          <Send className="w-3.5 h-3.5" />
        </button>
      </form>

      <div className="rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-hidden">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 dark:bg-slate-800/60 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-5 py-3">Ticket ID</th>
              <th className="px-5 py-3">Subject</th>
              <th className="px-5 py-3">Priority</th>
              <th className="px-5 py-3">Status</th>
              <th className="px-5 py-3">Updated</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
            {tickets.map((t) => (
              <tr key={t.id}>
                <td className="px-5 py-3.5 font-mono text-xs text-slate-500 tabular-nums">{t.id}</td>
                <td className="px-5 py-3.5 font-medium text-slate-900 dark:text-white">
                  {t.subject}
                </td>
                <td className="px-5 py-3.5 text-slate-600 dark:text-slate-300">{t.priority}</td>
                <td className="px-5 py-3.5">
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                      t.status === 'Resolved'
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/20 dark:text-emerald-300 dark:border-emerald-500/30'
                        : t.status === 'In Progress'
                          ? 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-500/20 dark:text-amber-300 dark:border-amber-500/30'
                          : 'bg-blue-50 text-blue-700 border-blue-200 dark:bg-blue-500/20 dark:text-blue-300 dark:border-blue-500/30'
                    }`}
                  >
                    {t.status}
                  </span>
                </td>
                <td className="px-5 py-3.5 text-slate-500 tabular-nums">{t.updatedAt}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default SupportTicketsPage;
