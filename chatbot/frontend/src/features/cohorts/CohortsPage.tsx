import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { CohortCard } from '../../components/CohortCard';
import { fetchCohorts } from '../../lib/api';

export default function CohortsPage() {
  const [search, setSearch] = useState('');
  const cohortsQuery = useQuery({
    queryKey: ['cohorts', search],
    queryFn: () => fetchCohorts(search.trim() || undefined),
  });

  const cohorts = cohortsQuery.data?.cohorts ?? [];

  return (
    <div className="page-scroll">
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-3)',
          flexWrap: 'wrap',
          marginBottom: 'var(--space-4)',
        }}
      >
        <h1 style={{ margin: 0, fontSize: 'var(--text-xl)' }}>Cohorts</h1>
        <input
          type="search"
          aria-label="Filter cohorts"
          className="input"
          style={{ maxWidth: '280px' }}
          placeholder="Search code, skill, location..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {cohortsQuery.isLoading ? (
        <div className="card">Loading cohorts...</div>
      ) : cohorts.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          No cohorts visible for your account.
        </div>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 340px), 1fr))',
            gap: 'var(--space-3)',
          }}
        >
          {cohorts.map((c) => (
            <CohortCard key={c.cohort_id} cohort={c} />
          ))}
        </div>
      )}
    </div>
  );
}
