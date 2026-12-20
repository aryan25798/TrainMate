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
            display: 'flex',
            flexDirection: 'column',
            gap: 'var(--space-2)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              justifyContent: 'space-between',
              gap: 'var(--space-2)',
              flexWrap: 'wrap',
            }}
          >
            <div style={{ minWidth: 0 }}>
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
              <div
                className="num"
                style={{
                  fontSize: 'var(--text-sm)',
                  color: 'var(--ink-secondary)',
                  marginTop: '2px',
                }}
              >
                {c.required_skill} · {c.trainee_count} trainees · {c.start_date} – {c.end_date}
              </div>
            </div>
            <StatusBadge status={c.status} />
          </div>

          {c.assigned_trainer_name || c.allocation_score != null ? (
            <div
              className="num"
              style={{
                fontSize: 'var(--text-sm)',
                color: 'var(--ink-primary)',
                paddingTop: 'var(--space-2)',
                borderTop: '1px solid var(--border-subtle)',
              }}
            >
              {c.assigned_trainer_name ?? 'Trainer'}
              {c.allocation_score != null ? ` · ${Math.round(c.allocation_score)}/100` : ''}
            </div>
          ) : null}

          <div>
            {onInspectAllocation ? (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={onInspectAllocation}
                style={{
                  padding: '0 var(--space-2)',
                  marginLeft: 'calc(var(--space-2) * -1)',
                  color: 'var(--brand)',
                }}
              >
                Allocation details
              </button>
            ) : (
              <Link
                to={`/cohorts/${c.cohort_id}`}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  minHeight: 'var(--touch-min)',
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
