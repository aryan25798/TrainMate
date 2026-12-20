import { CheckCircle2, ChevronDown, Loader2, XCircle } from 'lucide-react';
import type { ToolEvent } from '../lib/types';

const TOOL_LABELS: Record<string, string> = {
  search_cohorts: 'Searching cohorts',
  get_cohort: 'Fetching cohort details',
  create_cohort: 'Creating cohort and running allocation',
  update_cohort: 'Updating cohort',
  change_cohort_status: 'Updating cohort status',
  delete_cohort: 'Preparing cohort deletion',
  run_allocation: 'Evaluating allocation',
  explain_allocation: 'Calculating 100-point score breakdown',
  reallocate_cohort: 'Reallocating trainer',
  override_trainer: 'Preparing trainer override',
  search_trainers: 'Searching trainers',
  get_trainer_capacity: 'Checking trainer workload capacity',
  check_trainer_eligibility: 'Checking trainer eligibility',
  set_trainer_availability: 'Preparing availability update',
  list_unprocessed_emails: 'Checking unprocessed Admin emails',
  check_duplicate_cohort: 'Checking duplicate cohorts',
  send_simulated_email: 'Sending Admin email',
  get_unread_count: 'Checking unread notifications',
  list_notifications: 'Retrieving notifications',
  mark_notifications_read: 'Marking notifications read',
  get_dashboard_summary: 'Fetching operational summary',
  get_allocation_summary: 'Fetching allocation summary',
};

export function ToolActivity({ events }: { events: ToolEvent[] }) {
  if (!events || events.length === 0) return null;

  const hasRunning = events.some((e) => e.status === 'running');

  return (
    <details
      style={{
        marginBottom: 'var(--space-2)',
        fontSize: 'var(--text-xs)',
        color: 'var(--ink-secondary)',
      }}
    >
      <summary
        style={{
          cursor: 'pointer',
          display: 'inline-flex',
          alignItems: 'center',
          gap: '6px',
          fontWeight: 500,
          userSelect: 'none',
        }}
      >
        <ChevronDown size={14} strokeWidth={1.75} aria-hidden="true" />
        <span>
          {hasRunning
            ? 'Running operations...'
            : `Completed ${events.length} operation${events.length > 1 ? 's' : ''}`}
        </span>
      </summary>
      <ul
        style={{
          margin: '6px 0 0',
          padding: '6px 10px',
          listStyle: 'none',
          background: 'var(--bg-subtle)',
          borderRadius: 'var(--radius-md)',
          display: 'flex',
          flexDirection: 'column',
          gap: '4px',
        }}
      >
        {events.map((ev, i) => {
          const label = TOOL_LABELS[ev.tool] ?? ev.tool;
          const isRunning = ev.status === 'running';
          const isErr = ev.status === 'error' || ev.ok === false;
          return (
            <li
              key={`${ev.tool}-${i}`}
              style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}
            >
              {isRunning ? (
                <Loader2 size={13} strokeWidth={1.75} aria-hidden="true" />
              ) : isErr ? (
                <XCircle
                  size={13}
                  strokeWidth={1.75}
                  style={{ color: 'var(--status-danger-fg)' }}
                  aria-hidden="true"
                />
              ) : (
                <CheckCircle2
                  size={13}
                  strokeWidth={1.75}
                  style={{ color: 'var(--status-success-fg)' }}
                  aria-hidden="true"
                />
              )}
              <span>{isRunning ? `${label}...` : label}</span>
              {ev.summary ? (
                <span style={{ color: 'var(--ink-muted)' }}>· {ev.summary}</span>
              ) : null}
              {ev.error && !ev.summary ? (
                <span style={{ color: 'var(--status-danger-fg)' }}>· {ev.error}</span>
              ) : null}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
