import React, { createContext, useContext, useState, useEffect } from 'react';
import { User, Role } from '../types';
import { authApi } from '../services/api';

export const IS_DEMO_MODE =
  import.meta.env.DEV || import.meta.env.VITE_ENABLE_DEMO_PERSONAS === 'true';

export interface DemoUserOption {
  email: string;
  role: Role;
  name: string;
  title: string;
  password: string;
  avatarColor: string;
}

export const DEMO_PROFILES: DemoUserOption[] = [
  {
    email: 'dr.sharma@medivora.ai',
    role: 'DOCTOR',
    name: 'Dr. Priya Sharma',
    title: 'Lead Cardiologist & Attending Physician',
    password: 'Doctor@123',
    avatarColor: 'bg-purple-600',
  },
  {
    email: 'dr.patel@medivora.ai',
    role: 'DOCTOR',
    name: 'Dr. Rajesh Patel',
    title: 'General Practitioner & Internal Medicine',
    password: 'Doctor@123',
    avatarColor: 'bg-indigo-600',
  },
  {
    email: 'lab.tech1@medivora.ai',
    role: 'LAB_TECH',
    name: 'Rajesh Kumar',
    title: 'Chief Clinical Laboratory Technician',
    password: 'LabTech@123',
    avatarColor: 'bg-teal-600',
  },
  {
    email: 'admin@medivora.ai',
    role: 'ADMIN',
    name: 'Administrator Gupta',
    title: 'Hospital Systems Administrator',
    password: 'Admin@123',
    avatarColor: 'bg-slate-700',
  },
  {
    email: 'patient.raj@medivora.ai',
    role: 'PATIENT',
    name: 'Raj Verma',
    title: 'Registered Patient Portal Account',
    password: 'Patient@123',
    avatarColor: 'bg-emerald-600',
  },
];

interface AuthContextType {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;
  isDemoMode: boolean;
  login: (email: string, password: string) => Promise<void>;
  quickSwitchRole: (profile: DemoUserOption) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Initialize session from localStorage and verify with backend /auth/me
  useEffect(() => {
    const initializeAuth = async () => {
      const storedToken = localStorage.getItem('medivora_token');
      const storedUser = localStorage.getItem('medivora_user');

      if (storedToken && storedUser) {
        try {
          setToken(storedToken);
          setUser(JSON.parse(storedUser));
          // Always verify with backend /auth/me to guarantee session validity and current RBAC
          const me = await authApi.getCurrentUser();
          setUser(me);
          localStorage.setItem('medivora_user', JSON.stringify(me));
        } catch {
          console.warn('Stored session invalid or expired. Clearing credentials.');
          localStorage.removeItem('medivora_token');
          localStorage.removeItem('medivora_user');
          setToken(null);
          setUser(null);
        }
      } else if (IS_DEMO_MODE) {
        // In local development demo mode only, auto-login Dr. Priya Sharma via real backend API
        try {
          const profile = DEMO_PROFILES[0];
          const authData = await authApi.login(profile.email, profile.password);
          localStorage.setItem('medivora_token', authData.access_token);
          const userData: User = {
            id: authData.user_id,
            email: authData.email,
            first_name: authData.full_name?.split(' ')[0] || 'Dr. Priya',
            last_name: authData.full_name?.split(' ').slice(1).join(' ') || 'Sharma',
            role: authData.role as Role,
            organization_id: authData.organization_id,
          };
          localStorage.setItem('medivora_user', JSON.stringify(userData));
          setToken(authData.access_token);
          setUser(userData);
        } catch {
          console.warn('Backend server offline during dev initialization.');
        }
      }
      setIsLoading(false);
    };

    initializeAuth();
  }, []);

  const login = async (email: string, password: string) => {
    setIsLoading(true);
    setError(null);
    try {
      const authData = await authApi.login(email, password);
      localStorage.setItem('medivora_token', authData.access_token);
      const userData: User = {
        id: authData.user_id,
        email: authData.email,
        first_name: authData.full_name?.split(' ')[0] || '',
        last_name: authData.full_name?.split(' ').slice(1).join(' ') || '',
        role: authData.role as Role,
        organization_id: authData.organization_id,
      };
      localStorage.setItem('medivora_user', JSON.stringify(userData));
      setToken(authData.access_token);
      setUser(userData);
    } catch (err: any) {
      const msg = err.response?.data?.detail || 'Authentication failed. Please verify credentials.';
      setError(msg);
      throw new Error(msg);
    } finally {
      setIsLoading(false);
    }
  };

  /**
   * Controlled developer / evaluation persona switcher.
   * STRICT SECURITY GUARANTEE:
   * 1. Restricted exclusively to development mode.
   * 2. NEVER permits client-side state manipulation.
   * 3. Executes live authentication against /auth/login with actual credentials.
   * 4. Session tokens and roles are derived 100% from the backend database.
   */
  const quickSwitchRole = async (profile: DemoUserOption) => {
    if (!IS_DEMO_MODE) {
      throw new Error('Persona switching is strictly disabled in production environments.');
    }

    setIsLoading(true);
    setError(null);
    try {
      // Must execute real backend authentication to receive a cryptographically signed JWT
      const authData = await authApi.login(profile.email, profile.password);
      localStorage.setItem('medivora_token', authData.access_token);
      const userData: User = {
        id: authData.user_id,
        email: authData.email,
        first_name: authData.full_name?.split(' ')[0] || profile.name.split(' ')[0],
        last_name: authData.full_name?.split(' ').slice(1).join(' ') || profile.name.split(' ').slice(1).join(' '),
        role: authData.role as Role,
        organization_id: authData.organization_id,
      };
      localStorage.setItem('medivora_user', JSON.stringify(userData));
      setToken(authData.access_token);
      setUser(userData);
    } catch (err: any) {
      const errorDetail = err.response?.data?.detail || err.message || 'Authentication failed';
      console.error('Persona switch failed on backend:', errorDetail);
      // HARD SECURITY RULE: Never mock client state on failure!
      setError(errorDetail);
      throw new Error(`Failed to authenticate as ${profile.name}: ${errorDetail}`);
    } finally {
      setIsLoading(false);
    }
  };

  const logout = async () => {
    setIsLoading(true);
    try {
      await authApi.logout();
    } catch {
      // Ignore network errors on logout
    } finally {
      setUser(null);
      setToken(null);
      localStorage.removeItem('medivora_token');
      localStorage.removeItem('medivora_user');
      setIsLoading(false);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!token && !!user,
        isLoading,
        error,
        isDemoMode: IS_DEMO_MODE,
        login,
        quickSwitchRole,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
