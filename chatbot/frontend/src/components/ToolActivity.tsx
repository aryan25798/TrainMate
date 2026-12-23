import { CheckCircle2, ChevronDown, Loader2, XCircle } from 'lucide-react';
import type { ToolEvent } from '../lib/types';

const TOOL_LABELS: Record<string, string> = {
  search_cohorts: 'Searched cohorts',
  get_cohort: 'Fetched cohort details',
  create_cohort: 'Created cohort',
  update_cohort: 'Updated cohort',
  change_cohort_status: 'Updated cohort status',
  delete_cohort: 'Prepared cohort soft delete',
  run_allocation: 'Ran allocation',
  explain_allocation: 'Calculated score breakdown',
  reallocate_cohort: 'Reallocated trainer',
  override_trainer: 'Prepared trainer override',
  search_trainers: 'Searched trainers',
  list_trainers: 'Listed trainers',
  get_trainer_capacity: 'Checked trainer capacity',
  check_trainer_eligibility: 'Checked trainer eligibility',
  set_trainer_availability: 'Prepared availability update',
  list_unprocessed_emails: 'Checked inbox emails',
  check_duplicate_cohort: 'Checked duplicate cohorts',
  send_simulated_email: 'Sent Admin email',
  get_unread_count: 'Checked unread notifications',
  list_notifications: 'Retrieved notifications',
  mark_notifications_read: 'Marked notifications read',
  get_dashboard_summary: 'Fetched summary',
  get_allocation_summary: 'Fetched allocation summary',
  select_records: 'Selected records',
  propose_bulk_change: 'Staged bulk change',
  stage_bulk_write: 'Staged bulk write',
  resolve_target: 'Matched target name',
  read_back: 'Verified stored records',
  delete_trainer: 'Prepared trainer soft delete',
  restore_trainer: 'Prepared trainer restore',
  delete_user: 'Prepared user soft delete',
  list_coaches: 'Loaded active coaches',
};

function stepSummaryText(ev: ToolEvent): string {
  if (ev.summary && ev.summary.trim()) return ev.summary.trim();
  const base = TOOL_LABELS[ev.tool] ?? ev.tool.replace(/_/g, ' ');
  return ev.status === 'running' ? `${base}...` : base;
}

export function ToolActivity({ events }: { events: ToolEvent[] }) {
  if (!events || events.length === 0) return null;

  const hasRunning = events.some((e) => e.status === 'running');
  const headerText = hasRunning
    ? events
        .filter((e) => e.status === 'running')
        .map((e) => stepSummaryText(e))
        .join(' · ')
    : events.map((e) => stepSummaryText(e)).join(' · ');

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
          maxWidth: '100%',
        }}
      >
        <ChevronDown size={14} strokeWidth={1.75} aria-hidden="true" />
        <span className="truncate">{headerText}</span>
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
