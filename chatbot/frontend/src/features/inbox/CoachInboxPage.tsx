import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { useState } from 'react';
import { StatusBadge } from '../../components/StatusBadge';
import { fetchCoachInbox, runEmailSync } from '../../lib/api';
import type { EmailSyncOutcome } from '../../lib/types';

export default function CoachInboxPage() {
  const queryClient = useQueryClient();
  const [lastOutcomes, setLastOutcomes] = useState<EmailSyncOutcome[] | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);

  const inboxQuery = useInfiniteQuery({
    queryKey: ['coach-inbox'],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) => fetchCoachInbox({ cursor: pageParam, limit: 20, signal }),
    getNextPageParam: (lastPage) =>
      lastPage.has_more ? (lastPage.next_cursor ?? undefined) : undefined,
  });

  const syncMutation = useMutation({
    mutationFn: runEmailSync,
    onMutate: () => {
      setSyncError(null);
    },
    onSuccess: (data) => {
      setLastOutcomes(data.outcomes);
      void queryClient.invalidateQueries({ queryKey: ['coach-inbox'] });
      void queryClient.invalidateQueries({ queryKey: ['cohorts'] });
      void queryClient.invalidateQueries({ queryKey: ['unread-count'] });
    },
    onError: (err) => {
      setSyncError(err instanceof Error ? err.message : 'Email sync failed');
    },
  });

  const emails = inboxQuery.data?.pages.flatMap((page) => page.emails ?? []) ?? [];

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
        <div>
          <h1 style={{ margin: 0, fontSize: 'var(--text-xl)' }}>Coach Intake Inbox</h1>
          <p
            style={{ margin: '4px 0 0', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}
          >
            Admin cohort requests addressed to your account.
          </p>
        </div>

        <button
          type="button"
          className="btn btn-primary"
          disabled={syncMutation.isPending}
          onClick={() => syncMutation.mutate()}
        >
          <RefreshCw size={16} strokeWidth={1.75} aria-hidden="true" />
          <span>{syncMutation.isPending ? 'Syncing emails...' : 'Sync Admin emails'}</span>
        </button>
      </div>

      {syncError ? (
        <div
          role="alert"
          className="card"
          style={{
            marginBottom: 'var(--space-4)',
            background: 'var(--status-danger-bg)',
            color: 'var(--status-danger-fg)',
            borderColor: 'var(--status-danger-border)',
          }}
        >
          {syncError}
        </div>
      ) : null}

      {lastOutcomes ? (
        <section
          className="card"
          style={{ marginBottom: 'var(--space-4)' }}
          aria-label="Sync run results"
        >
          <h2 style={{ margin: '0 0 var(--space-3)', fontSize: 'var(--text-base)' }}>
            Last Sync Run ({lastOutcomes.length} processed)
          </h2>
          {lastOutcomes.length === 0 ? (
            <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
              No unprocessed emails found.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
              {lastOutcomes.map((item) => (
                <div
                  key={item.email_id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 'var(--space-3)',
                    flexWrap: 'wrap',
                    padding: 'var(--space-2) 0',
                    borderBottom: '1px solid var(--border-subtle)',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: 'var(--text-sm)' }}>
                      {item.cohort_code ? `${item.cohort_code} · ` : ''}
                      {item.subject}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                      {item.outcome === 'CREATED'
                        ? `Status: ${item.status ?? 'PENDING'} · Trainer: ${item.assigned_trainer_name ?? 'Unassigned'}${
                            item.allocation_score != null ? ` (${item.allocation_score}/100)` : ''
                          }`
                        : (item.reason ?? 'Skipped or rejected')}
                    </div>
                  </div>
                  <StatusBadge status={item.outcome} />
                </div>
              ))}
            </div>
          )}
        </section>
      ) : null}

      {inboxQuery.isLoading ? (
        <div className="card">Loading inbox...</div>
      ) : emails.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          No intake emails yet. Ask an Admin to send a cohort request email.
        </div>
      ) : (
        <>
          <div className="desktop-only-table responsive-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Sender</th>
                  <th>Subject</th>
                  <th>Cohort</th>
                  <th>Status</th>
                  <th>Received</th>
                </tr>
              </thead>
              <tbody>
                {emails.map((em) => (
                  <tr key={em.email_id}>
                    <td className="mono">{em.sender_email}</td>
                    <td>
                      <div style={{ fontWeight: 500 }}>{em.subject}</div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        {em.body.slice(0, 120)}
                      </div>
                    </td>
                    <td className="mono">{em.cohort_code ?? '—'}</td>
                    <td>
                      <StatusBadge status={em.outcome ?? 'PENDING'} />
                    </td>
                    <td className="num" style={{ fontSize: 'var(--text-xs)' }}>
                      {new Date(em.received_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mobile-only-cards">
            {emails.map((em) => (
              <article key={em.email_id} className="card">
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    gap: 'var(--space-2)',
                    marginBottom: '6px',
                  }}
                >
                  <strong style={{ fontSize: 'var(--text-sm)' }}>{em.subject}</strong>
                  <StatusBadge status={em.outcome ?? 'PENDING'} />
                </div>
                <div
                  className="mono truncate"
                  title={em.sender_email}
                  style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}
                >
                  From: {em.sender_email}
                </div>
                <p
                  style={{
                    margin: '6px 0 0',
                    fontSize: 'var(--text-xs)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  {em.body.slice(0, 140)}
                </p>
              </article>
            ))}
          </div>
          {inboxQuery.hasNextPage ? (
            <div style={{ display: 'flex', justifyContent: 'center', marginTop: 'var(--space-3)' }}>
              <button
                type="button"
                className="btn-secondary"
                disabled={inboxQuery.isFetchingNextPage}
                onClick={() => void inboxQuery.fetchNextPage()}
              >
                {inboxQuery.isFetchingNextPage ? 'Loading older...' : 'Load older emails'}
              </button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
