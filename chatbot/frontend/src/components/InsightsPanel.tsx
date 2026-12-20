import { useQuery } from '@tanstack/react-query';
import { PanelRightClose, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { fetchInsightsSummary, fetchNotifications } from '../lib/api';
import { useAuth } from '../lib/authContext';
import type { CardData, HITLRequest } from '../lib/types';
import { ConfirmationCard } from './ConfirmationCard';
import { ScoreBreakdownCard } from './ScoreBreakdownCard';

interface InsightsPanelProps {
  collapsed: boolean;
  sheetOpen: boolean;
  onToggleCollapse: () => void;
  onCloseSheet: () => void;
  activeBreakdownCard: CardData | null;
  activeHitl: HITLRequest | null;
  onConfirmHitl: (
    hitlId: string,
    threadId: string,
    decision: 'APPROVE' | 'REJECT',
  ) => Promise<void>;
  onQuickPrompt: (prompt: string) => void;
}

export function InsightsPanel({
  collapsed,
  sheetOpen,
  onToggleCollapse,
  onCloseSheet,
  activeBreakdownCard,
  activeHitl,
  onConfirmHitl,
  onQuickPrompt,
}: InsightsPanelProps) {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';
  const isCoach = user?.role === 'COACH';
  const isTrainer = user?.role === 'TRAINER';

  const summaryQuery = useQuery({
    queryKey: ['insights-summary', user?.user_id, user?.role],
    queryFn: ({ signal }) => fetchInsightsSummary(signal),
    enabled: Boolean(user) && (!collapsed || sheetOpen),
    staleTime: 30_000,
  });

  const notificationsQuery = useQuery({
    queryKey: ['insights-notifications', user?.user_id, user?.role],
    queryFn: ({ signal }) => fetchNotifications(false, { limit: 4, signal }),
    enabled: Boolean(user) && (!collapsed || sheetOpen),
    staleTime: 30_000,
  });

  const summary = summaryQuery.data;
  const totalCohorts = summary?.total_cohorts ?? 0;
  const pendingAllocations = summary?.pending_allocations ?? 0;
  const availableTrainers = summary?.active_trainers ?? 0;
  const totalTrainers = summary?.total_trainers ?? 0;
  const pendingEmails = summary?.pending_emails ?? 0;
  const totalEmails = summary?.total_emails ?? 0;
  const ownTrainer = summary?.trainer_profile ?? null;

  const recentNotifications = (notificationsQuery.data?.notifications ?? []).slice(0, 4);
  const cohortsTitle = isAdmin ? 'Cohorts' : isCoach ? 'My cohorts' : 'Assigned cohorts';

  return (
    <>
      {sheetOpen ? (
        <div className="context-backdrop" aria-hidden="true" onClick={onCloseSheet} />
      ) : null}

      <aside
        className={`context-panel ${collapsed ? 'collapsed' : ''} ${sheetOpen ? 'sheet-open' : ''}`}
        aria-label="Operations context"
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 'var(--space-2)',
            paddingBottom: 'var(--space-2)',
            borderBottom: '1px solid var(--border-subtle)',
          }}
        >
          <span style={{ fontSize: 'var(--text-base)', fontWeight: 'var(--weight-semibold)' }}>
            Details
          </span>

          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={() => {
              if (sheetOpen) onCloseSheet();
              else onToggleCollapse();
            }}
            aria-label={sheetOpen ? 'Close details panel' : 'Collapse details panel'}
          >
            {sheetOpen ? (
              <X size={18} strokeWidth={1.75} aria-hidden="true" />
            ) : (
              <PanelRightClose size={18} strokeWidth={1.75} aria-hidden="true" />
            )}
          </button>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
          <Link to="/cohorts" className="metric-row">
            <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
              {cohortsTitle}
            </span>
            <span
              className="num"
              style={{ fontSize: 'var(--text-base)', fontWeight: 'var(--weight-semibold)' }}
            >
              {summaryQuery.isLoading ? '—' : summaryQuery.isError ? 'Error' : totalCohorts}
            </span>
          </Link>

          {isAdmin ? (
            <Link to="/trainers" className="metric-row">
              <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                Available trainers
              </span>
              <span
                className="num"
                style={{ fontSize: 'var(--text-base)', fontWeight: 'var(--weight-semibold)' }}
              >
                {summaryQuery.isLoading
                  ? '—'
                  : summaryQuery.isError
                    ? 'Error'
                    : `${availableTrainers}/${totalTrainers}`}
              </span>
            </Link>
          ) : null}

          {isAdmin || isCoach ? (
            <button
              type="button"
              className="metric-row"
              onClick={() => {
                onCloseSheet();
                onQuickPrompt('Show unassigned cohorts');
              }}
            >
              <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                Unassigned cohorts
              </span>
              <span
                className="num"
                style={{ fontSize: 'var(--text-base)', fontWeight: 'var(--weight-semibold)' }}
              >
                {summaryQuery.isLoading ? '—' : summaryQuery.isError ? 'Error' : pendingAllocations}
              </span>
            </button>
          ) : null}

          {isCoach ? (
            <Link to="/inbox" className="metric-row">
              <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                Pending emails
              </span>
              <span
                className="num"
                style={{ fontSize: 'var(--text-base)', fontWeight: 'var(--weight-semibold)' }}
              >
                {summaryQuery.isLoading
                  ? '—'
                  : summaryQuery.isError
                    ? 'Error'
                    : `${pendingEmails}/${totalEmails}`}
              </span>
            </Link>
          ) : null}

          {isTrainer && ownTrainer ? (
            <Link to="/trainers" className="metric-row">
              <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                Workload
              </span>
              <span
                className="num"
                style={{ fontSize: 'var(--text-base)', fontWeight: 'var(--weight-semibold)' }}
              >
                {ownTrainer.current_workload}/{ownTrainer.max_workload}
              </span>
            </Link>
          ) : null}
        </div>

        {activeBreakdownCard?.breakdown ? (
          <ScoreBreakdownCard
            cohortCode={activeBreakdownCard.cohort_code}
            trainerName={activeBreakdownCard.trainer_name}
            breakdown={activeBreakdownCard.breakdown}
          />
        ) : null}

        {activeHitl ? <ConfirmationCard hitl={activeHitl} onDecide={onConfirmHitl} /> : null}

        <section
          aria-label="Recent notifications"
          style={{
            paddingTop: 'var(--space-3)',
            borderTop: '1px solid var(--border-subtle)',
            display: 'flex',
            flexDirection: 'column',
            gap: 'var(--space-2)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: 'var(--text-sm)', fontWeight: 'var(--weight-semibold)' }}>
              Recent activity
            </span>
            <Link to="/notifications" style={{ fontSize: 'var(--text-sm)' }}>
              View all
            </Link>
          </div>

          {notificationsQuery.isLoading ? (
            <div style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-muted)' }}>Loading...</div>
          ) : notificationsQuery.isError ? (
            <div style={{ fontSize: 'var(--text-sm)', color: 'var(--status-danger-fg)' }}>
              Unable to load activity.
            </div>
          ) : recentNotifications.length === 0 ? (
            <div style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-muted)' }}>
              No activity.
            </div>
          ) : (
            <ul
              style={{
                margin: 0,
                padding: 0,
                listStyle: 'none',
                display: 'flex',
                flexDirection: 'column',
                gap: 'var(--space-2)',
              }}
            >
              {recentNotifications.map((n) => (
                <li
                  key={n.notification_id}
                  style={{
                    fontSize: 'var(--text-sm)',
                    color: n.is_read ? 'var(--ink-secondary)' : 'var(--ink-primary)',
                    paddingBottom: 'var(--space-2)',
                    borderBottom: '1px solid var(--border-subtle)',
                  }}
                >
                  {n.message}
                </li>
              ))}
            </ul>
          )}
        </section>
      </aside>
    </>
  );
}
