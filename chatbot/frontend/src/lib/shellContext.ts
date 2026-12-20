import { createContext, useContext } from 'react';

export interface ShellContextValue {
  openMobileSidebar: () => void;
  online: boolean;
}

export const ShellContext = createContext<ShellContextValue>({
  openMobileSidebar: () => {},
  online: true,
});

export function useShell(): ShellContextValue {
  return useContext(ShellContext);
}
