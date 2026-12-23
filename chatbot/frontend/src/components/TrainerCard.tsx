import { Link } from 'react-router-dom';
import type { TrainerRecord } from '../lib/types';
import { StatusBadge } from './StatusBadge';

interface TrainerCardProps {
  trainer: TrainerRecord;
}

function formatDate(raw?: string | null): string {
  if (!raw) return '—';
  const s = raw.trim();
  const d = new Date(s.length === 10 ? `${s}T00:00:00` : s);
  if (Number.isNaN(d.getTime())) return s || '—';
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(d);
}

function dash(raw?: string | null): string {
  if (!raw) return '—';
  const s = raw.trim();
  return s || '—';
}

export function TrainerCard({ trainer }: TrainerCardProps) {
  const isAtCap = trainer.current_workload >= trainer.max_workload;
  const status = isAtCap ? 'AT_CAPACITY' : 'AVAILABLE';

  return (
    <article className="card" aria-label={`Trainer ${trainer.name}`}>
      <div
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          justifyContent: 'space-between',
          gap: 'var(--space-2)',
          flexWrap: 'wrap',
          marginBottom: 'var(--space-3)',
        }}
      >
        <div style={{ minWidth: 0 }}>
          <Link
            to={`/trainers/${trainer.trainer_id}`}
            style={{ fontWeight: 600, fontSize: 'var(--text-sm)' }}
          >
            {trainer.name}
          </Link>
          <div
            className="mono truncate"
            title={trainer.email}
            style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}
          >
            {dash(trainer.email)}
          </div>
        </div>
        <StatusBadge status={status} />
      </div>

      <dl
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
          gap: 'var(--space-2) var(--space-4)',
          margin: 0,
          marginBottom: 'var(--space-3)',
          fontSize: 'var(--text-xs)',
        }}
      >
        <div>
          <dt style={{ color: 'var(--ink-secondary)', marginBottom: '2px' }}>Skills</dt>
          <dd style={{ margin: 0, color: 'var(--ink-primary)' }}>{dash(trainer.skill_set)}</dd>
        </div>
        <div>
          <dt style={{ color: 'var(--ink-secondary)', marginBottom: '2px' }}>Workload</dt>
          <dd className="num" style={{ margin: 0, color: 'var(--ink-primary)' }}>
            {trainer.current_workload}/{trainer.max_workload}
          </dd>
        </div>
        <div>
          <dt style={{ color: 'var(--ink-secondary)', marginBottom: '2px' }}>Experience</dt>
          <dd className="num" style={{ margin: 0, color: 'var(--ink-primary)' }}>
            {trainer.experience_years} yrs
          </dd>
        </div>
        <div>
          <dt style={{ color: 'var(--ink-secondary)', marginBottom: '2px' }}>Availability</dt>
          <dd className="num" style={{ margin: 0, color: 'var(--ink-primary)' }}>
            {formatDate(trainer.available_from)} to {formatDate(trainer.available_till)}
          </dd>
        </div>
      </dl>

      <div style={{ display: 'flex', justifyContent: 'flex-start' }}>
        <Link
          to={`/trainers/${trainer.trainer_id}`}
          className="btn btn-secondary"
          style={{ minHeight: '36px', fontSize: 'var(--text-xs)' }}
        >
          View details
        </Link>
      </div>
    </article>
  );
}
