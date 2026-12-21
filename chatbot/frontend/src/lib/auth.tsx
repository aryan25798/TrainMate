import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import {
  loginRequest,
  logoutRequest,
  refreshSessionRequest,
  setSessionExpiredHandler,
  switchRoleRequest,
} from './api';
import { AuthContext } from './authContext';
import type { Role, UserProfile } from './types';

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<UserProfile | null>(null);
  const [bootstrapping, setBootstrapping] = useState(true);
  const [sessionExpired, setSessionExpired] = useState(false);

  useEffect(() => {
    let active = true;
    setSessionExpiredHandler(() => {
      if (active) setSessionExpired(true);
    });
    refreshSessionRequest()
      .then((session) => {
        if (active && session) setUser(session.user);
      })
      .finally(() => {
        if (active) setBootstrapping(false);
      });
    return () => {
      active = false;
      setSessionExpiredHandler(null);
    };
  }, []);

  const login = useCallback(async (identifier: string, password: string) => {
    const session = await loginRequest(identifier, password);
    setUser(session.user);
    setSessionExpired(false);
  }, []);

  const logout = useCallback(async () => {
    await logoutRequest();
    try {
      const keysToRemove: string[] = [];
      for (let i = 0; i < window.localStorage.length; i += 1) {
        const k = window.localStorage.key(i);
        if (k && k.startsWith('tm_draft_')) keysToRemove.push(k);
      }
      keysToRemove.forEach((k) => window.localStorage.removeItem(k));
    } catch {
      // Ignore storage errors in restricted contexts
    }
    queryClient.clear();
    setUser(null);
    setSessionExpired(false);
  }, [queryClient]);

  const switchRole = useCallback(async (role: Role) => {
    const session = await switchRoleRequest(role);
    setUser(session.user);
  }, []);

  const dismissExpired = useCallback(() => {
    setSessionExpired(false);
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{ user, bootstrapping, sessionExpired, login, logout, switchRole, dismissExpired }}
    >
      {children}
    </AuthContext.Provider>
  );
}
