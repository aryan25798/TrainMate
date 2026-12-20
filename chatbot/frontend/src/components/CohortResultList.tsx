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
      {cohorts.map((c) => (
        <article
          key={c.cohort_id}
          className="card"
          style={{
            padding: '10px 12px',
            display: 'flex',
            flexDirection: 'column',
            gap: '6px',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-2)',
              flexWrap: 'wrap',
            }}
          >
            <Link
              to={`/cohorts/${c.cohort_id}`}
              className="mono"
              style={{
                fontWeight: 'var(--weight-semibold)',
                fontSize: 'var(--text-sm)',
                color: 'var(--ink-primary)',
              }}
            >
              {c.cohort_code}
            </Link>
            <StatusBadge status={c.status} />
          </div>

          <div
            className="num"
            style={{
              fontSize: 'var(--text-sm)',
              color: 'var(--ink-secondary)',
            }}
          >
            {c.required_skill} · {c.trainee_count} trainees · {c.start_date} – {c.end_date}
          </div>

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-2)',
              flexWrap: 'wrap',
              paddingTop: '4px',
              borderTop: '1px solid var(--border-subtle)',
            }}
          >
            <span
              className="num"
              style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-primary)' }}
            >
              {c.assigned_trainer_name || c.allocation_score != null
                ? `${c.assigned_trainer_name ?? 'Trainer'}${
                    c.allocation_score != null ? ` · ${Math.round(c.allocation_score)}/100` : ''
                  }`
                : 'Unassigned'}
            </span>
            {onInspectAllocation ? (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={onInspectAllocation}
                style={{
                  minHeight: '36px',
                  padding: '0 var(--space-2)',
                  color: 'var(--brand)',
                  fontSize: 'var(--text-sm)',
                }}
              >
                Details
              </button>
            ) : (
              <Link
                to={`/cohorts/${c.cohort_id}`}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  minHeight: '36px',
                  fontSize: 'var(--text-sm)',
                }}
              >
                Details
              </Link>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}
