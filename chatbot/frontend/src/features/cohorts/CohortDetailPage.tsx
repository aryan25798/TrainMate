import { useQuery } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { ScoreBreakdownCard } from '../../components/ScoreBreakdownCard';
import { StatusBadge } from '../../components/StatusBadge';
import { fetchCohortDetail } from '../../lib/api';

export default function CohortDetailPage() {
  const { cohortId } = useParams();
  const idNum = Number(cohortId);

  const detailQuery = useQuery({
    queryKey: ['cohort-detail', idNum],
    queryFn: () => fetchCohortDetail(idNum),
    enabled: Number.isFinite(idNum) && idNum > 0,
  });

  if (detailQuery.isLoading) {
    return (
      <div className="page-scroll">
        <div className="card">Loading cohort details...</div>
      </div>
    );
  }

  if (detailQuery.isError || !detailQuery.data?.cohort) {
    return (
      <div className="page-scroll">
        <div className="card">
          <p style={{ marginTop: 0 }}>Cohort not found or access denied.</p>
          <Link to="/cohorts" className="btn">
            Back to cohorts
          </Link>
        </div>
      </div>
    );
  }

  const { cohort, assigned_breakdown: breakdown } = detailQuery.data;

  return (
    <div className="page-scroll">
      <div
        style={{
          maxWidth: '820px',
          display: 'flex',
          flexDirection: 'column',
          gap: 'var(--space-4)',
        }}
      >
        <Link
          to="/cohorts"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            fontSize: 'var(--text-sm)',
          }}
        >
          <ArrowLeft size={16} strokeWidth={1.75} />
          <span>All cohorts</span>
        </Link>

        <section className="card">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 'var(--space-2)',
            }}
          >
            <div>
              <h1 className="mono" style={{ margin: 0, fontSize: 'var(--text-xl)' }}>
                {cohort.cohort_code}
              </h1>
              <div style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                {cohort.service_line} · {cohort.stream} · {cohort.vertical ?? 'General'}
              </div>
            </div>
            <StatusBadge status={cohort.status} />
          </div>

          <dl
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
              gap: 'var(--space-3)',
              marginTop: 'var(--space-4)',
              fontSize: 'var(--text-sm)',
            }}
          >
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>
                Required Skill
              </dt>
              <dd style={{ margin: 0, fontWeight: 500 }}>{cohort.required_skill}</dd>
            </div>
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>Dates</dt>
              <dd className="num" style={{ margin: 0 }}>
                {cohort.start_date} to {cohort.end_date}
              </dd>
            </div>
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>
                Location &amp; Size
              </dt>
              <dd className="num" style={{ margin: 0 }}>
                {cohort.location} · {cohort.trainee_count} trainees
              </dd>
            </div>
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>
                Assigned Trainer
              </dt>
              <dd style={{ margin: 0, fontWeight: 600 }}>
                {cohort.assigned_trainer_name ?? 'Unassigned'}
              </dd>
            </div>
          </dl>
        </section>

        {breakdown ? (
          <ScoreBreakdownCard
            cohortCode={cohort.cohort_code}
            trainerName={cohort.assigned_trainer_name ?? undefined}
            breakdown={breakdown}
          />
        ) : null}
      </div>
    </div>
  );
}
