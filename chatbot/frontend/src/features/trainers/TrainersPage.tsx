import { useInfiniteQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { TrainerCard } from '../../components/TrainerCard';
import { fetchTrainers } from '../../lib/api';

const PAGE_SIZE = 24;

export default function TrainersPage() {
  const [search, setSearch] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(search.trim()), 300);
    return () => window.clearTimeout(t);
  }, [search]);

  const trainersQuery = useInfiniteQuery({
    queryKey: ['trainers', debouncedQuery],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) =>
      fetchTrainers(debouncedQuery || undefined, { limit: PAGE_SIZE, offset: pageParam, signal }),
    getNextPageParam: (lastPage, allPages) =>
      lastPage.trainers.length === PAGE_SIZE ? allPages.length * PAGE_SIZE : undefined,
  });

  const trainers = useMemo(
    () => trainersQuery.data?.pages.flatMap((p) => p.trainers) ?? [],
    [trainersQuery.data],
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
        <h1 style={{ margin: 0, fontSize: 'var(--text-xl)' }}>Trainers &amp; Capacity</h1>
        <input
          type="search"
          aria-label="Filter trainers"
          className="input"
          style={{ maxWidth: '280px' }}
          placeholder="Search trainer or skill..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {trainersQuery.isLoading ? (
        <div className="card">Loading trainers...</div>
      ) : trainersQuery.isError ? (
        <div className="card" role="alert" style={{ color: 'var(--status-danger-fg)' }}>
          Unable to load trainers.
        </div>
      ) : trainers.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          No trainer records visible for your current scope.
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
            {trainers.map((t) => (
              <TrainerCard key={t.trainer_id} trainer={t} />
            ))}
          </div>

          {trainersQuery.hasNextPage ? (
            <div style={{ marginTop: 'var(--space-4)', display: 'flex', justifyContent: 'center' }}>
              <button
                type="button"
                className="btn"
                disabled={trainersQuery.isFetchingNextPage}
                onClick={() => void trainersQuery.fetchNextPage()}
              >
                {trainersQuery.isFetchingNextPage ? 'Loading more...' : 'Load more trainers'}
              </button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
