import React, { useCallback, useEffect, useState } from 'react';
import { Building2, CheckCircle, RefreshCw, ShieldAlert, ShieldCheck, Users, X } from 'lucide-react';

interface TenantRecord {
  id: string;
  organization_name: string;
  slug: string;
  plan_id: string;
  status: 'active' | 'pending' | 'suspended';
  user_count: number;
  created_at: string;
}

const MOCK_TENANTS: TenantRecord[] = [
  {
    id: 'ten-001',
    organization_name: 'Mercy General Hospital',
    slug: 'mercy-general',
    plan_id: 'professional',
    status: 'active',
    user_count: 64,
    created_at: '2026-10-12',
  },
  {
    id: 'ten-002',
    organization_name: 'Sunrise Community Clinic',
    slug: 'sunrise-clinic',
    plan_id: 'starter',
    status: 'pending',
    user_count: 8,
    created_at: '2026-11-20',
  },
  {
    id: 'ten-003',
    organization_name: 'Apex Health Network',
    slug: 'apex-health',
    plan_id: 'enterprise',
    status: 'active',
    user_count: 312,
    created_at: '2026-09-01',
  },
];

export const SuperAdminDashboardPage: React.FC = () => {
  const [tenants, setTenants] = useState<TenantRecord[]>(MOCK_TENANTS);
  const [loading, setLoading] = useState<boolean>(false);
  const [actionId, setActionId] = useState<string | null>(null);
  const [pendingModal, setPendingModal] = useState<{
    tenant: TenantRecord;
    action: 'approve' | 'suspend';
  } | null>(null);

  const loadTenants = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/v1/saas/admin/tenants');
      if (res.ok) {
        const data: unknown = await res.json();
        if (Array.isArray(data) && data.length > 0) {
          setTenants(data as TenantRecord[]);
        }
      }
    } catch {
      // Keep mock tenants if backend is unavailable
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadTenants();
  }, [loadTenants]);

  const handleStatusChange = async (tenantId: string, action: 'approve' | 'suspend') => {
    setActionId(tenantId);
    const nextStatus = action === 'approve' ? 'active' : 'suspended';
    try {
      await fetch(`/api/v1/saas/admin/tenants/${tenantId}/${action}`, { method: 'POST' });
    } catch {
      // Optimistically update in synthetic demo mode
    } finally {
      setTenants((prev) =>
        prev.map((t) => (t.id === tenantId ? { ...t, status: nextStatus } : t))
      );
      setActionId(null);
      setPendingModal(null);
    }
  };

  const activeCount = tenants.filter((t) => t.status === 'active').length;
  const pendingCount = tenants.filter((t) => t.status === 'pending').length;
  const totalUsers = tenants.reduce((sum, t) => sum + t.user_count, 0);

  return (
    <div className="p-6 space-y-6">
      {/* Distinct Midnight Navy Control-Plane Header */}
      <div className="bg-[#0F172A] text-white rounded-xl p-6 border border-slate-800 shadow-sm flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="space-y-1.5">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-teal-500/20 text-teal-200 border border-teal-400/30">
            <ShieldCheck className="w-3.5 h-3.5" />
            Platform Control Plane
          </div>
          <h1 className="text-2xl font-bold text-white tracking-tight">
            SaaS Super Admin Console
          </h1>
          <p className="text-xs text-slate-300">
            Manage multi-tenant hospital workspaces, lifecycle approvals, and platform health.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadTenants()}
          disabled={loading}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-xs font-semibold disabled:opacity-50 transition-colors self-start sm:self-auto"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          Refresh Tenants
        </button>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 tabular-nums">
        <div className="p-5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 flex items-center gap-4">
          <div className="w-11 h-11 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-600 dark:text-teal-300 border border-teal-200 dark:border-teal-800 flex items-center justify-center">
            <Building2 className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-slate-500 dark:text-slate-400 font-medium">Active Tenants</div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white">{activeCount}</div>
          </div>
        </div>

        <div className="p-5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 flex items-center gap-4">
          <div className="w-11 h-11 rounded-lg bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-300 border border-amber-200 dark:border-amber-800 flex items-center justify-center">
            <ShieldAlert className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-slate-500 dark:text-slate-400 font-medium">Pending Approvals</div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white">{pendingCount}</div>
          </div>
        </div>

        <div className="p-5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 flex items-center gap-4">
          <div className="w-11 h-11 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-300 border border-blue-200 dark:border-blue-800 flex items-center justify-center">
            <Users className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-slate-500 dark:text-slate-400 font-medium">Total Clinical Seats</div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white">{totalUsers}</div>
          </div>
        </div>
      </div>

      {/* Tenant Table */}
      <div className="rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 dark:bg-slate-800/60 text-xs uppercase text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="px-5 py-3.5">Organization</th>
                <th className="px-5 py-3.5">Plan</th>
                <th className="px-5 py-3.5">Seats</th>
                <th className="px-5 py-3.5">Status</th>
                <th className="px-5 py-3.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {tenants.map((tenant) => (
                <tr key={tenant.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/30">
                  <td className="px-5 py-4">
                    <div className="font-semibold text-slate-900 dark:text-white">
                      {tenant.organization_name}
                    </div>
                    <div className="text-xs text-slate-500 font-mono">{tenant.slug}</div>
                  </td>
                  <td className="px-5 py-4 capitalize text-slate-700 dark:text-slate-300">
                    {tenant.plan_id}
                  </td>
                  <td className="px-5 py-4 text-slate-700 dark:text-slate-300 tabular-nums">
                    {tenant.user_count}
                  </td>
                  <td className="px-5 py-4">
                    <span
                      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium capitalize border ${
                        tenant.status === 'active'
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/20 dark:text-emerald-300 dark:border-emerald-500/30'
                          : tenant.status === 'pending'
                            ? 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-500/20 dark:text-amber-300 dark:border-amber-500/30'
                            : 'bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/20 dark:text-rose-300 dark:border-rose-500/30'
                      }`}
                    >
                      {tenant.status === 'active' && <CheckCircle className="w-3 h-3" />}
                      {tenant.status}
                    </span>
                  </td>
                  <td className="px-5 py-4 text-right space-x-2">
                    {tenant.status !== 'active' && (
                      <button
                        type="button"
                        disabled={actionId === tenant.id}
                        onClick={() => setPendingModal({ tenant, action: 'approve' })}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-medium disabled:opacity-50 transition-colors"
                      >
                        Approve
                      </button>
                    )}
                    {tenant.status !== 'suspended' && (
                      <button
                        type="button"
                        disabled={actionId === tenant.id}
                        onClick={() => setPendingModal({ tenant, action: 'suspend' })}
                        className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-medium disabled:opacity-50 transition-colors"
                      >
                        Suspend
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Tenant Lifecycle Approve / Suspend Confirmation Modal */}
      {pendingModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="tenant-lifecycle-modal-title"
          className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div className="bg-white dark:bg-slate-900 rounded-xl max-w-md w-full p-6 border border-slate-200 dark:border-slate-800 shadow-xl space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <span
                  className={`text-[11px] font-bold uppercase tracking-wider ${
                    pendingModal.action === 'approve'
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-rose-700 dark:text-rose-400'
                  }`}
                >
                  {pendingModal.action === 'approve' ? 'Tenant Activation' : 'Tenant Suspension'}
                </span>
                <h2
                  id="tenant-lifecycle-modal-title"
                  className="text-base font-bold text-slate-900 dark:text-white mt-0.5"
                >
                  {pendingModal.action === 'approve' ? 'Approve Tenant Workspace' : 'Suspend Tenant Workspace'}
                </h2>
              </div>
              <button
                type="button"
                aria-label="Close modal"
                onClick={() => setPendingModal(null)}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 text-xs space-y-1">
              <div className="font-bold text-slate-900 dark:text-white">
                {pendingModal.tenant.organization_name}
              </div>
              <div className="text-slate-500 dark:text-slate-400 tabular-nums">
                Slug: <span className="font-mono">{pendingModal.tenant.slug}</span> • Plan:{' '}
                <span className="capitalize">{pendingModal.tenant.plan_id}</span> • Seats:{' '}
                {pendingModal.tenant.user_count}
              </div>
            </div>

            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
              {pendingModal.action === 'approve'
                ? 'Approving this workspace provisions clinical EHR access and activates tenant authentication.'
                : 'Suspending this workspace immediately revokes active tenant API access until reactivated.'}
            </p>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-200 dark:border-slate-800">
              <button
                type="button"
                onClick={() => setPendingModal(null)}
                className="px-4 py-2 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={actionId === pendingModal.tenant.id}
                onClick={() => void handleStatusChange(pendingModal.tenant.id, pendingModal.action)}
                className={`px-4 py-2 rounded-lg text-xs font-semibold text-white disabled:opacity-50 transition-colors ${
                  pendingModal.action === 'approve'
                    ? 'bg-emerald-600 hover:bg-emerald-700'
                    : 'bg-rose-600 hover:bg-rose-700'
                }`}
              >
                {actionId === pendingModal.tenant.id
                  ? 'Processing...'
                  : pendingModal.action === 'approve'
                    ? 'Confirm Approval'
                    : 'Confirm Suspension'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default SuperAdminDashboardPage;
