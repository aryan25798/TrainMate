import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { TrainerCard } from '../../components/TrainerCard';
import { createTrainer, fetchTrainers } from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { hasPermission } from '../../lib/types';

const PAGE_SIZE = 24;

export default function TrainersPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState(() => searchParams.get('q') ?? '');
  const [debouncedQuery, setDebouncedQuery] = useState(() => (searchParams.get('q') ?? '').trim());
  const [createOpen, setCreateOpen] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: '',
    email: '',
    password: '',
    skill_set: '',
    experience_years: 3,
    available_from: '',
    available_till: '',
    max_workload: 5,
  });

  const createMut = useMutation({
    mutationFn: createTrainer,
    onSuccess: () => {
      setCreateOpen(false);
      setCreateError(null);
      void queryClient.invalidateQueries({ queryKey: ['trainers'] });
    },
    onError: (err) =>
      setCreateError(err instanceof Error ? err.message : 'Failed to create trainer'),
  });

  useEffect(() => {
    const t = window.setTimeout(() => {
      const trimmed = search.trim();
      setDebouncedQuery(trimmed);
      setSearchParams(trimmed ? { q: trimmed } : {}, { replace: true });
    }, 300);
    return () => window.clearTimeout(t);
  }, [search, setSearchParams]);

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
        <div
          style={{ display: 'flex', gap: 'var(--space-2)', flexWrap: 'wrap', alignItems: 'center' }}
        >
          <input
            type="search"
            aria-label="Filter trainers"
            className="input"
            style={{ maxWidth: '280px' }}
            placeholder="Search trainer or skill..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {hasPermission(user, 'trainer:create') ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setCreateError(null);
                setCreateOpen(true);
              }}
            >
              <Plus size={15} strokeWidth={2} aria-hidden="true" />
              <span>New Trainer</span>
            </button>
          ) : null}
        </div>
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

      {createOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Create trainer"
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 75,
            background: 'rgba(4, 9, 17, 0.65)',
            backdropFilter: 'blur(6px)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 'var(--space-4)',
          }}
        >
          <form
            className="card"
            style={{
              width: '100%',
              maxWidth: '460px',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-2)',
            }}
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              createMut.mutate(form);
            }}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Create Trainer</h2>
            {createError ? (
              <div
                role="alert"
                style={{ color: 'var(--status-danger-fg)', fontSize: 'var(--text-xs)' }}
              >
                {createError}
              </div>
            ) : null}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-2)' }}>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Name
                <input
                  className="input"
                  required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Email
                <input
                  type="email"
                  className="input"
                  required
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Password
                <input
                  type="password"
                  className="input"
                  required
                  minLength={6}
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Experience (years)
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  className="input"
                  value={form.experience_years}
                  onChange={(e) => setForm({ ...form, experience_years: Number(e.target.value) })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Available From
                <input
                  type="date"
                  className="input"
                  required
                  value={form.available_from}
                  onChange={(e) => setForm({ ...form, available_from: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Available Till
                <input
                  type="date"
                  className="input"
                  required
                  value={form.available_till}
                  onChange={(e) => setForm({ ...form, available_till: e.target.value })}
                />
              </label>
            </div>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Skills
              <input
                className="input"
                required
                value={form.skill_set}
                onChange={(e) => setForm({ ...form, skill_set: e.target.value })}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Max Workload
              <input
                type="number"
                min={1}
                className="input"
                value={form.max_workload}
                onChange={(e) => setForm({ ...form, max_workload: Number(e.target.value) })}
              />
            </label>
            <div
              style={{
                display: 'flex',
                gap: 'var(--space-2)',
                justifyContent: 'flex-end',
                marginTop: 'var(--space-2)',
              }}
            >
              <button type="button" className="btn" onClick={() => setCreateOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={createMut.isPending}>
                {createMut.isPending ? 'Creating...' : 'Create Trainer'}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
