import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { DashboardLayout } from './layouts/DashboardLayout';

const LoginPage = lazy(() =>
  import('./pages/login/LoginPage').then((m) => ({ default: m.LoginPage }))
);
const DashboardPage = lazy(() =>
  import('./pages/dashboard/DashboardPage').then((m) => ({ default: m.DashboardPage }))
);
const PatientDirectoryPage = lazy(() =>
  import('./pages/patients/PatientDirectoryPage').then((m) => ({ default: m.PatientDirectoryPage }))
);
const PatientDetailPage = lazy(() =>
  import('./pages/patients/PatientDetailPage').then((m) => ({ default: m.PatientDetailPage }))
);
const DiagnosticsPage = lazy(() =>
  import('./pages/diagnostics/DiagnosticsPage').then((m) => ({ default: m.DiagnosticsPage }))
);
const AppointmentsPage = lazy(() =>
  import('./pages/appointments/AppointmentsPage').then((m) => ({ default: m.AppointmentsPage }))
);
const OperationsCommandCentrePage = lazy(() =>
  import('./pages/sentinel/OperationsCommandCentrePage').then((m) => ({
    default: m.OperationsCommandCentrePage,
  }))
);
const PatientJourneyPage = lazy(() =>
  import('./pages/patient/PatientJourneyPage').then((m) => ({ default: m.PatientJourneyPage }))
);
const PatientPortalPage = lazy(() =>
  import('./pages/patient/PatientPortalPage').then((m) => ({ default: m.PatientPortalPage }))
);
const CaregiverPortalPage = lazy(() =>
  import('./pages/caregiver/CaregiverPortalPage').then((m) => ({ default: m.CaregiverPortalPage }))
);
const AnalyticsPage = lazy(() =>
  import('./pages/analytics/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage }))
);
const SettingsPage = lazy(() =>
  import('./pages/settings/SettingsPage').then((m) => ({ default: m.SettingsPage }))
);
const CareCompanionDashboardPage = lazy(() =>
  import('./pages/care-companion/CareCompanionDashboardPage').then((m) => ({
    default: m.CareCompanionDashboardPage,
  }))
);
const PatientInstructionManagementPage = lazy(() =>
  import('./pages/care-companion/PatientInstructionManagementPage').then((m) => ({
    default: m.PatientInstructionManagementPage,
  }))
);
const ClinicalApprovalWorkflowPage = lazy(() =>
  import('./pages/care-companion/ClinicalApprovalWorkflowPage').then((m) => ({
    default: m.ClinicalApprovalWorkflowPage,
  }))
);
const TranslationGovernancePage = lazy(() =>
  import('./pages/care-companion/TranslationGovernancePage').then((m) => ({
    default: m.TranslationGovernancePage,
  }))
);
const EmergencyProfileAdminPage = lazy(() =>
  import('./pages/care-companion/EmergencyProfileAdminPage').then((m) => ({
    default: m.EmergencyProfileAdminPage,
  }))
);
const PredictiveIntelligencePage = lazy(() =>
  import('./pages/predictive-intelligence/PredictiveIntelligencePage').then((m) => ({
    default: m.PredictiveIntelligencePage,
  }))
);
const WorkforceCapacityStudioPage = lazy(() =>
  import('./pages/capacity/WorkforceCapacityStudioPage').then((m) => ({
    default: m.WorkforceCapacityStudioPage,
  }))
);
const InteroperabilityPage = lazy(() =>
  import('./pages/interoperability/InteroperabilityPage').then((m) => ({
    default: m.InteroperabilityPage,
  }))
);
const SystemOperationsPage = lazy(() =>
  import('./pages/admin/SystemOperationsPage').then((m) => ({
    default: m.SystemOperationsPage,
  }))
);
const LandingPage = lazy(() =>
  import('./pages/LandingPage').then((m) => ({ default: m.LandingPage }))
);
const PricingPage = lazy(() =>
  import('./pages/PricingPage').then((m) => ({ default: m.PricingPage }))
);
const OnboardingWizardPage = lazy(() =>
  import('./pages/saas/OnboardingWizardPage').then((m) => ({
    default: m.OnboardingWizardPage,
  }))
);
const SuperAdminDashboardPage = lazy(() =>
  import('./pages/saas/SuperAdminDashboardPage').then((m) => ({
    default: m.SuperAdminDashboardPage,
  }))
);
const SubscriptionBillingPage = lazy(() =>
  import('./pages/saas/SubscriptionBillingPage').then((m) => ({
    default: m.SubscriptionBillingPage,
  }))
);
const UsageDashboardPage = lazy(() =>
  import('./pages/saas/UsageDashboardPage').then((m) => ({
    default: m.UsageDashboardPage,
  }))
);
const TenantBrandingPage = lazy(() =>
  import('./pages/saas/TenantBrandingPage').then((m) => ({
    default: m.TenantBrandingPage,
  }))
);
const SupportTicketsPage = lazy(() =>
  import('./pages/saas/SupportTicketsPage').then((m) => ({
    default: m.SupportTicketsPage,
  }))
);

const RouteLoadingFallback: React.FC = () => (
  <div className="flex items-center justify-center min-h-[50vh]">
    <div className="text-center space-y-2">
      <div className="w-8 h-8 border-2 border-purple-600 border-t-transparent rounded-full animate-spin mx-auto" />
      <p className="text-xs text-slate-400">Loading MediVora module...</p>
    </div>
  </div>
);

// Protected Route Guard
const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-slate-50">
        <div className="text-center space-y-2">
          <div className="w-8 h-8 border-2 border-purple-600 border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-xs text-slate-400">Verifying MediVora credentials...</p>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
};

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Suspense fallback={<RouteLoadingFallback />}>
          <Routes>
            {/* Public SaaS Marketing & Onboarding Routes */}
            <Route path="/" element={<LandingPage />} />
            <Route path="/pricing" element={<PricingPage />} />
            <Route path="/register" element={<OnboardingWizardPage />} />

            {/* Public Auth Route */}
            <Route path="/login" element={<LoginPage />} />

            {/* Protected Clinical Workspace */}
            <Route
              element={
                <ProtectedRoute>
                  <DashboardLayout />
                </ProtectedRoute>
              }
            >
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="patients" element={<PatientDirectoryPage />} />
              <Route path="patients/:id" element={<PatientDetailPage />} />
              <Route path="diagnostics" element={<DiagnosticsPage />} />
              <Route path="appointments" element={<AppointmentsPage />} />
              <Route path="sentinel/operations" element={<OperationsCommandCentrePage />} />
              <Route path="my-journey" element={<PatientJourneyPage />} />
              <Route path="portal" element={<PatientPortalPage />} />
              <Route path="care-companion/patient" element={<PatientPortalPage />} />
              <Route path="caregiver" element={<CaregiverPortalPage />} />
              <Route path="care-companion/caregiver" element={<CaregiverPortalPage />} />
              <Route path="analytics" element={<AnalyticsPage />} />
              <Route path="settings" element={<SettingsPage />} />

              {/* Care Companion Governance Console (Phase 4B.1) */}
              <Route path="care-companion" element={<CareCompanionDashboardPage />} />
              <Route path="care-companion/instructions" element={<PatientInstructionManagementPage />} />
              <Route path="care-companion/approvals" element={<ClinicalApprovalWorkflowPage />} />
              <Route path="care-companion/translations" element={<TranslationGovernancePage />} />
              <Route path="care-companion/emergency-profile" element={<EmergencyProfileAdminPage />} />

              {/* Predictive Intelligence & Model Governance (Phase 5) */}
              <Route path="predictive-intelligence" element={<PredictiveIntelligencePage />} />
              <Route path="capacity-planning" element={<WorkforceCapacityStudioPage />} />

              {/* Healthcare Interoperability & FHIR R4 Control Plane (Phase 6E) */}
              <Route path="interoperability" element={<InteroperabilityPage />} />

              {/* Admin System Operations & Operational Telemetry (Phase 6G) */}
              <Route path="admin" element={<SystemOperationsPage />} />
              <Route path="admin/operations" element={<SystemOperationsPage />} />

              {/* SaaS Multi-Tenant Management (Phase 7) */}
              <Route path="saas/admin" element={<SuperAdminDashboardPage />} />
              <Route path="saas/billing" element={<SubscriptionBillingPage />} />
              <Route path="saas/usage" element={<UsageDashboardPage />} />
              <Route path="saas/branding" element={<TenantBrandingPage />} />
              <Route path="saas/support" element={<SupportTicketsPage />} />
            </Route>

            {/* Fallback */}
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;

