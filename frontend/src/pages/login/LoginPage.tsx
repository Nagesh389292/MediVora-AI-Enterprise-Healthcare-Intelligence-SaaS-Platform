import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Eye,
  EyeOff,
  HeartPulse,
  Lock,
  Mail,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useAuth, DEMO_PROFILES, DemoUserOption } from '../../context/AuthContext';

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const { login, quickSwitchRole, isLoading, error, isDemoMode } = useAuth();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    try {
      await login(email, password);
      navigate('/dashboard');
    } catch (err: any) {
      setLocalError(err.message || 'Login failed.');
    }
  };

  const handleQuickLogin = async (profile: DemoUserOption) => {
    setLocalError(null);
    try {
      await quickSwitchRole(profile);
      navigate('/dashboard');
    } catch {
      setLocalError('Failed to sign in as ' + profile.name);
    }
  };

  return (
    <main className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col items-center justify-center p-4 sm:p-6">
      <div className="w-full max-w-md space-y-4">
        {/* Synthetic Demo Environment Notice */}
        <div className="rounded-xl border border-amber-500/30 bg-[var(--status-warning-bg)] px-4 py-2.5 flex items-center gap-2.5 text-xs text-[var(--text-primary)]">
          <ShieldAlert className="w-4 h-4 text-[var(--status-warning)] shrink-0" aria-hidden="true" />
          <span>
            <strong>SYNTHETIC DEMO ENVIRONMENT</strong> — Simulated clinical data only. No real PHI.
          </span>
        </div>

        {/* Auth Card */}
        <div className="w-full bg-[var(--bg-surface)] rounded-xl shadow-[var(--shadow-popover)] border border-[var(--border-subtle)] p-6 sm:p-8 space-y-6">
          {/* Brand Header */}
          <div className="text-center space-y-2.5">
            <div className="w-11 h-11 rounded-xl bg-navy-900 dark:bg-tealbrand-600 text-white flex items-center justify-center mx-auto border border-tealbrand-600/30">
              <HeartPulse className="w-6 h-6 text-teal-400 dark:text-white" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)] flex items-center justify-center gap-2">
                <span>MediVora</span>
                <span className="px-2 py-0.5 rounded-md text-xs font-semibold bg-tealbrand-50 text-tealbrand-700 border border-tealbrand-600/20 dark:bg-tealbrand-600/15 dark:text-teal-300">
                  AI
                </span>
              </h1>
              <p className="text-xs text-[var(--text-secondary)] mt-1">
                Enterprise Healthcare Intelligence & Clinical Decision Support
              </p>
            </div>
          </div>

          {/* Error Notification */}
          {(localError || error) && (
            <div
              role="alert"
              className="p-3 rounded-lg bg-[var(--status-critical-bg)] border border-rose-500/30 text-[var(--status-critical)] text-xs font-medium"
            >
              {localError || error}
            </div>
          )}

          {/* Standard Email / Password Form */}
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label
                htmlFor="login-email"
                className="block text-xs font-semibold text-[var(--text-primary)]"
              >
                Email Address
              </label>
              <div className="relative">
                <Mail
                  className="w-4 h-4 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id="login-email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@hospital.org"
                  className="w-full h-10 pl-9 pr-3.5 text-sm bg-[var(--bg-surface)] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] border border-[var(--border-subtle)] rounded-lg focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20 outline-none transition-all"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="login-password"
                className="block text-xs font-semibold text-[var(--text-primary)]"
              >
                Password
              </label>
              <div className="relative">
                <Lock
                  className="w-4 h-4 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full h-10 pl-9 pr-10 text-sm bg-[var(--bg-surface)] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] border border-[var(--border-subtle)] rounded-lg focus:border-tealbrand-600 focus:ring-2 focus:ring-tealbrand-600/20 outline-none transition-all"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  title={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute inset-y-0 right-0 px-3 flex items-center text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                >
                  {showPassword ? (
                    <EyeOff className="w-4 h-4" aria-hidden="true" />
                  ) : (
                    <Eye className="w-4 h-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="w-full h-11 min-h-[44px] text-sm font-semibold text-white bg-tealbrand-600 hover:bg-tealbrand-700 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg shadow-xs transition-colors flex items-center justify-center gap-2"
            >
              <span>{isLoading ? 'Authenticating...' : 'Sign In to Clinical Workspace'}</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </button>
          </form>

          {/* Quick Demo Persona Switcher (Development & Evaluation Mode Only) */}
          {isDemoMode && (
            <div className="border-t border-[var(--border-subtle)] pt-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-[var(--text-muted)] uppercase tracking-wider">
                  Evaluation Persona Sign-In
                </span>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-[var(--status-warning-bg)] text-[var(--status-warning)] border border-amber-500/30">
                  DEV DEMO ONLY
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">
                Authenticates via backend{' '}
                <code className="text-tealbrand-600 dark:text-teal-400 font-mono">/auth/login</code>{' '}
                using seeded evaluation accounts.
              </p>

              <div className="grid grid-cols-1 gap-2">
                {DEMO_PROFILES.map((profile) => (
                  <button
                    key={profile.email}
                    type="button"
                    disabled={isLoading}
                    onClick={() => handleQuickLogin(profile)}
                    className="flex items-center justify-between p-2.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] hover:bg-tealbrand-50/70 dark:hover:bg-tealbrand-600/10 hover:border-tealbrand-600/40 disabled:opacity-50 transition-colors text-left group"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="w-7 h-7 rounded-lg bg-navy-900 dark:bg-tealbrand-600 text-white flex items-center justify-center font-semibold text-xs shrink-0">
                        {profile.name[0]}
                      </div>
                      <div className="min-w-0">
                        <span className="text-xs font-semibold text-[var(--text-primary)] group-hover:text-tealbrand-700 dark:group-hover:text-teal-300 block leading-tight truncate">
                          {profile.name}
                        </span>
                        <span className="text-[10px] text-[var(--text-muted)] block leading-tight truncate">
                          {profile.title}
                        </span>
                      </div>
                    </div>

                    <span className="text-[10px] px-2 py-0.5 rounded bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)] font-semibold shrink-0">
                      {profile.role}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Footer */}
          <div className="pt-2 border-t border-[var(--border-subtle)] flex flex-col sm:flex-row items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
            <span className="inline-flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-tealbrand-600" aria-hidden="true" />
              Encrypted JWT Bearer Session
            </span>
            <Link to="/" className="text-tealbrand-600 hover:underline font-medium">
              Back to MediVora Home
            </Link>
          </div>
        </div>
      </div>
    </main>
  );
};
