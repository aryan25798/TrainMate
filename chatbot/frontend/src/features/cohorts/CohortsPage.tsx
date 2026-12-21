import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CohortCard } from '../../components/CohortCard';
import { createCohort, fetchCoaches, fetchCohorts } from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { hasPermission } from '../../lib/types';

const PAGE_SIZE = 24;

export default function CohortsPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState(() => searchParams.get('q') ?? '');
  const [debouncedQuery, setDebouncedQuery] = useState(() => (searchParams.get('q') ?? '').trim());
  const [createOpen, setCreateOpen] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [ownerChoice, setOwnerChoice] = useState<string>('');
  const isAdmin = user?.role === 'ADMIN';
  const [form, setForm] = useState({
    cohort_code: '',
    service_line: '',
    stream: '',
    required_skill: '',
    trainee_count: 30,
    start_date: '',
    end_date: '',
    location: '',
    vertical: 'General',
  });

  const coachesQuery = useQuery({
    queryKey: ['coaches'],
    queryFn: () => fetchCoaches(),
    enabled: isAdmin && createOpen,
  });

  const createMut = useMutation({
    mutationFn: createCohort,
    onSuccess: () => {
      setCreateOpen(false);
      setOwnerChoice('');
      setCreateError(null);
      void queryClient.invalidateQueries({ queryKey: ['cohorts'] });
    },
    onError: (err) =>
      setCreateError(err instanceof Error ? err.message : 'Failed to create cohort'),
  });

  useEffect(() => {
    const t = window.setTimeout(() => {
      const cleaned = search.trim();
      setDebouncedQuery(cleaned);
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (cleaned) next.set('q', cleaned);
          else next.delete('q');
          return next;
        },
        { replace: true },
      );
    }, 300);
    return () => window.clearTimeout(t);
  }, [search, setSearchParams]);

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
        <div
          style={{ display: 'flex', gap: 'var(--space-2)', flexWrap: 'wrap', alignItems: 'center' }}
        >
          <input
            type="search"
            aria-label="Filter cohorts"
            className="input"
            style={{ maxWidth: '280px' }}
            placeholder="Search code, skill, location..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {hasPermission(user, 'cohort:create') ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setCreateError(null);
                setCreateOpen(true);
              }}
            >
              <Plus size={15} strokeWidth={2} aria-hidden="true" />
              <span>New Cohort</span>
            </button>
          ) : null}
        </div>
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

      {createOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Create cohort"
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
              maxWidth: '480px',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-2)',
            }}
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (isAdmin && !ownerChoice) {
                setCreateError('Please choose a Coach owner or Leave unassigned.');
                return;
              }
              if (isAdmin) {
                createMut.mutate({
                  ...form,
                  coach_user_id: ownerChoice === '__UNASSIGNED__' ? null : Number(ownerChoice),
                  leave_unassigned: ownerChoice === '__UNASSIGNED__',
                });
              } else {
                createMut.mutate(form);
              }
            }}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Create Cohort</h2>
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
                Cohort Code
                <input
                  className="input"
                  required
                  value={form.cohort_code}
                  onChange={(e) => setForm({ ...form, cohort_code: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Service Line
                <input
                  className="input"
                  required
                  value={form.service_line}
                  onChange={(e) => setForm({ ...form, service_line: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Stream
                <input
                  className="input"
                  required
                  value={form.stream}
                  onChange={(e) => setForm({ ...form, stream: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Location
                <input
                  className="input"
                  required
                  value={form.location}
                  onChange={(e) => setForm({ ...form, location: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Start Date
                <input
                  type="date"
                  className="input"
                  required
                  value={form.start_date}
                  onChange={(e) => setForm({ ...form, start_date: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                End Date
                <input
                  type="date"
                  className="input"
                  required
                  value={form.end_date}
                  onChange={(e) => setForm({ ...form, end_date: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Trainee Count
                <input
                  type="number"
                  min={1}
                  className="input"
                  required
                  value={form.trainee_count}
                  onChange={(e) => setForm({ ...form, trainee_count: Number(e.target.value) })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Vertical
                <input
                  className="input"
                  value={form.vertical}
                  onChange={(e) => setForm({ ...form, vertical: e.target.value })}
                />
              </label>
            </div>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Required Skills
              <input
                className="input"
                required
                value={form.required_skill}
                onChange={(e) => setForm({ ...form, required_skill: e.target.value })}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Coach Owner
              {isAdmin ? (
                <select
                  className="input"
                  aria-label="Coach owner"
                  required
                  value={ownerChoice}
                  onChange={(e) => setOwnerChoice(e.target.value)}
                >
                  <option value="">-- Select a Coach --</option>
                  {(coachesQuery.data?.coaches ?? []).map((ch) => (
                    <option key={ch.user_id} value={String(ch.user_id)}>
                      {ch.name} ({ch.email}) · {ch.cohort_count} cohorts
                    </option>
                  ))}
                  <option value="__UNASSIGNED__">Leave unassigned</option>
                </select>
              ) : (
                <input
                  className="input"
                  disabled
                  value={`${user?.name ?? 'You'} (Locked to your Coach account)`}
                />
              )}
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
              <button
                type="submit"
                className="btn btn-primary"
                disabled={createMut.isPending || (isAdmin && !ownerChoice)}
              >
                {createMut.isPending ? 'Creating...' : 'Create & Allocate'}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
