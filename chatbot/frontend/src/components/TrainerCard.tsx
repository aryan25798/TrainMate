import { Link } from 'react-router-dom';
import { Briefcase, Calendar } from 'lucide-react';
import type { TrainerRecord } from '../lib/types';
import { StatusBadge } from './StatusBadge';

interface TrainerCardProps {
  trainer: TrainerRecord;
}

export function TrainerCard({ trainer }: TrainerCardProps) {
  const isAtCap = trainer.current_workload >= trainer.max_workload;
  const status = isAtCap ? 'AT_CAPACITY' : 'AVAILABLE';

  return (
    <article className="card" aria-label={`Trainer ${trainer.name}`}>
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
            {trainer.email}
          </div>
        </div>
        <StatusBadge status={status} />
      </div>

      <div style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-2)' }}>
        {trainer.skill_set}
      </div>

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 'var(--space-4)',
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-secondary)',
        }}
      >
        <span className="num" style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
          <Briefcase size={13} strokeWidth={1.75} aria-hidden="true" />
          Workload: {trainer.current_workload}/{trainer.max_workload} · {trainer.experience_years}{' '}
          yrs
        </span>
        <span className="num" style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
          <Calendar size={13} strokeWidth={1.75} aria-hidden="true" />
          {trainer.available_from} to {trainer.available_till}
        </span>
      </div>
    </article>
  );
}
