import { useVirtualizer } from '@tanstack/react-virtual';
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight } from 'lucide-react';
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchSnapshotRows } from '../lib/api';
import { StatusBadge } from './StatusBadge';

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

function formatDate(raw: unknown): string {
  if (!raw) return '—';
  const s = String(raw).trim();
  const d = new Date(s.length === 10 ? `${s}T00:00:00` : s);
  if (Number.isNaN(d.getTime())) return s || '—';
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(d);
}

function dash(raw: unknown): string {
  if (raw === null || raw === undefined) return '—';
  const s = String(raw).trim();
  return s || '—';
}

export function ResultTable({
  entity,
  totalCount,
  initialRows,
  nextCursor,
  snapshotId,
  filterSummary,
}: ResultTableProps) {
  const [rows, setRows] = useState<Array<Record<string, unknown>>>(initialRows);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [offset, setOffset] = useState(initialRows.length);
  const [hasMore, setHasMore] = useState(Boolean(nextCursor) || initialRows.length < totalCount);
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setRows(initialRows);
    setOffset(initialRows.length);
    setHasMore(Boolean(nextCursor) || initialRows.length < totalCount);
    setError(null);
  }, [initialRows, nextCursor, totalCount]);

  const isTrainer = entity === 'trainer';

  const sortedRows = useMemo(() => {
    if (!sortKey) return rows;
    return [...rows].sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      if (typeof av === 'number' && typeof bv === 'number') {
        return sortDir === 'asc' ? av - bv : bv - av;
      }
      const cmp = String(av).localeCompare(String(bv), undefined, { numeric: true });
      return sortDir === 'asc' ? cmp : -cmp;
    });
  }, [rows, sortKey, sortDir]);

  const isVirtualized = sortedRows.length > 30;
  const virtualizer = useVirtualizer({
    count: isVirtualized ? sortedRows.length : 0,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 44,
    overscan: 6,
  });

  const handleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
  };

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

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

  const rowId = (r: Record<string, unknown>, idx: number): string =>
    String(isTrainer ? (r.trainer_id ?? idx) : (r.cohort_id ?? idx));

  const rowHref = (r: Record<string, unknown>): string => {
    const id = isTrainer ? r.trainer_id : r.cohort_id;
    return isTrainer ? `/trainers/${String(id)}` : `/cohorts/${String(id)}`;
  };

  const SortHeader = ({
    label,
    columnKey,
    align = 'left',
  }: {
    label: string;
    columnKey: string;
    align?: 'left' | 'right';
  }) => {
    const active = sortKey === columnKey;
    return (
      <th style={{ textAlign: align, whiteSpace: 'nowrap' }}>
        <button
          type="button"
          onClick={() => handleSort(columnKey)}
          style={{
            background: 'none',
            border: 'none',
            padding: 0,
            margin: 0,
            font: 'inherit',
            color: active ? 'var(--ink-primary)' : 'inherit',
            fontWeight: 600,
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '4px',
          }}
        >
          <span>{label}</span>
          {active ? (
            sortDir === 'asc' ? (
              <ArrowUp size={11} strokeWidth={2} aria-hidden="true" />
            ) : (
              <ArrowDown size={11} strokeWidth={2} aria-hidden="true" />
            )
          ) : null}
        </button>
      </th>
    );
  };

  const filterChips = useMemo(() => {
    if (!filterSummary) return [];
    const cleaned = filterSummary.replace(/^(cohorts|trainers)\s+matching\s+/i, '');
    return cleaned
      .split(',')
      .map((c) => c.trim())
      .filter(Boolean);
  }, [filterSummary]);

  const renderDesktopRow = (r: Record<string, unknown>, idx: number) => {
    const id = rowId(r, idx);
    const expanded = Boolean(expandedIds[id]);
    const trainerCapStatus =
      Number(r.current_workload ?? 0) >= Number(r.max_workload ?? 5) ? 'AT_CAPACITY' : 'AVAILABLE';

    return (
      <Fragment key={id}>
        <tr>
          <td style={{ whiteSpace: 'nowrap', fontWeight: 600 }}>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
              <button
                type="button"
                aria-expanded={expanded}
                aria-label={expanded ? 'Collapse row details' : 'Expand row details'}
                onClick={() => toggleExpand(id)}
                style={{
                  background: 'none',
                  border: 'none',
                  padding: '2px',
                  cursor: 'pointer',
                  color: 'var(--ink-muted)',
                  display: 'inline-flex',
                }}
              >
                {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              </button>
              <Link to={rowHref(r)}>{isTrainer ? dash(r.name) : dash(r.cohort_code)}</Link>
            </div>
          </td>
          {isTrainer ? (
            <>
              <td>
                <span
                  className="truncate"
                  style={{ display: 'inline-block', maxWidth: '180px' }}
                  title={String(r.email ?? '')}
                >
                  {dash(r.email)}
                </span>
              </td>
              <td>
                <span
                  className="truncate"
                  style={{ display: 'inline-block', maxWidth: '170px' }}
                  title={String(r.skill_set ?? '')}
                >
                  {dash(r.skill_set)}
                </span>
              </td>
              <td>
                <StatusBadge status={trainerCapStatus} />
              </td>
              <td className="num" style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                {`${Number(r.current_workload ?? 0)}/${Number(r.max_workload ?? 5)}`}
              </td>
              <td className="num" style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                {formatDate(r.available_till)}
              </td>
            </>
          ) : (
            <>
              <td>
                <span
                  className="truncate"
                  style={{ display: 'inline-block', maxWidth: '160px' }}
                  title={String(r.stream ?? '')}
                >
                  {dash(r.stream)}
                </span>
              </td>
              <td>
                <StatusBadge status={String(r.status ?? 'UNASSIGNED')} />
              </td>
              <td>{dash(r.coach_name)}</td>
              <td>{dash(r.assigned_trainer_name)}</td>
              <td className="num" style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                {formatDate(r.start_date)}
              </td>
              <td className="num" style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                {r.trainee_count !== null && r.trainee_count !== undefined
                  ? Number(r.trainee_count).toLocaleString()
                  : '—'}
              </td>
            </>
          )}
        </tr>
        {expanded ? (
          <tr>
            <td
              colSpan={isTrainer ? 6 : 7}
              style={{
                background: 'var(--bg-subtle)',
                padding: '8px 14px',
                fontSize: 'var(--text-xs)',
                color: 'var(--ink-secondary)',
              }}
            >
              {isTrainer ? (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px' }}>
                  <span>
                    <strong>Experience:</strong> {dash(r.experience_years)} yrs
                  </span>
                  <span>
                    <strong>Available from:</strong> {formatDate(r.available_from)}
                  </span>
                  <span>
                    <strong>Available until:</strong> {formatDate(r.available_till)}
                  </span>
                </div>
              ) : (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px' }}>
                  <span>
                    <strong>Service line:</strong> {dash(r.service_line)}
                  </span>
                  <span>
                    <strong>Required skill:</strong> {dash(r.required_skill)}
                  </span>
                  <span>
                    <strong>Location:</strong> {dash(r.location)}
                  </span>
                  <span>
                    <strong>End date:</strong> {formatDate(r.end_date)}
                  </span>
                </div>
              )}
            </td>
          </tr>
        ) : null}
      </Fragment>
    );
  };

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
          {filterChips.map((chip) => (
            <span
              key={chip}
              style={{
                fontSize: '11px',
                padding: '2px 8px',
                borderRadius: '999px',
                background: 'var(--bg-subtle)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--ink-secondary)',
              }}
            >
              {chip}
            </span>
          ))}
        </div>
        {rows.length > 0 ? (
          <span className="num" style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
            Showing {rows.length} of {formatTotal(totalCount)}
          </span>
        ) : null}
      </div>

      {rows.length === 0 ? (
        <div
          style={{
            padding: '16px 12px',
            textAlign: 'center',
            fontSize: 'var(--text-xs)',
            color: 'var(--ink-secondary)',
            background: 'var(--bg-subtle)',
            borderRadius: 'var(--radius-md)',
          }}
        >
          No {isTrainer ? 'trainers' : 'cohorts'} match{' '}
          {filterSummary ? <strong>{filterSummary}</strong> : 'your filter'}.
        </div>
      ) : (
        <>
          {/* Desktop Sticky-Header Table */}
          <div
            ref={scrollRef}
            className="result-table-desktop"
            style={{ maxHeight: '420px', overflowY: 'auto', overflowX: 'auto' }}
          >
            <table className="data-table" style={{ fontSize: 'var(--text-xs)', width: '100%' }}>
              <thead
                style={{ position: 'sticky', top: 0, zIndex: 2, background: 'var(--bg-surface)' }}
              >
                {isTrainer ? (
                  <tr>
                    <SortHeader label="Trainer" columnKey="name" />
                    <SortHeader label="Email" columnKey="email" />
                    <SortHeader label="Skills" columnKey="skill_set" />
                    <SortHeader label="Status" columnKey="current_workload" />
                    <SortHeader label="Workload" columnKey="current_workload" align="right" />
                    <SortHeader label="Available until" columnKey="available_till" align="right" />
                  </tr>
                ) : (
                  <tr>
                    <SortHeader label="Cohort" columnKey="cohort_code" />
                    <SortHeader label="Stream" columnKey="stream" />
                    <SortHeader label="Status" columnKey="status" />
                    <SortHeader label="Coach" columnKey="coach_name" />
                    <SortHeader label="Trainer" columnKey="assigned_trainer_name" />
                    <SortHeader label="Start date" columnKey="start_date" align="right" />
                    <SortHeader label="Trainees" columnKey="trainee_count" align="right" />
                  </tr>
                )}
              </thead>
              <tbody>
                {isVirtualized
                  ? virtualizer.getVirtualItems().map((vItem) => {
                      const row = sortedRows[vItem.index];
                      return row ? renderDesktopRow(row, vItem.index) : null;
                    })
                  : sortedRows.map((r, idx) => renderDesktopRow(r, idx))}
              </tbody>
            </table>
          </div>

          {/* Mobile Stacked Cards (<640px) */}
          <div className="result-table-mobile">
            {sortedRows.map((r, idx) => (
              <Link key={`${rowId(r, idx)}-m`} to={rowHref(r)} className="result-mobile-card">
                <div className="result-mobile-row">
                  <span className="result-mobile-label">{isTrainer ? 'Trainer' : 'Cohort'}</span>
                  <span style={{ fontWeight: 600 }}>
                    {isTrainer ? dash(r.name) : dash(r.cohort_code)}
                  </span>
                </div>
                <div className="result-mobile-row">
                  <span className="result-mobile-label">{isTrainer ? 'Email' : 'Stream'}</span>
                  <span className="truncate">{isTrainer ? dash(r.email) : dash(r.stream)}</span>
                </div>
                <div className="result-mobile-row">
                  <span className="result-mobile-label">Status</span>
                  <StatusBadge
                    status={
                      isTrainer
                        ? Number(r.current_workload ?? 0) >= Number(r.max_workload ?? 5)
                          ? 'AT_CAPACITY'
                          : 'AVAILABLE'
                        : String(r.status ?? 'UNASSIGNED')
                    }
                  />
                </div>
                <div className="result-mobile-row">
                  <span className="result-mobile-label">{isTrainer ? 'Workload' : 'Coach'}</span>
                  <span className={isTrainer ? 'num' : 'truncate'}>
                    {isTrainer
                      ? `${Number(r.current_workload ?? 0)}/${Number(r.max_workload ?? 5)}`
                      : dash(r.coach_name)}
                  </span>
                </div>
                <div className="result-mobile-row">
                  <span className="result-mobile-label">
                    {isTrainer ? 'Available until' : 'Trainer'}
                  </span>
                  <span className={isTrainer ? 'num' : 'truncate'}>
                    {isTrainer ? formatDate(r.available_till) : dash(r.assigned_trainer_name)}
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </>
      )}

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
