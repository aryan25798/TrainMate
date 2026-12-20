import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  ArrowRight,
  Bell,
  Clock,
  Inbox,
  Layers,
  PanelRightClose,
  Users,
  X,
} from 'lucide-react';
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
    enabled: Boolean(user),
    staleTime: 30_000,
  });

  const notificationsQuery = useQuery({
    queryKey: ['insights-notifications', user?.user_id, user?.role],
    queryFn: ({ signal }) => fetchNotifications(false, { limit: 4, signal }),
    enabled: Boolean(user),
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

  const recentNotifications = (notificationsQuery.data?.notifications ?? []).slice(0, 3);
  const cohortsTitle = isAdmin ? 'Total Cohorts' : isCoach ? 'My Cohorts' : 'Assigned Cohorts';

  return (
    <>
      {sheetOpen ? (
        <div className="context-backdrop" aria-hidden="true" onClick={onCloseSheet} />
      ) : null}

      <aside
        className={`context-panel ${collapsed ? 'collapsed' : ''} ${sheetOpen ? 'sheet-open' : ''}`}
        aria-label="Quick insights and operations context"
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 'var(--space-2)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
            <Activity
              size={16}
              strokeWidth={1.75}
              style={{ color: 'var(--brand)' }}
              aria-hidden="true"
            />
            <span style={{ fontSize: 'var(--text-xs)', fontWeight: 700 }}>Quick Insights</span>
          </div>

          <button
            type="button"
            className="btn btn-ghost context-close-btn"
            style={{ width: '40px', minHeight: '40px', padding: 0 }}
            onClick={onCloseSheet}
            aria-label="Close insights panel"
          >
            <X size={17} strokeWidth={1.75} />
          </button>

          <button
            type="button"
            className="btn btn-ghost"
            style={{ width: '36px', minHeight: '36px', padding: 0 }}
            onClick={onToggleCollapse}
            title="Collapse insights panel"
            aria-label="Collapse insights panel"
          >
            <PanelRightClose size={16} strokeWidth={1.75} />
          </button>
        </div>

        {/* Role-Relevant Aggregated Live Metrics */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
          <Link
            to="/cohorts"
            className="liquid-glass-subtle"
            style={{
              padding: '12px 14px',
              borderRadius: 'var(--radius-lg)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-2)',
              textDecoration: 'none',
            }}
          >
            <div>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  fontSize: 'var(--text-xs)',
                  color: 'var(--ink-secondary)',
                }}
              >
                <Layers
                  size={14}
                  strokeWidth={1.75}
                  style={{ color: 'var(--brand)' }}
                  aria-hidden="true"
                />
                <span>{cohortsTitle}</span>
              </div>
              {summaryQuery.isLoading ? (
                <div
                  style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}
                >
                  Loading...
                </div>
              ) : summaryQuery.isError ? (
                <div
                  style={{
                    fontSize: 'var(--text-xs)',
                    color: 'var(--status-danger-fg)',
                    marginTop: 4,
                  }}
                >
                  Unable to load cohorts
                </div>
              ) : totalCohorts === 0 ? (
                <div
                  className="num"
                  style={{ fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--ink-muted)' }}
                >
                  0
                </div>
              ) : (
                <div
                  className="num"
                  style={{
                    fontSize: 'var(--text-lg)',
                    fontWeight: 700,
                    color: 'var(--ink-primary)',
                    marginTop: '2px',
                  }}
                >
                  {totalCohorts}
                </div>
              )}
            </div>
            <ArrowRight
              size={14}
              strokeWidth={1.75}
              style={{ color: 'var(--ink-muted)' }}
              aria-hidden="true"
            />
          </Link>

          {isAdmin ? (
            <Link
              to="/trainers"
              className="liquid-glass-subtle"
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-lg)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 'var(--space-2)',
                textDecoration: 'none',
              }}
            >
              <div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    fontSize: 'var(--text-xs)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  <Users
                    size={14}
                    strokeWidth={1.75}
                    style={{ color: 'var(--status-info-fg)' }}
                    aria-hidden="true"
                  />
                  <span>Active Trainers</span>
                </div>
                {summaryQuery.isLoading ? (
                  <div
                    style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}
                  >
                    Loading...
                  </div>
                ) : summaryQuery.isError ? (
                  <div
                    style={{
                      fontSize: 'var(--text-xs)',
                      color: 'var(--status-danger-fg)',
                      marginTop: 4,
                    }}
                  >
                    Unable to load trainers
                  </div>
                ) : totalTrainers === 0 ? (
                  <div
                    className="num"
                    style={{
                      fontSize: 'var(--text-sm)',
                      fontWeight: 600,
                      color: 'var(--ink-muted)',
                    }}
                  >
                    0
                  </div>
                ) : (
                  <div
                    className="num"
                    style={{
                      fontSize: 'var(--text-lg)',
                      fontWeight: 700,
                      color: 'var(--ink-primary)',
                      marginTop: '2px',
                    }}
                  >
                    {availableTrainers}
                    <span
                      style={{
                        fontSize: 'var(--text-xs)',
                        fontWeight: 500,
                        color: 'var(--ink-muted)',
                        marginLeft: '6px',
                      }}
                    >
                      / {totalTrainers}
                    </span>
                  </div>
                )}
              </div>
              <ArrowRight
                size={14}
                strokeWidth={1.75}
                style={{ color: 'var(--ink-muted)' }}
                aria-hidden="true"
              />
            </Link>
          ) : null}

          {isAdmin || isCoach ? (
            <button
              type="button"
              className="liquid-glass-subtle"
              onClick={() => {
                onCloseSheet();
                onQuickPrompt('Show unassigned cohorts');
              }}
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-lg)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 'var(--space-2)',
                width: '100%',
                textAlign: 'left',
                cursor: 'pointer',
              }}
            >
              <div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    fontSize: 'var(--text-xs)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  <Clock
                    size={14}
                    strokeWidth={1.75}
                    style={{ color: 'var(--status-warning-fg)' }}
                    aria-hidden="true"
                  />
                  <span>Pending Allocations</span>
                </div>
                {summaryQuery.isLoading ? (
                  <div
                    style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}
                  >
                    Loading...
                  </div>
                ) : summaryQuery.isError ? (
                  <div
                    style={{
                      fontSize: 'var(--text-xs)',
                      color: 'var(--status-danger-fg)',
                      marginTop: 4,
                    }}
                  >
                    Unable to load allocations
                  </div>
                ) : totalCohorts === 0 ? (
                  <div
                    className="num"
                    style={{
                      fontSize: 'var(--text-sm)',
                      fontWeight: 600,
                      color: 'var(--ink-muted)',
                    }}
                  >
                    0
                  </div>
                ) : (
                  <div
                    className="num"
                    style={{
                      fontSize: 'var(--text-lg)',
                      fontWeight: 700,
                      color: 'var(--ink-primary)',
                      marginTop: '2px',
                    }}
                  >
                    {pendingAllocations}
                  </div>
                )}
              </div>
              <ArrowRight
                size={14}
                strokeWidth={1.75}
                style={{ color: 'var(--ink-muted)' }}
                aria-hidden="true"
              />
            </button>
          ) : null}

          {isCoach ? (
            <Link
              to="/inbox"
              className="liquid-glass-subtle"
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-lg)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 'var(--space-2)',
                textDecoration: 'none',
              }}
            >
              <div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    fontSize: 'var(--text-xs)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  <Inbox
                    size={14}
                    strokeWidth={1.75}
                    style={{ color: 'var(--status-info-fg)' }}
                    aria-hidden="true"
                  />
                  <span>Coach Inbox</span>
                </div>
                {summaryQuery.isLoading ? (
                  <div
                    style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}
                  >
                    Loading...
                  </div>
                ) : summaryQuery.isError ? (
                  <div
                    style={{
                      fontSize: 'var(--text-xs)',
                      color: 'var(--status-danger-fg)',
                      marginTop: 4,
                    }}
                  >
                    Unable to load inbox
                  </div>
                ) : totalEmails === 0 ? (
                  <div
                    className="num"
                    style={{
                      fontSize: 'var(--text-sm)',
                      fontWeight: 600,
                      color: 'var(--ink-muted)',
                    }}
                  >
                    0
                  </div>
                ) : (
                  <div
                    className="num"
                    style={{
                      fontSize: 'var(--text-lg)',
                      fontWeight: 700,
                      color: 'var(--ink-primary)',
                      marginTop: '2px',
                    }}
                  >
                    {pendingEmails}
                    <span
                      style={{
                        fontSize: 'var(--text-xs)',
                        fontWeight: 500,
                        color: 'var(--ink-muted)',
                        marginLeft: '6px',
                      }}
                    >
                      pending · {totalEmails} total
                    </span>
                  </div>
                )}
              </div>
              <ArrowRight
                size={14}
                strokeWidth={1.75}
                style={{ color: 'var(--ink-muted)' }}
                aria-hidden="true"
              />
            </Link>
          ) : null}

          {isTrainer ? (
            <Link
              to="/trainers"
              className="liquid-glass-subtle"
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-lg)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 'var(--space-2)',
                textDecoration: 'none',
              }}
            >
              <div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    fontSize: 'var(--text-xs)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  <Users
                    size={14}
                    strokeWidth={1.75}
                    style={{ color: 'var(--status-info-fg)' }}
                    aria-hidden="true"
                  />
                  <span>My Workload</span>
                </div>
                {summaryQuery.isLoading ? (
                  <div
                    style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}
                  >
                    Loading...
                  </div>
                ) : summaryQuery.isError ? (
                  <div
                    style={{
                      fontSize: 'var(--text-xs)',
                      color: 'var(--status-danger-fg)',
                      marginTop: 4,
                    }}
                  >
                    Unable to load workload
                  </div>
                ) : !ownTrainer ? (
                  <div
                    style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}
                  >
                    —
                  </div>
                ) : (
                  <>
                    <div
                      className="num"
                      style={{
                        fontSize: 'var(--text-lg)',
                        fontWeight: 700,
                        color: 'var(--ink-primary)',
                        marginTop: '2px',
                      }}
                    >
                      {ownTrainer.current_workload} / {ownTrainer.max_workload}
                    </div>
                    <div className="num" style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
                      {ownTrainer.available_from} – {ownTrainer.available_till}
                    </div>
                  </>
                )}
              </div>
              <ArrowRight
                size={14}
                strokeWidth={1.75}
                style={{ color: 'var(--ink-muted)' }}
                aria-hidden="true"
              />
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
          className="card"
          style={{ padding: 'var(--space-3)' }}
          aria-label="Recent activity"
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-2)',
              marginBottom: 'var(--space-2)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Bell
                size={13}
                strokeWidth={1.75}
                style={{ color: 'var(--brand)' }}
                aria-hidden="true"
              />
              <span style={{ fontSize: 'var(--text-xs)', fontWeight: 700 }}>Recent Activity</span>
            </div>
            <Link
              to="/notifications"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '4px',
                fontSize: '12px',
                fontWeight: 600,
              }}
            >
              <span>View all</span>
              <ArrowRight size={12} strokeWidth={2} aria-hidden="true" />
            </Link>
          </div>

          {notificationsQuery.isLoading ? (
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              Loading activity...
            </div>
          ) : notificationsQuery.isError ? (
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--status-danger-fg)' }}>
              Unable to load recent activity.
            </div>
          ) : recentNotifications.length === 0 ? (
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              No recent activity
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {recentNotifications.map((n) => (
                <div
                  key={n.notification_id}
                  style={{
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: '8px',
                    paddingTop: '6px',
                    borderTop: '1px solid var(--border-subtle)',
                  }}
                >
                  <span
                    aria-hidden="true"
                    style={{
                      width: '6px',
                      height: '6px',
                      borderRadius: '50%',
                      marginTop: '6px',
                      flexShrink: 0,
                      background: n.is_read ? 'var(--ink-muted)' : 'var(--brand)',
                    }}
                  />
                  <div style={{ minWidth: 0, flex: '1 1 auto' }}>
                    <div
                      className="truncate"
                      style={{
                        fontSize: 'var(--text-xs)',
                        fontWeight: n.is_read ? 500 : 600,
                        color: 'var(--ink-primary)',
                      }}
                    >
                      {n.message}
                    </div>
                    <div className="num" style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
                      {new Date(n.created_date).toLocaleTimeString([], {
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </aside>
    </>
  );
}
