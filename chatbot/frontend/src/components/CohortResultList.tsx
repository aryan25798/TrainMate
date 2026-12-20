import { Link } from 'react-router-dom';
import type { CohortRecord } from '../lib/types';
import { StatusBadge } from './StatusBadge';

interface CohortResultListProps {
  cohorts: CohortRecord[];
  onInspectAllocation?: () => void;
}

export function CohortResultList({ cohorts, onInspectAllocation }: CohortResultListProps) {
  if (cohorts.length === 0) return null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
      {cohorts.map((c) => {
        const initials = (c.assigned_trainer_name ?? 'UN')
          .split(/\s+/)
          .slice(0, 2)
          .map((p) => p[0]?.toUpperCase() ?? '')
          .join('');
        return (
          <article
            key={c.cohort_id}
            className="card"
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-3)',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                justifyContent: 'space-between',
                gap: 'var(--space-2)',
              }}
            >
              <div style={{ minWidth: 0 }}>
                <Link
                  to={`/cohorts/${c.cohort_id}`}
                  className="mono"
                  style={{
                    fontWeight: 700,
                    fontSize: 'var(--text-sm)',
                    color: 'var(--ink-primary)',
                  }}
                >
                  {c.cohort_code}
                </Link>
                <div
                  className="num"
                  style={{
                    fontSize: 'var(--text-xs)',
                    color: 'var(--ink-secondary)',
                    marginTop: 2,
                  }}
                >
                  {c.required_skill} · {c.trainee_count} trainees · {c.start_date} – {c.end_date}
                </div>
              </div>
              <StatusBadge status={c.status} />
            </div>

            {c.assigned_trainer_name || c.allocation_score != null ? (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 'var(--space-2)',
                  padding: '8px 10px',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                }}
              >
                <span
                  aria-hidden="true"
                  style={{
                    width: '28px',
                    height: '28px',
                    borderRadius: '50%',
                    background: 'var(--brand-soft)',
                    color: 'var(--brand)',
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontSize: '11px',
                    fontWeight: 700,
                    flexShrink: 0,
                  }}
                >
                  {initials}
                </span>
                <div style={{ minWidth: 0, flex: '1 1 auto' }}>
                  <div
                    className="num"
                    style={{
                      fontSize: 'var(--text-xs)',
                      fontWeight: 600,
                      color: 'var(--ink-primary)',
                    }}
                  >
                    {c.assigned_trainer_name ?? 'Trainer Match'}
                    {c.allocation_score != null ? ` · ${Math.round(c.allocation_score)}/100` : ''}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                    {c.service_line} · {c.stream}
                  </div>
                </div>
              </div>
            ) : null}

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 'var(--space-2)',
                flexWrap: 'wrap',
              }}
            >
              {onInspectAllocation ? (
                <button
                  type="button"
                  onClick={onInspectAllocation}
                  style={{
                    border: 'none',
                    background: 'transparent',
                    padding: 0,
                    color: 'var(--brand)',
                    fontSize: 'var(--text-xs)',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  View allocation details
                </button>
              ) : (
                <Link
                  to={`/cohorts/${c.cohort_id}`}
                  style={{ fontSize: 'var(--text-xs)', fontWeight: 600 }}
                >
                  View cohort details
                </Link>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}
