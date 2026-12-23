import { useEffect, useState } from 'react';
import { AlertTriangle, Eye, ShieldAlert, X } from 'lucide-react';
import { fetchBulkJobStatus, fetchSnapshotRows } from '../lib/api';
import type { BulkJobStatus, HITLRequest, SnapshotRowsPage } from '../lib/types';
import { StatusBadge } from './StatusBadge';

interface ConfirmationCardProps {
  hitl: HITLRequest;
  onDecide: (
    hitlId: string,
    threadId: string,
    decision: 'APPROVE' | 'REJECT',
    opts?: {
      proceed_valid_only?: boolean;
      confirmed_mismatch?: boolean;
      apply_to_linked_record?: boolean;
    },
  ) => Promise<void>;
}

function formatRemaining(expiresAtIso: string): { label: string; expired: boolean } {
  const diffMs = new Date(expiresAtIso).getTime() - Date.now();
  if (Number.isNaN(diffMs) || diffMs <= 0) {
    return { label: 'Expired', expired: true };
  }
  const mins = Math.floor(diffMs / 60000);
  const secs = Math.floor((diffMs % 60000) / 1000);
  return { label: `${mins}m ${String(secs).padStart(2, '0')}s remaining`, expired: false };
}

export function ConfirmationCard({ hitl, onDecide }: ConfirmationCardProps) {
  const [submitting, setSubmitting] = useState<'APPROVE' | 'REJECT' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [remaining, setRemaining] = useState(() => formatRemaining(hitl.expires_at));
  const [showAllOpen, setShowAllOpen] = useState(false);
  const [allRows, setAllRows] = useState<SnapshotRowsPage | null>(null);
  const [allRowsLoading, setAllRowsLoading] = useState(false);
  const [jobStatus, setJobStatus] = useState<BulkJobStatus | null>(null);
  const [proceedValidOnly, setProceedValidOnly] = useState(false);
  const [confirmedMismatch, setConfirmedMismatch] = useState(false);
  const [applyToLinked, setApplyToLinked] = useState(false);

  const isZeroRow = hitl.total_count === 0;
  const isSuperseded = hitl.status === 'SUPERSEDED';
  const isFailed = hitl.status === 'FAILED';
  const isPending = (hitl.status === 'PENDING' && !remaining.expired) || isFailed;
  const hasInvalidRows = (hitl.invalid_count ?? 0) > 0;
  const needsMismatchClick = Boolean(hitl.requires_second_click) && !confirmedMismatch;
  const hasScopeNarrowing =
    typeof hitl.scope_total_count === 'number' &&
    typeof hitl.total_count === 'number' &&
    hitl.total_count < hitl.scope_total_count;

  useEffect(() => {
    if (hitl.status !== 'PENDING') return;
    const id = window.setInterval(() => {
      setRemaining(formatRemaining(hitl.expires_at));
    }, 1000);
    return () => window.clearInterval(id);
  }, [hitl.expires_at, hitl.status]);

  useEffect(() => {
    if (!hitl.bulk_job_id) return;
    let active = true;
    void fetchBulkJobStatus(hitl.bulk_job_id)
      .then((res) => {
        if (active) setJobStatus(res);
      })
      .catch(() => {
        // Ignore transient status fetch failure on mount
      });
    return () => {
      active = false;
    };
  }, [hitl.bulk_job_id, hitl.status]);

  const handleLoadAllRows = async (offset = 0) => {
    if (!hitl.snapshot_id) return;
    setShowAllOpen(true);
    setAllRowsLoading(true);
    try {
      const page = await fetchSnapshotRows(hitl.snapshot_id, 50, offset);
      setAllRows(page);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load snapshot rows');
    } finally {
      setAllRowsLoading(false);
    }
  };

  const handleClick = async (decision: 'APPROVE' | 'REJECT') => {
    setError(null);
    setSubmitting(decision);
    try {
      await onDecide(hitl.hitl_id, hitl.thread_id, decision, {
        proceed_valid_only: proceedValidOnly,
        confirmed_mismatch: confirmedMismatch,
        apply_to_linked_record: applyToLinked,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Confirmation failed');
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <section
      className="card"
      aria-label={`Confirmation required: ${hitl.action_name}`}
      style={{
        borderLeft: `3px solid ${
          hitl.destructive ? 'var(--status-danger-border)' : 'var(--brand)'
        }`,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-2)',
          flexWrap: 'wrap',
          marginBottom: 'var(--space-2)',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 'var(--space-2)',
            fontWeight: 700,
            fontSize: 'var(--text-sm)',
          }}
        >
          <ShieldAlert size={16} strokeWidth={1.75} aria-hidden="true" />
          <span>{hitl.action_name}</span>
        </div>
        <StatusBadge
          status={
            isSuperseded
              ? 'SUPERSEDED'
              : remaining.expired && hitl.status === 'PENDING'
                ? 'EXPIRED'
                : hitl.status
          }
        />
      </div>

      {hasScopeNarrowing ? (
        <div
          role="alert"
          style={{
            marginBottom: 'var(--space-2)',
            padding: 'var(--space-2) var(--space-3)',
            borderRadius: 'var(--radius-md)',
            background: 'var(--status-danger-bg)',
            border: '1px solid var(--status-danger-border)',
            color: 'var(--status-danger-fg)',
            fontSize: 'var(--text-xs)',
            fontWeight: 600,
          }}
        >
          Selection narrowed: <span className="num">{hitl.total_count}</span> selected out of{' '}
          <span className="num">{hitl.scope_total_count}</span> total in scope
          {hitl.filter_summary ? ` (${hitl.filter_summary})` : ''}.
        </div>
      ) : null}

      {hitl.requested_name && hitl.matched_name ? (
        <div
          style={{
            marginBottom: 'var(--space-2)',
            padding: '6px 10px',
            borderRadius: 'var(--radius-md)',
            background: hitl.requires_second_click ? 'var(--status-danger-bg)' : 'var(--bg-subtle)',
            border: `1px solid ${hitl.requires_second_click ? 'var(--status-danger-border)' : 'var(--border-subtle)'}`,
            fontSize: 'var(--text-xs)',
          }}
        >
          Requested: <strong>{hitl.requested_name}</strong> → Matched:{' '}
          <strong>{hitl.matched_name}</strong>
          {hitl.requires_second_click ? (
            <div style={{ marginTop: '6px' }}>
              <button
                type="button"
                className="btn"
                style={{ minHeight: '36px', fontSize: 'var(--text-xs)' }}
                onClick={() => setConfirmedMismatch(true)}
                disabled={confirmedMismatch}
              >
                {confirmedMismatch ? 'Record confirmed' : 'Confirm this record'}
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      {hasInvalidRows ? (
        <div
          style={{
            marginBottom: 'var(--space-2)',
            padding: 'var(--space-2) var(--space-3)',
            borderRadius: 'var(--radius-md)',
            background: 'var(--status-warn-bg)',
            border: '1px solid var(--status-warn-border)',
            color: 'var(--status-warn-fg)',
            fontSize: 'var(--text-xs)',
          }}
        >
          <div style={{ fontWeight: 600 }}>
            {hitl.valid_count ?? 0} valid · {hitl.invalid_count} invalid row(s)
          </div>
          {hitl.invalid_rows && hitl.invalid_rows.length > 0 ? (
            <ul
              style={{
                margin: '4px 0 6px',
                paddingLeft: '18px',
                maxHeight: '120px',
                overflowY: 'auto',
              }}
            >
              {hitl.invalid_rows.slice(0, 50).map((r, i) => (
                <li key={i}>
                  Row {r.row_number ?? (r.row_index ?? i) + 1}: {r.reason ?? 'Invalid'}
                </li>
              ))}
            </ul>
          ) : null}
          <label
            style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}
          >
            <input
              type="checkbox"
              checked={proceedValidOnly}
              onChange={(e) => setProceedValidOnly(e.target.checked)}
            />
            <span>Run valid rows only ({hitl.valid_count ?? 0} rows)</span>
          </label>
        </div>
      ) : null}

      {hitl.linked_user || hitl.linked_trainer ? (
        <div
          style={{
            marginBottom: 'var(--space-2)',
            padding: '6px 10px',
            borderRadius: 'var(--radius-md)',
            background: 'var(--bg-subtle)',
            border: '1px solid var(--border-subtle)',
            fontSize: 'var(--text-xs)',
          }}
        >
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={applyToLinked}
              onChange={(e) => setApplyToLinked(e.target.checked)}
            />
            <span>
              {hitl.linked_user
                ? `Also deactivate linked login account (${hitl.linked_user.email})`
                : `Also soft-delete linked trainer profile (#${hitl.linked_trainer?.trainer_id})`}
            </span>
          </label>
        </div>
      ) : null}

      {isFailed ? (
        <div
          role="alert"
          style={{
            marginBottom: 'var(--space-2)',
            padding: 'var(--space-2) var(--space-3)',
            borderRadius: 'var(--radius-md)',
            background: 'var(--status-danger-bg)',
            border: '1px solid var(--status-danger-border)',
            color: 'var(--status-danger-fg)',
            fontSize: 'var(--text-xs)',
          }}
        >
          <strong>Failed</strong>
          {hitl.reason_code ? ` (${hitl.reason_code})` : ''}
          {hitl.failed_step ? ` at ${hitl.failed_step}` : ''}:{' '}
          {hitl.error_message ?? 'Action failed. You can retry below.'}
        </div>
      ) : null}

      {hitl.total_count !== null && hitl.total_count !== undefined ? (
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: 'var(--space-2)',
            fontSize: 'var(--text-xs)',
            marginBottom: 'var(--space-2)',
          }}
        >
          <span className="num" style={{ fontWeight: 700 }}>
            {hitl.total_count} row{hitl.total_count === 1 ? '' : 's'} selected
          </span>
          {hitl.filter_summary ? (
            <span style={{ color: 'var(--ink-secondary)' }}>· {hitl.filter_summary}</span>
          ) : null}
          {hitl.batch_info ? (
            <span style={{ color: 'var(--brand)', fontWeight: 600 }}>· {hitl.batch_info}</span>
          ) : null}
        </div>
      ) : null}

      <p
        style={{
          margin: '0 0 var(--space-2)',
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-secondary)',
          lineHeight: 1.5,
        }}
      >
        {hitl.consequence_summary}
      </p>

      {hitl.warnings && hitl.warnings.length > 0 ? (
        <div
          role="note"
          aria-label="Override warnings"
          style={{
            marginBottom: 'var(--space-2)',
            padding: 'var(--space-2) var(--space-3)',
            borderRadius: 'var(--radius-md)',
            background: 'var(--status-warn-bg)',
            border: '1px solid var(--status-warn-border)',
            color: 'var(--status-warn-fg)',
            fontSize: 'var(--text-xs)',
            display: 'flex',
            flexDirection: 'column',
            gap: '4px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 600 }}>
            <AlertTriangle size={14} strokeWidth={2} aria-hidden="true" />
            <span>Warnings</span>
          </div>
          <ul style={{ margin: 0, paddingLeft: '18px' }}>
            {hitl.warnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {hitl.preview_rows && hitl.preview_rows.length > 0 ? (
        <div className="responsive-table-wrap" style={{ marginBottom: 'var(--space-2)' }}>
          <table className="data-table" style={{ fontSize: 'var(--text-xs)' }}>
            <thead>
              <tr>
                <th>Target</th>
                <th>Field</th>
                <th>Current</th>
                <th>New</th>
              </tr>
            </thead>
            <tbody>
              {hitl.preview_rows.slice(0, 20).map((row, idx) => (
                <tr key={`${row.target}-${row.field}-${idx}`}>
                  <td style={{ fontWeight: 600 }}>{row.target}</td>
                  <td className="mono">{row.field}</td>
                  <td className="mono">{row.old_value}</td>
                  <td className="mono" style={{ color: 'var(--brand)' }}>
                    {row.new_value}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {hitl.snapshot_id && (hitl.total_count ?? 0) > (hitl.preview_rows?.length ?? 0) ? (
        <button
          type="button"
          className="btn btn-ghost"
          style={{
            fontSize: 'var(--text-xs)',
            marginBottom: 'var(--space-2)',
            padding: '4px 8px',
          }}
          onClick={() => void handleLoadAllRows(0)}
        >
          <Eye size={13} strokeWidth={1.75} aria-hidden="true" />
          <span>View all {hitl.total_count} rows</span>
        </button>
      ) : null}

      {showAllOpen ? (
        <div
          role="dialog"
          aria-label="Snapshot rows"
          style={{
            marginBottom: 'var(--space-2)',
            padding: 'var(--space-2)',
            borderRadius: 'var(--radius-md)',
            border: '1px solid var(--border-subtle)',
            background: 'var(--bg-subtle)',
            maxHeight: '240px',
            overflowY: 'auto',
          }}
        >
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              marginBottom: '6px',
              fontSize: 'var(--text-xs)',
            }}
          >
            <strong>
              {allRows
                ? `${allRows.entity} snapshot (${allRows.offset + 1}–${Math.min(
                    allRows.offset + allRows.rows.length,
                    allRows.total_count,
                  )} of ${allRows.total_count})`
                : 'Loading rows...'}
            </strong>
            <button
              type="button"
              className="btn btn-ghost"
              aria-label="Close rows preview"
              style={{ minHeight: '24px', padding: '0 6px' }}
              onClick={() => setShowAllOpen(false)}
            >
              <X size={13} />
            </button>
          </div>
          {allRowsLoading ? (
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>Loading...</div>
          ) : allRows ? (
            <>
              <div
                className="mono"
                style={{ fontSize: '11px', display: 'flex', flexDirection: 'column', gap: '4px' }}
              >
                {allRows.rows.map((r, i) => (
                  <div key={i}>
                    #{String(r.trainer_id ?? r.cohort_id ?? i)}{' '}
                    {String(r.name ?? r.cohort_code ?? '')}
                  </div>
                ))}
              </div>
              <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                <button
                  type="button"
                  className="btn btn-ghost"
                  disabled={allRows.offset === 0}
                  onClick={() =>
                    void handleLoadAllRows(Math.max(0, allRows.offset - allRows.limit))
                  }
                >
                  Prev
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  disabled={!allRows.has_more}
                  onClick={() => void handleLoadAllRows(allRows.offset + allRows.limit)}
                >
                  Next
                </button>
              </div>
            </>
          ) : null}
        </div>
      ) : null}

      {jobStatus ? (
        <div
          style={{
            marginBottom: 'var(--space-2)',
            padding: 'var(--space-2)',
            borderRadius: 'var(--radius-md)',
            background: 'var(--bg-subtle)',
            fontSize: 'var(--text-xs)',
          }}
        >
          <div className="num" style={{ fontWeight: 600 }}>
            Job {jobStatus.status}: {jobStatus.processed_rows}/{jobStatus.total_rows} processed ·{' '}
            {jobStatus.succeeded_rows} succeeded · {jobStatus.failed_rows} failed ·{' '}
            {jobStatus.skipped_rows} skipped
          </div>
          {jobStatus.failed_items.length > 0 ? (
            <ul
              style={{ margin: '4px 0 0', paddingLeft: '18px', color: 'var(--status-danger-fg)' }}
            >
              {jobStatus.failed_items.slice(0, 10).map((f, idx) => (
                <li key={idx}>
                  #{f.entity_id ?? f.row_index}: {f.reason ?? 'Failed'}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 'var(--space-2)',
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-muted)',
          marginBottom: 'var(--space-3)',
        }}
      >
        <span className="mono">Targets: {hitl.target_ids.join(', ')}</span>
        {hitl.status === 'PENDING' ? <span className="num">{remaining.label}</span> : null}
      </div>

      {error ? (
        <div
          role="alert"
          style={{
            color: 'var(--status-danger-fg)',
            fontSize: 'var(--text-xs)',
            marginBottom: 'var(--space-2)',
          }}
        >
          {error}
        </div>
      ) : null}

      {isPending ? (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
            gap: 'var(--space-2)',
          }}
        >
          <button
            type="button"
            className="btn"
            style={{ minHeight: '44px' }}
            disabled={submitting !== null}
            onClick={() => handleClick('REJECT')}
          >
            {submitting === 'REJECT' ? 'Cancelling...' : 'Cancel'}
          </button>
          <button
            type="button"
            className={hitl.destructive ? 'btn btn-danger' : 'btn btn-primary'}
            style={{ fontWeight: 600, minHeight: '44px' }}
            disabled={
              submitting !== null ||
              isZeroRow ||
              needsMismatchClick ||
              (hasInvalidRows && !proceedValidOnly)
            }
            onClick={() => handleClick('APPROVE')}
          >
            {isZeroRow
              ? 'Nothing to run (0 rows)'
              : submitting === 'APPROVE'
                ? isFailed
                  ? 'Retrying...'
                  : 'Confirming...'
                : isFailed
                  ? 'Retry'
                  : 'Confirm'}
          </button>
        </div>
      ) : (
        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
          Recorded decision:{' '}
          <strong>
            {isSuperseded
              ? 'SUPERSEDED'
              : remaining.expired && hitl.status === 'PENDING'
                ? 'EXPIRED'
                : hitl.status}
          </strong>
        </div>
      )}
    </section>
  );
}
