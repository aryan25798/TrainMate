import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from '../components/AppShell';
import { SignInPage } from '../features/auth/SignInPage';
import { AuthProvider } from '../lib/auth';
import { useAuth } from '../lib/authContext';
import { ThemeProvider } from '../lib/theme';
import { hasPermission } from '../lib/types';

const ChatWorkspace = lazy(() => import('../features/chat/ChatWorkspace'));
const CohortsPage = lazy(() => import('../features/cohorts/CohortsPage'));
const CohortDetailPage = lazy(() => import('../features/cohorts/CohortDetailPage'));
const TrainersPage = lazy(() => import('../features/trainers/TrainersPage'));
const TrainerDetailPage = lazy(() => import('../features/trainers/TrainerDetailPage'));
const CoachInboxPage = lazy(() => import('../features/inbox/CoachInboxPage'));
const AdminComposePage = lazy(() => import('../features/admin/AdminComposePage'));
const NotificationsPage = lazy(() => import('../features/notifications/NotificationsPage'));
const UsersPage = lazy(() => import('../features/admin/UsersPage'));
const AuditLogPage = lazy(() => import('../features/admin/AuditLogPage'));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 10_000,
    },
  },
});

function AuthenticatedRoutes() {
  const { user, bootstrapping } = useAuth();

  if (bootstrapping) {
    return (
      <div style={{ padding: '2rem', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
        Loading workspace...
      </div>
    );
  }

  if (!user) {
    return <SignInPage />;
  }

  return (
    <AppShell>
      <Suspense
        fallback={
          <div
            style={{ padding: '1.5rem', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}
          >
            Loading view...
          </div>
        }
      >
        <Routes>
          <Route path="/" element={<ChatWorkspace />} />
          <Route path="/chat" element={<ChatWorkspace />} />
          <Route path="/chat/:threadId" element={<ChatWorkspace />} />
          <Route path="/cohorts" element={<CohortsPage />} />
          <Route path="/cohorts/:cohortId" element={<CohortDetailPage />} />
          <Route path="/trainers" element={<TrainersPage />} />
          <Route path="/trainers/:trainerId" element={<TrainerDetailPage />} />
          <Route
            path="/inbox"
            element={
              hasPermission(user, 'email:sync') ? <CoachInboxPage /> : <Navigate to="/" replace />
            }
          />
          <Route
            path="/compose-email"
            element={
              hasPermission(user, 'email:send_simulated') ? (
                <AdminComposePage />
              ) : (
                <Navigate to="/" replace />
              )
            }
          />
          <Route
            path="/users"
            element={hasPermission(user, 'user:read') ? <UsersPage /> : <Navigate to="/" replace />}
          />
          <Route
            path="/audit"
            element={
              hasPermission(user, 'audit:read') ? <AuditLogPage /> : <Navigate to="/" replace />
            }
          />
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </AppShell>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <AuthenticatedRoutes />
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
