import { createContext, useContext, type ReactNode } from 'react';

export interface ShellContextValue {
  openMobileSidebar: () => void;
  online: boolean;
  mobileHeaderActions: ReactNode | null;
  setMobileHeaderActions: (actions: ReactNode | null) => void;
}

export const ShellContext = createContext<ShellContextValue>({
  openMobileSidebar: () => {},
  online: true,
  mobileHeaderActions: null,
  setMobileHeaderActions: () => {},
});

export function useShell(): ShellContextValue {
  return useContext(ShellContext);
}
