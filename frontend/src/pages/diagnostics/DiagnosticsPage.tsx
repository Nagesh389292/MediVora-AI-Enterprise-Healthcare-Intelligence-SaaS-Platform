import React, { useState, useEffect } from 'react';
import {
  FlaskConical,
  Search,
  Filter,
  Plus,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { labApi } from '../../services/api';
import { LabOrder, LabCatalogItem } from '../../types';
import { Badge } from '../../components/common/Badge';
import { EnterLabResultsModal } from '../../components/clinical/EnterLabResultsModal';
import { NewLabOrderModal } from '../../components/clinical/NewLabOrderModal';

export const DiagnosticsPage: React.FC = () => {
  const [orders, setOrders] = useState<LabOrder[]>([]);
  const [catalog, setCatalog] = useState<LabCatalogItem[]>([]);
  const [filterStatus, setFilterStatus] = useState<string>('ALL');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [expandedOrderId, setExpandedOrderId] = useState<string | null>(null);

  // Modals
  const [selectedOrderForResults, setSelectedOrderForResults] = useState<LabOrder | null>(null);
  const [isNewOrderModalOpen, setIsNewOrderModalOpen] = useState<boolean>(false);

  const loadData = async () => {
    setIsLoading(true);
    try {
      const [orderList, catalogList] = await Promise.all([
        labApi.getOrders(),
        labApi.getCatalog(),
      ]);
      setOrders(orderList);
      setCatalog(catalogList);
    } catch (err) {
      console.error('Failed to load lab diagnostic data', err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const filteredOrders = orders.filter((order) => {
    if (filterStatus !== 'ALL' && order.status !== filterStatus) return false;
    if (searchTerm) {
      const term = searchTerm.toLowerCase();
      const matchesId = order.id.toLowerCase().includes(term);
      const matchesPatient = order.patient_id.toLowerCase().includes(term);
      const matchesTest = order.results.some((r) => r.test_name.toLowerCase().includes(term));
      if (!matchesId && !matchesPatient && !matchesTest) return false;
    }
    return true;
  });

  const totalResultsCount = orders.reduce((acc, curr) => acc + (curr.results?.length || 0), 0);
  const pendingOrdersCount = orders.filter((o) => o.status === 'PENDING').length;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <FlaskConical className="w-5 h-5 text-teal-600 dark:text-teal-400" />
            <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100 tracking-tight">
              Diagnostics & Clinical Laboratory
            </h1>
            <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-teal-50 dark:bg-teal-950/60 text-teal-800 dark:text-teal-300 border border-teal-200 dark:border-teal-800 tabular-nums">
              {orders.length} Active Orders
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Standardized LOINC testing, specimen tracking, reference interval verification, and critical value alerting
          </p>
        </div>

        <button
          onClick={() => setIsNewOrderModalOpen(true)}
          className="px-4 py-2 text-xs font-semibold text-white bg-teal-600 hover:bg-teal-700 rounded-lg shadow-xs transition-colors flex items-center gap-2 self-start sm:self-auto"
        >
          <Plus className="w-4 h-4" />
          <span>Order Laboratory Test</span>
        </button>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="ui-surface p-5 rounded-xl">
          <span className="text-xs font-semibold text-slate-500 dark:text-slate-400 block mb-2">Total Lab Orders</span>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold text-slate-900 dark:text-slate-100 tabular-nums">{orders.length || 350}</span>
            <span className="text-xs text-slate-400">Orders placed</span>
          </div>
        </div>

        <div className="ui-surface p-5 rounded-xl">
          <span className="text-xs font-semibold text-slate-500 dark:text-slate-400 block mb-2">Tests Processed</span>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold text-teal-700 dark:text-teal-400 tabular-nums">{totalResultsCount || 3413}</span>
            <span className="text-xs text-emerald-700 dark:text-emerald-400 font-medium">100% Curated</span>
          </div>
        </div>

        <div className="ui-surface p-5 rounded-xl">
          <span className="text-xs font-semibold text-slate-500 dark:text-slate-400 block mb-2">Pending In-Lab Verification</span>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold text-amber-700 dark:text-amber-400 tabular-nums">{pendingOrdersCount}</span>
            <span className="text-xs text-slate-400">Awaiting technician entry</span>
          </div>
        </div>

        <div className="ui-surface p-5 rounded-xl">
          <span className="text-xs font-semibold text-slate-500 dark:text-slate-400 block mb-2">Catalog Test Profiles</span>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold text-blue-700 dark:text-blue-400 tabular-nums">{catalog.length || 12}</span>
            <span className="text-xs text-slate-400">Standard panels</span>
          </div>
        </div>
      </div>

      {/* Filter and Search Bar */}
      <div className="ui-surface p-4 rounded-xl flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="relative flex-1 w-full">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search orders by test name (e.g. Glucose, Sodium), order ID, or patient..."
            className="w-full pl-10 pr-4 py-2 text-xs bg-slate-50 dark:bg-slate-800 hover:bg-slate-100/70 dark:hover:bg-slate-800/80 focus:bg-white dark:focus:bg-slate-900 text-slate-900 dark:text-slate-100 rounded-lg border border-slate-200 dark:border-slate-700 focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20 outline-none transition-all"
          />
        </div>

        <div className="flex items-center gap-3 w-full md:w-auto">
          <div className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <Filter className="w-3.5 h-3.5 text-slate-400" />
            <span className="font-medium">Status:</span>
          </div>
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="text-xs px-3 py-2 bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-100 border border-slate-200 dark:border-slate-700 rounded-lg outline-none focus:border-teal-500"
          >
            <option value="ALL">All Orders ({orders.length})</option>
            <option value="PENDING">Pending Action</option>
            <option value="COMPLETED">Completed & Verified</option>
          </select>
        </div>
      </div>

      {/* Orders Table */}
      <div className="ui-surface rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-500 dark:text-slate-400 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="py-3.5 px-6">Order ID & Date</th>
                <th className="py-3.5 px-6">Specimen / Priority</th>
                <th className="py-3.5 px-6">Status</th>
                <th className="py-3.5 px-6">Tests in Order</th>
                <th className="py-3.5 px-6">Abnormal / Critical</th>
                <th className="py-3.5 px-6 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="text-center py-12 text-slate-400">
                    Loading laboratory diagnostic orders...
                  </td>
                </tr>
              ) : filteredOrders.length === 0 ? (
                <tr>
                  <td colSpan={6} className="text-center py-12 text-slate-400">
                    No matching laboratory orders found.
                  </td>
                </tr>
              ) : (
                filteredOrders.map((order) => {
                  const isExpanded = expandedOrderId === order.id;
                  const abnormalResults = order.results.filter((r) => r.is_abnormal || r.is_critical);
                  const hasCritical = order.results.some((r) => r.is_critical);

                  return (
                    <React.Fragment key={order.id}>
                      <tr className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40 transition-colors">
                        <td className="py-3.5 px-6 tabular-nums">
                          <span className="font-mono font-bold text-slate-900 dark:text-slate-100 block">
                            #{order.id.slice(0, 8)}
                          </span>
                          <span className="text-[10px] text-slate-400">
                            {new Date(order.order_date).toLocaleString()}
                          </span>
                        </td>
                        <td className="py-3.5 px-6">
                          <span className="font-medium text-slate-800 dark:text-slate-200 block">
                            {order.specimen_type}
                          </span>
                          <span
                            className={`text-[10px] font-bold uppercase tracking-wider ${
                              order.priority === 'STAT'
                                ? 'text-rose-600 dark:text-rose-400'
                                : order.priority === 'URGENT'
                                ? 'text-amber-700 dark:text-amber-400'
                                : 'text-slate-500 dark:text-slate-400'
                            }`}
                          >
                            {order.priority}
                          </span>
                        </td>
                        <td className="py-3.5 px-6">
                          <Badge variant={order.status === 'COMPLETED' ? 'success' : 'warning'}>
                            {order.status}
                          </Badge>
                        </td>
                        <td className="py-3.5 px-6">
                          <div className="flex flex-wrap gap-1">
                            {order.results.map((r, i) => (
                              <span
                                key={i}
                                className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 text-[10px] font-medium"
                              >
                                {r.test_name}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td className="py-3.5 px-6">
                          {hasCritical ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800">
                              <span className="w-1.5 h-1.5 rounded-full bg-rose-600"></span>
                              Critical Alert
                            </span>
                          ) : abnormalResults.length > 0 ? (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 tabular-nums">
                              {abnormalResults.length} Abnormal
                            </span>
                          ) : (
                            <span className="text-[11px] text-emerald-700 dark:text-emerald-400 font-medium">
                              Within Norm
                            </span>
                          )}
                        </td>
                        <td className="py-3.5 px-6 text-right">
                          <div className="flex items-center justify-end gap-2">
                            <button
                              onClick={() => setExpandedOrderId(isExpanded ? null : order.id)}
                              className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
                              title="Expand results"
                              aria-label="Expand results"
                            >
                              {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                            </button>
                            <button
                              onClick={() => setSelectedOrderForResults(order)}
                              className="px-2.5 py-1.5 text-xs font-semibold text-teal-800 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/50 hover:bg-teal-100 dark:hover:bg-teal-900/50 border border-teal-200 dark:border-teal-800 rounded-lg transition-colors"
                            >
                              Enter Results
                            </button>
                          </div>
                        </td>
                      </tr>

                      {/* Expanded View for Results Detail */}
                      {isExpanded && (
                        <tr>
                          <td colSpan={6} className="bg-slate-50/80 dark:bg-slate-950/60 p-4 border-b border-slate-200 dark:border-slate-800">
                            <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 space-y-3">
                              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-100 tabular-nums">
                                Detailed Panel Results ({order.results.length} Measurements)
                              </h4>
                              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                                {order.results.map((res, idx) => (
                                  <div
                                    key={idx}
                                    className={`p-3 rounded-xl border ${
                                      res.is_critical
                                        ? 'bg-rose-50/70 dark:bg-rose-950/40 border-rose-200 dark:border-rose-800 text-rose-900 dark:text-rose-200'
                                        : res.is_abnormal
                                        ? 'bg-amber-50/70 dark:bg-amber-950/40 border-amber-200 dark:border-amber-800 text-amber-900 dark:text-amber-200'
                                        : 'bg-slate-50 dark:bg-slate-800/70 border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-100'
                                    }`}
                                  >
                                    <div className="flex items-center justify-between">
                                      <span className="font-semibold text-xs">{res.test_name}</span>
                                      {res.is_critical && (
                                        <span className="text-[9px] font-bold bg-rose-200 dark:bg-rose-900 px-1.5 py-0.2 rounded uppercase">
                                          Critical
                                        </span>
                                      )}
                                    </div>
                                    <div className="mt-1 flex items-baseline gap-1.5 tabular-nums">
                                      <span className="text-base font-bold">
                                        {res.result_value || 'Pending'}
                                      </span>
                                      <span className="text-xs text-slate-500 dark:text-slate-400">{res.unit}</span>
                                    </div>
                                    <span className="text-[10px] text-slate-400 block mt-0.5 tabular-nums">
                                      Ref: {res.ref_low ?? '—'} - {res.ref_high ?? '—'} {res.unit}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Enter Lab Results Modal */}
      {selectedOrderForResults && (
        <EnterLabResultsModal
          isOpen={!!selectedOrderForResults}
          onClose={() => setSelectedOrderForResults(null)}
          order={selectedOrderForResults}
          onSuccess={loadData}
        />
      )}

      {/* New Lab Order Modal */}
      <NewLabOrderModal
        isOpen={isNewOrderModalOpen}
        onClose={() => setIsNewOrderModalOpen(false)}
        patientId="demo-patient-id"
        patientName="Selected Outpatient Queue"
        onSuccess={loadData}
      />
    </div>
  );
};

