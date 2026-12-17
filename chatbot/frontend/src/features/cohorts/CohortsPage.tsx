import { useInfiniteQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { CohortCard } from '../../components/CohortCard';
import { fetchCohorts } from '../../lib/api';

const PAGE_SIZE = 24;

export default function CohortsPage() {
  const [search, setSearch] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(search.trim()), 300);
    return () => window.clearTimeout(t);
  }, [search]);

  const cohortsQuery = useInfiniteQuery({
    queryKey: ['cohorts', debouncedQuery],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) =>
      fetchCohorts(debouncedQuery || undefined, { limit: PAGE_SIZE, offset: pageParam, signal }),
    getNextPageParam: (lastPage, allPages) =>
      lastPage.cohorts.length === PAGE_SIZE ? allPages.length * PAGE_SIZE : undefined,
  });

  const cohorts = useMemo(
    () => cohortsQuery.data?.pages.flatMap((p) => p.cohorts) ?? [],
    [cohortsQuery.data],
  );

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
      ) : cohortsQuery.isError ? (
        <div className="card" role="alert" style={{ color: 'var(--status-danger-fg)' }}>
          Unable to load cohorts.
        </div>
      ) : cohorts.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          No cohorts visible for your account.
        </div>
      ) : (
        <>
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

          {cohortsQuery.hasNextPage ? (
            <div style={{ marginTop: 'var(--space-4)', display: 'flex', justifyContent: 'center' }}>
              <button
                type="button"
                className="btn"
                disabled={cohortsQuery.isFetchingNextPage}
                onClick={() => void cohortsQuery.fetchNextPage()}
              >
                {cohortsQuery.isFetchingNextPage ? 'Loading more...' : 'Load more cohorts'}
              </button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
