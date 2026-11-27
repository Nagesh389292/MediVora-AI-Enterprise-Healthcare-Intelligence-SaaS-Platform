import React from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Users,
  FlaskConical,
  Calendar,
  Activity,
  Settings,
  HeartPulse,
  Sparkles,
  ShieldCheck,
  Building2,
  Compass,
  Network,
  ServerCog,
  CreditCard,
  BarChart3,
  Palette,
  LifeBuoy,
  Shield,
  PanelLeftClose,
  PanelLeftOpen,
  X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

interface SidebarProps {
  isOpen?: boolean;
  onClose?: () => void;
  isCollapsed?: boolean;
  onToggleCollapse?: () => void;
}

interface NavItem {
  label: string;
  path: string;
  icon: LucideIcon;
  badge?: string;
  roles: string[];
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: 'WORKSPACE',
    items: [
      {
        label: 'Clinical Dashboard',
        path: '/dashboard',
        icon: LayoutDashboard,
        roles: ['ADMIN', 'DOCTOR', 'NURSE', 'LAB_TECH', 'PHARMACIST', 'PATIENT', 'CAREGIVER'],
      },
      {
        label: 'Patient Directory',
        path: '/patients',
        icon: Users,
        badge: '1,000',
        roles: ['ADMIN', 'DOCTOR', 'NURSE', 'LAB_TECH', 'PHARMACIST'],
      },
      {
        label: 'Diagnostics & Labs',
        path: '/diagnostics',
        icon: FlaskConical,
        badge: '350',
        roles: ['ADMIN', 'DOCTOR', 'NURSE', 'LAB_TECH'],
      },
      {
        label: 'Appointments & Queue',
        path: '/appointments',
        icon: Calendar,
        roles: ['ADMIN', 'DOCTOR', 'NURSE', 'PATIENT', 'CAREGIVER'],
      },
      {
        label: 'Hospital Operations',
        path: '/sentinel/operations',
        icon: Building2,
        badge: '300 Beds',
        roles: ['ADMIN', 'DOCTOR', 'NURSE'],
      },
      {
        label: 'Patient Care Portal',
        path: '/portal',
        icon: HeartPulse,
        badge: 'Self-Care',
        roles: ['ADMIN', 'PATIENT'],
      },
      {
        label: 'Caregiver Workspace',
        path: '/caregiver',
        icon: Users,
        badge: 'Family',
        roles: ['ADMIN', 'CAREGIVER'],
      },
      {
        label: 'Patient Journey',
        path: '/my-journey',
        icon: Compass,
        badge: 'Live',
        roles: ['ADMIN', 'DOCTOR', 'NURSE', 'PATIENT', 'CAREGIVER'],
      },
    ],
  },
  {
    title: 'INTELLIGENCE',
    items: [
      {
        label: 'Healthcare AI Insights',
        path: '/analytics',
        icon: Sparkles,
        roles: ['ADMIN', 'DOCTOR', 'NURSE'],
      },
      {
        label: 'Predictive Intelligence',
        path: '/predictive-intelligence',
        icon: Sparkles,
        roles: ['ADMIN', 'DOCTOR', 'NURSE'],
      },
      {
        label: 'Workforce & Capacity BI',
        path: '/capacity-planning',
        icon: Activity,
        roles: ['ADMIN', 'DOCTOR', 'NURSE'],
      },
      {
        label: 'Care Companion Governance',
        path: '/care-companion',
        icon: ShieldCheck,
        roles: ['ADMIN', 'DOCTOR', 'NURSE'],
      },
      {
        label: 'FHIR & Interoperability',
        path: '/interoperability',
        icon: Network,
        roles: ['ADMIN', 'DOCTOR', 'NURSE'],
      },
    ],
  },
  {
    title: 'MANAGEMENT',
    items: [
      {
        label: 'System Operations',
        path: '/admin/operations',
        icon: ServerCog,
        roles: ['ADMIN'],
      },
      {
        label: 'System & Audit Logs',
        path: '/settings',
        icon: Settings,
        roles: ['ADMIN', 'DOCTOR', 'NURSE'],
      },
    ],
  },
  {
    title: 'SAAS CONTROL PLANE',
    items: [
      {
        label: 'Tenant Administration',
        path: '/saas/admin',
        icon: Shield,
        roles: ['ADMIN', 'PLATFORM_SUPER_ADMIN'],
      },
      {
        label: 'Billing & Subscriptions',
        path: '/saas/billing',
        icon: CreditCard,
        roles: ['ADMIN', 'PLATFORM_SUPER_ADMIN'],
      },
      {
        label: 'Metering & Usage',
        path: '/saas/usage',
        icon: BarChart3,
        roles: ['ADMIN', 'PLATFORM_SUPER_ADMIN'],
      },
      {
        label: 'Tenant Branding',
        path: '/saas/branding',
        icon: Palette,
        roles: ['ADMIN', 'PLATFORM_SUPER_ADMIN'],
      },
      {
        label: 'Support Tickets',
        path: '/saas/support',
        icon: LifeBuoy,
        roles: ['ADMIN', 'PLATFORM_SUPER_ADMIN'],
      },
    ],
  },
];

