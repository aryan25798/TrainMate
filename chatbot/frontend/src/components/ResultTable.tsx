import { useVirtualizer } from '@tanstack/react-virtual';
import { ExternalLink } from 'lucide-react';
import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchSnapshotRows } from '../lib/api';

interface ResultTableProps {
  entity: 'trainer' | 'cohort';
  totalCount: number;
  initialRows: Array<Record<string, unknown>>;
  nextCursor?: string | null;
  snapshotId?: string | null;
  filterSummary?: string | null;
  definitionUsed?: string | null;
}

function formatTotal(total: number): string {
  return total > 10_000 ? '10,000+' : total.toLocaleString();
}

export function ResultTable({
  entity,
  totalCount,
  initialRows,
  nextCursor,
  snapshotId,
  filterSummary,
  definitionUsed,
}: ResultTableProps) {
  const [rows, setRows] = useState<Array<Record<string, unknown>>>(initialRows);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [offset, setOffset] = useState(initialRows.length);
  const [hasMore, setHasMore] = useState(Boolean(nextCursor) || initialRows.length < totalCount);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const isVirtualized = rows.length > 30;
  const virtualizer = useVirtualizer({
    count: isVirtualized ? rows.length : 0,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 44,
    overscan: 6,
  });

  const handleLoadMore = async () => {
    if (!snapshotId || loadingMore || !hasMore) return;
    setLoadingMore(true);
    setError(null);
    try {
      const page = await fetchSnapshotRows(snapshotId, 25, offset);
      setRows((prev) => [...prev, ...page.rows]);
      setOffset((prev) => prev + page.rows.length);
      setHasMore(page.has_more);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load next page');
    } finally {
      setLoadingMore(false);
    }
  };

  const isTrainer = entity === 'trainer';

  const rowHref = (r: Record<string, unknown>): string => {
    const id = isTrainer ? r.trainer_id : r.cohort_id;
    return isTrainer ? `/trainers/${String(id)}` : `/cohorts/${String(id)}`;
  };

  const renderDesktopRow = (r: Record<string, unknown>, idx: number) => (
    <tr key={String(isTrainer ? r.trainer_id : r.cohort_id) + '-' + idx}>
      <td className="num" style={{ fontWeight: 600 }}>
        <Link to={rowHref(r)} style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
          <span>
            {isTrainer
              ? `#${String(r.trainer_id)}`
              : String(r.cohort_code ?? `#${String(r.cohort_id)}`)}
          </span>
          <ExternalLink size={11} strokeWidth={1.75} aria-hidden="true" />
        </Link>
      </td>
      <td>
        <span
          className="truncate"
          style={{ display: 'inline-block', maxWidth: '180px' }}
          title={String(isTrainer ? (r.name ?? '') : (r.required_skill ?? ''))}
        >
          {String(isTrainer ? (r.name ?? '—') : (r.required_skill ?? '—'))}
        </span>
      </td>
      <td>
        <span
          className="truncate"
          style={{ display: 'inline-block', maxWidth: '200px' }}
          title={String(isTrainer ? (r.email ?? '') : (r.location ?? ''))}
        >
          {String(isTrainer ? (r.email ?? '—') : (r.location ?? '—'))}
        </span>
      </td>
      <td className="num">
        {isTrainer
          ? `${String(r.current_workload ?? 0)}/${String(r.max_workload ?? 5)}`
          : String(r.status ?? '—')}
      </td>
      <td className="num">
        {isTrainer
          ? `${String(r.available_from ?? '—')} → ${String(r.available_till ?? '—')}`
          : String(r.assigned_trainer_name ?? 'Unassigned')}
      </td>
    </tr>
  );

  return (
    <section
      className="card result-table-wide"
      aria-label={`${isTrainer ? 'Trainers' : 'Cohorts'} result table`}
      style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: '8px' }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '8px',
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <strong className="num" style={{ fontSize: 'var(--text-xs)' }}>
            {formatTotal(totalCount)} {isTrainer ? 'trainer' : 'cohort'}
            {totalCount === 1 ? '' : 's'}
          </strong>
          {filterSummary ? (
            <span
              style={{
                fontSize: '11px',
                padding: '2px 8px',
                borderRadius: '999px',
                background: 'var(--bg-subtle)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--ink-secondary)',
              }}
            >
              {filterSummary}
            </span>
          ) : null}
          <span className="num" style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
            Showing {rows.length} of {formatTotal(totalCount)}
          </span>
        </div>
        {definitionUsed ? (
          <span style={{ fontSize: '11px', color: 'var(--ink-muted)' }} title={definitionUsed}>
            {definitionUsed.split(':')[0]}
          </span>
        ) : null}
      </div>

      {/* Desktop Sticky-Header Table */}
      <div
        ref={scrollRef}
        className="result-table-desktop"
        style={{ maxHeight: '420px', overflowY: 'auto', overflowX: 'auto' }}
      >
        <table className="data-table" style={{ fontSize: 'var(--text-xs)', width: '100%' }}>
          <thead style={{ position: 'sticky', top: 0, zIndex: 2, background: 'var(--bg-surface)' }}>
            {isTrainer ? (
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Email</th>
                <th>Workload</th>
                <th>Availability</th>
              </tr>
            ) : (
              <tr>
                <th>Code</th>
                <th>Skills</th>
                <th>Location</th>
                <th>Status</th>
                <th>Trainer</th>
              </tr>
            )}
          </thead>
          <tbody>
            {isVirtualized
              ? virtualizer.getVirtualItems().map((vItem) => {
                  const row = rows[vItem.index];
                  return row ? renderDesktopRow(row, vItem.index) : null;
                })
              : rows.map((r, idx) => renderDesktopRow(r, idx))}
          </tbody>
        </table>
      </div>

      {/* Mobile Stacked Cards (<640px) */}
      <div className="result-table-mobile">
        {rows.map((r, idx) => (
          <Link
            key={String(isTrainer ? r.trainer_id : r.cohort_id) + '-m-' + idx}
            to={rowHref(r)}
            className="result-mobile-card"
          >
            <div className="result-mobile-row">
              <span className="result-mobile-label">{isTrainer ? 'ID' : 'Code'}</span>
              <span className="num" style={{ fontWeight: 600 }}>
                {isTrainer
                  ? `#${String(r.trainer_id)}`
                  : String(r.cohort_code ?? `#${String(r.cohort_id)}`)}
              </span>
            </div>
            <div className="result-mobile-row">
              <span className="result-mobile-label">{isTrainer ? 'Name' : 'Skills'}</span>
              <span className="truncate">
                {String(isTrainer ? (r.name ?? '—') : (r.required_skill ?? '—'))}
              </span>
            </div>
            <div className="result-mobile-row">
              <span className="result-mobile-label">{isTrainer ? 'Email' : 'Location'}</span>
              <span
                className="truncate"
                title={String(isTrainer ? (r.email ?? '') : (r.location ?? ''))}
              >
                {String(isTrainer ? (r.email ?? '—') : (r.location ?? '—'))}
              </span>
            </div>
            <div className="result-mobile-row">
              <span className="result-mobile-label">{isTrainer ? 'Workload' : 'Status'}</span>
              <span className="num">
                {isTrainer
                  ? `${String(r.current_workload ?? 0)}/${String(r.max_workload ?? 5)}`
                  : String(r.status ?? '—')}
              </span>
            </div>
            <div className="result-mobile-row">
              <span className="result-mobile-label">{isTrainer ? 'Availability' : 'Trainer'}</span>
              <span className="num truncate">
                {isTrainer
                  ? `${String(r.available_from ?? '—')} → ${String(r.available_till ?? '—')}`
                  : String(r.assigned_trainer_name ?? 'Unassigned')}
              </span>
            </div>
          </Link>
        ))}
      </div>

      {error ? (
        <div role="alert" style={{ fontSize: 'var(--text-xs)', color: 'var(--status-danger-fg)' }}>
          {error}
        </div>
      ) : null}

      {hasMore && snapshotId ? (
        <div style={{ display: 'flex', justifyContent: 'center' }}>
          <button
            type="button"
            className="btn"
            disabled={loadingMore}
            style={{ minHeight: '36px', fontSize: 'var(--text-xs)' }}
            onClick={() => void handleLoadMore()}
          >
            {loadingMore ? 'Loading more...' : 'Load more'}
          </button>
        </div>
      ) : null}
    </section>
  );
}
