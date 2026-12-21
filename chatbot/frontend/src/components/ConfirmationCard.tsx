import { useEffect, useState } from 'react';
import { AlertTriangle, Eye, ShieldAlert, X } from 'lucide-react';
import { fetchBulkJobStatus, fetchSnapshotRows } from '../lib/api';
import type { BulkJobStatus, HITLRequest, SnapshotRowsPage } from '../lib/types';
import { StatusBadge } from './StatusBadge';

interface ConfirmationCardProps {
  hitl: HITLRequest;
  onDecide: (hitlId: string, threadId: string, decision: 'APPROVE' | 'REJECT') => Promise<void>;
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

  const isZeroRow = hitl.total_count === 0;
  const isPending = hitl.status === 'PENDING' && !remaining.expired;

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
      await onDecide(hitl.hitl_id, hitl.thread_id, decision);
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
          status={remaining.expired && hitl.status === 'PENDING' ? 'EXPIRED' : hitl.status}
        />
      </div>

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
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-2)' }}>
          <button
            type="button"
            className="btn"
            disabled={submitting !== null}
            onClick={() => handleClick('REJECT')}
          >
            {submitting === 'REJECT' ? 'Cancelling...' : 'Cancel'}
          </button>
          <button
            type="button"
            className={hitl.destructive ? 'btn btn-danger' : 'btn btn-primary'}
            style={{ fontWeight: 600 }}
            disabled={submitting !== null || isZeroRow}
            onClick={() => handleClick('APPROVE')}
          >
            {isZeroRow
              ? 'Nothing to run (0 rows)'
              : submitting === 'APPROVE'
                ? 'Confirming...'
                : 'Confirm'}
          </button>
        </div>
      ) : (
        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
          Recorded decision:{' '}
          <strong>
            {remaining.expired && hitl.status === 'PENDING' ? 'EXPIRED' : hitl.status}
          </strong>
        </div>
      )}
    </section>
  );
}
