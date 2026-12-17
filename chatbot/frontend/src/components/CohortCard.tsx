import { Link } from 'react-router-dom';
import { Calendar, MapPin, Users } from 'lucide-react';
import type { CohortRecord } from '../lib/types';
import { StatusBadge } from './StatusBadge';

interface CohortCardProps {
  cohort: CohortRecord;
  onInspect?: (cohort: CohortRecord) => void;
}

export function CohortCard({ cohort, onInspect }: CohortCardProps) {
  return (
    <article className="card" aria-label={`Cohort ${cohort.cohort_code}`}>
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
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', minWidth: 0 }}>
          <Link
            to={`/cohorts/${cohort.cohort_id}`}
            className="mono truncate"
            title={cohort.cohort_code}
            style={{ fontWeight: 600, fontSize: 'var(--text-sm)' }}
          >
            {cohort.cohort_code}
          </Link>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
            {cohort.service_line} · {cohort.stream}
          </span>
        </div>
        <StatusBadge status={cohort.status} />
      </div>

      <div style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-2)', fontWeight: 500 }}>
        {cohort.required_skill}
      </div>

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 'var(--space-3)',
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-secondary)',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
          <Calendar size={13} strokeWidth={1.75} aria-hidden="true" />
          <span className="num">
            {cohort.start_date} to {cohort.end_date}
          </span>
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
          <MapPin size={13} strokeWidth={1.75} aria-hidden="true" />
          <span>{cohort.location}</span>
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
          <Users size={13} strokeWidth={1.75} aria-hidden="true" />
          <span className="num">{cohort.trainee_count} trainees</span>
        </span>
      </div>

      <div
        style={{
          marginTop: 'var(--space-3)',
          paddingTop: 'var(--space-2)',
          borderTop: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-2)',
          flexWrap: 'wrap',
          fontSize: 'var(--text-xs)',
        }}
      >
        <span>
          Trainer: <strong>{cohort.assigned_trainer_name ?? 'Unassigned'}</strong>
          {cohort.allocation_score != null ? (
            <span className="num" style={{ color: 'var(--ink-secondary)' }}>
              {' '}
              ({cohort.allocation_score.toFixed(2)}/100)
            </span>
          ) : null}
        </span>

        {onInspect ? (
          <button
            type="button"
            className="btn"
            style={{ minHeight: '36px', padding: '0 10px', fontSize: 'var(--text-xs)' }}
            onClick={() => onInspect(cohort)}
          >
            Inspect
          </button>
        ) : null}
      </div>
    </article>
  );
}
