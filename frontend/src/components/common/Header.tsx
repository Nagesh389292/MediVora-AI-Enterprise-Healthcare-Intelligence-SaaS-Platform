import React, { useEffect, useState } from 'react';
import {
  Search,
  Bell,
  ChevronDown,
  Building2,
  LogOut,
  Menu,
  Sun,
  Moon,
} from 'lucide-react';
import { useAuth, DEMO_PROFILES } from '../../context/AuthContext';
import { useTheme } from '../../context/ThemeContext';
import { apiClient } from '../../services/api';

interface BrandingResponse {
  organization_id: string;
  configured: boolean;
  portal_title?: string | null;
}

export const Header: React.FC<{ onOpenSearch?: () => void; onOpenMobileMenu?: () => void }> = ({
  onOpenSearch,
  onOpenMobileMenu,
}) => {
  const { user, quickSwitchRole, logout, isDemoMode } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [isRoleDropdownOpen, setIsRoleDropdownOpen] = useState(false);
  const [orgDisplayName, setOrgDisplayName] = useState<string>('Tenant Workspace');

  useEffect(() => {
    let active = true;
    const orgId = user?.organization_id;
    if (!orgId) {
      setOrgDisplayName('Tenant Workspace');
      return;
    }

    const fetchOrgBranding = async () => {
      try {
        const res = await apiClient.get<BrandingResponse>(`/saas/branding/${orgId}`);
        if (active) {
          const resolvedName = res.data?.portal_title?.trim();
          setOrgDisplayName(resolvedName || 'Tenant Workspace');
        }
      } catch {
        if (active) {
          setOrgDisplayName('Tenant Workspace');
        }
      }
    };

    void fetchOrgBranding();
    return () => {
      active = false;
    };
  }, [user?.organization_id]);

  return (
    <header className="sticky top-0 z-30 h-16 bg-[var(--bg-surface)]/95 backdrop-blur-md border-b border-[var(--border-subtle)] px-3 sm:px-6 flex items-center justify-between gap-3">
      {/* Left: Mobile Drawer Button, Organization Badge & Global Search */}
      <div className="flex items-center gap-2 sm:gap-4 flex-1 min-w-0 max-w-2xl">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="md:hidden p-2 rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] shrink-0"
            aria-label="Open navigation menu"
          >
            <Menu className="w-5 h-5" aria-hidden="true" />
          </button>
        )}

        {/* Active Tenant Organization Pill */}
        <div className="hidden lg:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--bg-subtle)] border border-[var(--border-subtle)] text-[var(--text-primary)] text-xs font-medium shrink-0">
          <Building2 className="w-3.5 h-3.5 text-tealbrand-600 dark:text-teal-400" aria-hidden="true" />
          <span className="truncate max-w-[180px]">{orgDisplayName}</span>
          <span className="flex h-2 w-2 relative ml-0.5" aria-hidden="true">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
          </span>
        </div>

        {/* Global Patient / Search Input */}
        <div className="relative w-full max-w-md">
          <div
            className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[var(--text-muted)]"
            aria-hidden="true"
          >
            <Search className="w-4 h-4" />
          </div>
          <input
            type="text"
            aria-label="Global patient search"
            placeholder="Search patient by MRN, name, phone, or condition..."
            onClick={onOpenSearch}
            className="w-full h-9 pl-9 pr-11 text-xs bg-[var(--bg-subtle)]/70 hover:bg-[var(--bg-subtle)] focus:bg-[var(--bg-surface)] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] rounded-lg border border-[var(--border-subtle)] focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20 transition-all outline-none"
          />
          <div className="absolute inset-y-0 right-0 pr-2.5 flex items-center pointer-events-none">
            <kbd className="hidden sm:inline-block px-1.5 py-0.5 text-[10px] font-mono text-[var(--text-muted)] bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded">
              ⌘K
            </kbd>
          </div>
        </div>
      </div>

      {/* Right: Theme Toggle, Notifications & User Session Dropdown */}
      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        {/* Light / Dark Theme Toggle */}
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          className="p-2 rounded-lg text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] border border-transparent hover:border-[var(--border-subtle)] transition-colors"
        >
          {theme === 'dark' ? (
            <Sun className="w-4.5 h-4.5 text-amber-400" aria-hidden="true" />
          ) : (
            <Moon className="w-4.5 h-4.5" aria-hidden="true" />
          )}
        </button>

        {/* Notifications Button */}
        <button
          type="button"
          className="relative p-2 rounded-lg text-[var(--text-secondary)] hover:text-tealbrand-600 hover:bg-[var(--bg-subtle)] transition-colors"
          aria-label="Clinical Alerts and Notifications"
          title="Clinical Alerts & Notifications"
        >
          <Bell className="w-4.5 h-4.5" aria-hidden="true" />
          <span className="absolute top-1.5 right-1.5 flex h-2 w-2" aria-hidden="true">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-rose-400 opacity-75" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-rose-500" />
          </span>
        </button>

        {/* User Session & Role Switcher Pill */}
        <div className="relative">
          <button
            type="button"
            onClick={() => setIsRoleDropdownOpen(!isRoleDropdownOpen)}
            aria-expanded={isRoleDropdownOpen}
            aria-haspopup="menu"
            aria-label="User profile and session menu"
            className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-subtle)]/60 hover:bg-[var(--bg-subtle)] transition-colors text-left"
          >
            <div className="w-8 h-8 rounded-lg bg-navy-900 dark:bg-tealbrand-600 text-white flex items-center justify-center font-semibold text-xs shrink-0">
              {user?.first_name?.[0] || 'U'}
              {user?.last_name?.[0] || ''}
            </div>
            <div className="hidden sm:block text-left pr-1">
              <div className="flex items-center gap-1.5">
                <span className="text-xs font-semibold text-[var(--text-primary)] leading-tight">
                  {user?.first_name} {user?.last_name}
                </span>
                <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/20 dark:bg-tealbrand-600/15 dark:text-teal-300">
                  {user?.role}
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)] truncate max-w-[150px] leading-tight">
                {user?.email}
              </p>
            </div>
            <ChevronDown className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
          </button>

          {/* Session & Demo Switcher Dropdown */}
          {isRoleDropdownOpen && (
            <>
              <div
                className="fixed inset-0 z-40"
                onClick={() => setIsRoleDropdownOpen(false)}
                aria-hidden="true"
              />
              <div
                role="menu"
                className="absolute right-0 mt-2 w-72 sm:w-80 max-w-[calc(100vw-1.5rem)] rounded-xl bg-[var(--bg-surface)] shadow-[var(--shadow-popover)] border border-[var(--border-subtle)] py-2 z-50"
              >
                <div className="px-4 py-2.5 border-b border-[var(--border-subtle)]">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)] uppercase tracking-wider">
                      User Profile & Session
                    </span>
                    {isDemoMode && (
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-[var(--status-warning-bg)] text-[var(--status-warning)] border border-amber-500/30">
                        DEV DEMO
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-[var(--text-primary)] mt-1 font-medium">
                    {user?.first_name} {user?.last_name} ({user?.email})
                  </p>
                  <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
                    Org: {orgDisplayName} • Role:{' '}
                    <strong className="text-tealbrand-600 dark:text-teal-400 font-semibold">
                      {user?.role}
                    </strong>
                  </p>
                </div>

                {isDemoMode && (
                  <div className="p-1.5 space-y-1">
                    <div className="px-2.5 py-1 text-[10px] font-semibold text-[var(--text-muted)] uppercase tracking-wider">
                      Switch Role (Authenticates via Backend)
                    </div>
                    {DEMO_PROFILES.map((profile) => {
                      const isCurrent = user?.email === profile.email;
                      return (
                        <button
                          key={profile.email}
                          type="button"
                          onClick={() => {
                            quickSwitchRole(profile);
                            setIsRoleDropdownOpen(false);
                          }}
                          className={`w-full flex items-center gap-3 px-2.5 py-2 rounded-lg text-left transition-colors ${
                            isCurrent
                              ? 'bg-tealbrand-50 text-tealbrand-700 dark:bg-tealbrand-600/15 dark:text-teal-200 font-medium'
                              : 'hover:bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                          }`}
                        >
                          <div className="w-7 h-7 rounded-lg bg-navy-900 dark:bg-tealbrand-600 text-white flex items-center justify-center font-semibold text-[11px] shrink-0">
                            {profile.name[0]}
                          </div>
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-medium truncate">{profile.name}</span>
                              <span className="text-[9px] px-1.5 py-0.5 rounded bg-[var(--bg-subtle)] text-[var(--text-secondary)] font-semibold uppercase shrink-0">
                                {profile.role}
                              </span>
                            </div>
                            <p className="text-[10px] text-[var(--text-muted)] truncate">
                              {profile.title}
                            </p>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}

                <div className="border-t border-[var(--border-subtle)] pt-1.5 mt-1 px-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      logout();
                      setIsRoleDropdownOpen(false);
                    }}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[var(--status-critical)] hover:bg-[var(--status-critical-bg)] text-xs font-medium transition-colors"
                  >
                    <LogOut className="w-4 h-4" aria-hidden="true" />
                    <span>Sign Out of Current Session</span>
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </header>
  );
};