export const Sidebar: React.FC<SidebarProps> = ({
  isOpen = false,
  onClose,
  isCollapsed = false,
  onToggleCollapse,
}) => {
  const { user } = useAuth();
  const userRole = user?.role as string | undefined;

  const visibleGroups = NAV_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => !userRole || item.roles.includes(userRole)),
  })).filter((group) => group.items.length > 0);

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/50 backdrop-blur-[1px] md:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-50 bg-[var(--bg-surface)] border-r border-[var(--border-subtle)] flex flex-col shrink-0 h-screen md:sticky md:top-0 transition-all duration-200 ease-out md:translate-x-0 w-[248px] ${
          isCollapsed ? 'md:w-[72px]' : 'md:w-[248px]'
        } ${isOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0'}`}
      >
        {/* Brand Logo Header */}
        <div
          className={`h-16 flex items-center border-b border-[var(--border-subtle)] shrink-0 ${
            isCollapsed ? 'md:justify-center md:px-2 justify-between px-4' : 'justify-between px-4'
          }`}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 rounded-lg bg-navy-900 dark:bg-tealbrand-600 flex items-center justify-center text-white shrink-0 border border-tealbrand-600/30">
              <HeartPulse className="w-5 h-5 text-teal-400 dark:text-white" aria-hidden="true" />
            </div>
            <div className={isCollapsed ? 'md:hidden' : 'min-w-0'}>
              <div className="flex items-center gap-1.5">
                <span className="font-semibold text-sm tracking-tight text-[var(--text-primary)] truncate">
                  MediVora
                </span>
                <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/20 dark:bg-tealbrand-600/15 dark:text-teal-300">
                  AI
                </span>
              </div>
              <p className="text-[10px] font-medium text-[var(--text-muted)] tracking-wider uppercase truncate">
                Clinical Platform
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1">
            {onToggleCollapse && (
              <button
                type="button"
                onClick={onToggleCollapse}
                className="hidden md:inline-flex p-1.5 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] transition-colors"
                aria-label={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                title={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              >
                {isCollapsed ? (
                  <PanelLeftOpen className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <PanelLeftClose className="w-4 h-4" aria-hidden="true" />
                )}
              </button>
            )}
            {onClose && (
              <button
                type="button"
                onClick={onClose}
                className="md:hidden p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
                aria-label="Close navigation menu"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>

        {/* Navigation Menu */}
        <nav
          aria-label="Primary clinical navigation"
          className="flex-1 px-2.5 py-3 space-y-5 overflow-y-auto overflow-x-hidden"
        >
          {visibleGroups.map((group) => (
            <div key={group.title} className="space-y-1">
              <div
                className={`px-2.5 pb-1 text-[10px] font-semibold text-[var(--text-muted)] uppercase tracking-wider ${
                  isCollapsed ? 'md:sr-only' : ''
                }`}
              >
                {group.title}
              </div>

              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    onClick={onClose}
                    title={isCollapsed ? item.label : undefined}
                    aria-label={item.label}
                    className={({ isActive }) =>
                      `group relative flex items-center rounded-lg text-xs font-medium transition-colors duration-150 min-h-[38px] ${
                        isCollapsed
                          ? 'md:justify-center md:px-2 px-3 justify-between'
                          : 'justify-between px-3'
                      } ${
                        isActive
                          ? 'bg-tealbrand-600 text-white font-semibold shadow-xs'
                          : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]'
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <div className="flex items-center gap-2.5 min-w-0">
                          <Icon
                            className={`w-4 h-4 shrink-0 ${
                              isActive
                                ? 'text-white'
                                : 'text-[var(--text-muted)] group-hover:text-tealbrand-600 dark:group-hover:text-teal-400'
                            }`}
                            aria-hidden="true"
                          />
                          <span className={`truncate ${isCollapsed ? 'md:hidden' : ''}`}>
                            {item.label}
                          </span>
                        </div>
                        {item.badge && (
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold tabular-nums shrink-0 ${
                              isCollapsed ? 'md:hidden' : ''
                            } ${
                              isActive
                                ? 'bg-white/20 text-white'
                                : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                            }`}
                          >
                            {item.badge}
                          </span>
                        )}
                      </>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        {/* Persistent Synthetic Scope Footer Banner */}
        <div
          className={`p-3 border-t border-[var(--border-subtle)] bg-[var(--bg-subtle)]/50 shrink-0 ${
            isCollapsed ? 'md:px-2' : ''
          }`}
        >
          <div
            className={`rounded-xl border border-amber-500/30 bg-[var(--status-warning-bg)] ${
              isCollapsed ? 'md:p-2 md:flex md:justify-center p-3' : 'p-3'
            }`}
            title={isCollapsed ? 'SYNTHETIC DEMO — Multi-tenant isolation active' : undefined}
          >
            <div className="flex items-center gap-2">
              <ShieldCheck
                className="w-4 h-4 text-[var(--status-warning)] shrink-0"
                aria-hidden="true"
              />
              <span
                className={`text-[10px] font-bold uppercase tracking-wider text-[var(--status-warning)] ${
                  isCollapsed ? 'md:hidden' : ''
                }`}
              >
                SYNTHETIC DEMO
              </span>
            </div>
            <p
              className={`text-[11px] text-[var(--text-secondary)] leading-snug mt-1 ${
                isCollapsed ? 'md:hidden' : ''
              }`}
            >
              Multi-tenant RLS isolation active. Non-production validation environment.
            </p>
          </div>
        </div>
      </aside>
    </>
  );
};
