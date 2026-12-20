import { ChevronDown } from 'lucide-react';
import type { ToolEvent } from '../lib/types';

const TOOL_LABELS: Record<string, string> = {
  search_cohorts: 'Search cohorts',
  get_cohort: 'Cohort details',
  create_cohort: 'Create cohort',
  update_cohort: 'Update cohort',
  change_cohort_status: 'Change cohort status',
  delete_cohort: 'Delete cohort',
  run_allocation: 'Run allocation',
  explain_allocation: 'Score breakdown',
  reallocate_cohort: 'Reallocate cohort',
  override_trainer: 'Override trainer',
  search_trainers: 'Search trainers',
  get_trainer_capacity: 'Trainer capacity',
  check_trainer_eligibility: 'Trainer eligibility',
  set_trainer_availability: 'Trainer availability',
  list_unprocessed_emails: 'Unprocessed emails',
  check_duplicate_cohort: 'Duplicate check',
  send_simulated_email: 'Send email',
  get_unread_count: 'Unread count',
  list_notifications: 'List notifications',
  mark_notifications_read: 'Mark read',
  get_dashboard_summary: 'Summary',
  get_allocation_summary: 'Allocation summary',
};

export function ToolActivity({ events }: { events: ToolEvent[] }) {
  if (!events || events.length === 0) return null;

  const hasRunning = events.some((e) => e.status === 'running');

  return (
    <details
      style={{
        fontSize: 'var(--text-sm)',
        color: 'var(--ink-secondary)',
      }}
    >
      <summary
        style={{
          cursor: 'pointer',
          display: 'inline-flex',
          alignItems: 'center',
          gap: 'var(--space-1)',
          minHeight: 'var(--touch-min)',
          userSelect: 'none',
          color: 'var(--ink-muted)',
        }}
      >
        <ChevronDown size={15} strokeWidth={1.75} aria-hidden="true" />
        <span>
          {hasRunning
            ? 'Running...'
            : `Completed ${events.length} operation${events.length > 1 ? 's' : ''}`}
        </span>
      </summary>
      <ul
        style={{
          margin: 'var(--space-1) 0 0',
          padding: 'var(--space-2) var(--space-3)',
          listStyle: 'none',
          background: 'var(--bg-subtle)',
          border: '1px solid var(--border-subtle)',
          borderRadius: 'var(--radius-sm)',
          display: 'flex',
          flexDirection: 'column',
          gap: 'var(--space-1)',
        }}
      >
        {events.map((ev, i) => {
          const label = TOOL_LABELS[ev.tool] ?? ev.tool;
          const isRunning = ev.status === 'running';
          const isErr = ev.status === 'error' || ev.ok === false;
          return (
            <li
              key={`${ev.tool}-${i}`}
              style={{
                display: 'flex',
                alignItems: 'baseline',
                gap: 'var(--space-2)',
                flexWrap: 'wrap',
              }}
            >
              <span>{isRunning ? `${label}...` : label}</span>
              {ev.summary ? <span style={{ color: 'var(--ink-muted)' }}>{ev.summary}</span> : null}
              {ev.error && !ev.summary ? (
                <span style={{ color: 'var(--status-danger-fg)' }}>{ev.error}</span>
              ) : null}
              {isErr && !ev.error && !ev.summary ? (
                <span style={{ color: 'var(--status-danger-fg)' }}>Failed</span>
              ) : null}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
