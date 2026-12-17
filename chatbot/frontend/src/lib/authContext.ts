import { createContext, useContext } from 'react';
import type { Role, UserProfile } from './types';

export interface AuthContextValue {
  user: UserProfile | null;
  bootstrapping: boolean;
  sessionExpired: boolean;
  login: (identifier: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  switchRole: (role: Role) => Promise<void>;
  dismissExpired: () => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
