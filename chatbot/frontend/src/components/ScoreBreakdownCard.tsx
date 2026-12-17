import type { ScoreBreakdown } from '../lib/types';

interface ScoreBreakdownCardProps {
  cohortCode?: string;
  trainerName?: string;
  breakdown: ScoreBreakdown;
}

export function ScoreBreakdownCard({
  cohortCode,
  trainerName,
  breakdown,
}: ScoreBreakdownCardProps) {
  const rows = [
    { label: 'Skill Match', value: breakdown.skill_score, max: 40 },
    { label: 'Availability', value: breakdown.availability_score, max: 20 },
    { label: 'Workload', value: breakdown.workload_score, max: 15 },
    { label: 'Experience', value: breakdown.experience_score, max: 15 },
    { label: 'Track Record', value: breakdown.previous_cohorts_score, max: 10 },
  ];

  return (
    <section className="card" aria-label="Allocation Breakdown">
      <div
        style={{
          display: 'flex',
          alignItems: 'baseline',
          justifyContent: 'space-between',
          gap: 'var(--space-3)',
          marginBottom: 'var(--space-3)',
        }}
      >
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 'var(--text-sm)', fontWeight: 700, color: 'var(--ink-primary)' }}>
            Allocation Breakdown
          </div>
          {trainerName || cohortCode ? (
            <div
              className="truncate"
              style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}
            >
              {trainerName ?? 'Trainer'} {cohortCode ? `· ${cohortCode}` : ''}
            </div>
          ) : null}
        </div>
        <div
          className="num"
          style={{
            fontSize: 'var(--text-base)',
            fontWeight: 700,
            color: 'var(--brand)',
            whiteSpace: 'nowrap',
          }}
        >
          {Math.round(breakdown.total_score)} / 100
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
        {rows.map((row) => {
          const pct = Math.max(0, Math.min(100, (row.value / row.max) * 100));
          return (
            <div key={row.label}>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  fontSize: 'var(--text-xs)',
                  marginBottom: '5px',
                }}
              >
                <span style={{ color: 'var(--ink-secondary)' }}>{row.label}</span>
                <span className="num" style={{ fontWeight: 600, color: 'var(--ink-primary)' }}>
                  {row.value % 1 === 0 ? row.value.toFixed(0) : row.value.toFixed(1)}/{row.max}
                </span>
              </div>
              <div
                role="progressbar"
                aria-label={row.label}
                aria-valuenow={row.value}
                aria-valuemin={0}
                aria-valuemax={row.max}
                style={{
                  height: '6px',
                  borderRadius: '999px',
                  background: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                  overflow: 'hidden',
                }}
              >
                <div
                  style={{
                    width: `${pct}%`,
                    height: '100%',
                    borderRadius: '999px',
                    background: 'var(--brand)',
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
