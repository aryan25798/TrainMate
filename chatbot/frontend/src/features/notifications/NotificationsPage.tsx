import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { CheckCheck, Plus, Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { StatusBadge } from '../../components/StatusBadge';
import {
  createNotification,
  deleteNotification,
  fetchNotifications,
  markNotificationsRead,
} from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { hasPermission } from '../../lib/types';

export default function NotificationsPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [receiverId, setReceiverId] = useState(1);
  const [notifType, setNotifType] = useState('ADMIN_NOTICE');
  const [notifMessage, setNotifMessage] = useState('');

  const canCreate = hasPermission(user, 'notification:create');
  const canDelete = hasPermission(user, 'notification:delete');

  const notifQuery = useInfiniteQuery({
    queryKey: ['notifications', unreadOnly],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      fetchNotifications(unreadOnly, { cursor: pageParam, limit: 20, signal }),
    getNextPageParam: (lastPage) =>
      lastPage.has_more ? (lastPage.next_cursor ?? undefined) : undefined,
  });

  const markMutation = useMutation({
    mutationFn: (ids?: number[]) => markNotificationsRead(ids),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
      void queryClient.invalidateQueries({ queryKey: ['unread-count'] });
    },
  });

  const createMut = useMutation({
    mutationFn: createNotification,
    onSuccess: () => {
      setCreateOpen(false);
      setNotifMessage('');
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
      void queryClient.invalidateQueries({ queryKey: ['unread-count'] });
    },
  });

  const deleteMut = useMutation({
    mutationFn: deleteNotification,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
      void queryClient.invalidateQueries({ queryKey: ['unread-count'] });
    },
  });

  const items = notifQuery.data?.pages.flatMap((page) => page.notifications ?? []) ?? [];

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
        <h1 style={{ margin: 0, fontSize: 'var(--text-xl)' }}>Notifications</h1>
        <div style={{ display: 'flex', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn"
            aria-pressed={unreadOnly}
            onClick={() => setUnreadOnly((v) => !v)}
          >
            {unreadOnly ? 'Show all' : 'Unread only'}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={markMutation.isPending || items.every((i) => i.is_read)}
            onClick={() => markMutation.mutate(undefined)}
          >
            <CheckCheck size={16} strokeWidth={1.75} />
            <span>Mark all read</span>
          </button>
          {canCreate ? (
            <button type="button" className="btn" onClick={() => setCreateOpen(true)}>
              <Plus size={15} strokeWidth={2} aria-hidden="true" />
              <span>New Notification</span>
            </button>
          ) : null}
        </div>
      </div>

      {notifQuery.isLoading ? (
        <div className="card">Loading notifications...</div>
      ) : items.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          {unreadOnly ? 'No unread notifications.' : 'Your notification mailbox is empty.'}
        </div>
      ) : (
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 'var(--space-3)',
            maxWidth: '780px',
          }}
        >
          {items.map((n) => (
            <article
              key={n.notification_id}
              className="card"
              style={{
                borderLeft: n.is_read ? '1px solid var(--border-subtle)' : '4px solid var(--brand)',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 'var(--space-2)',
                  flexWrap: 'wrap',
                  marginBottom: '6px',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                  <StatusBadge status={n.notification_type} />
                  {n.cohort_code ? (
                    <span className="mono" style={{ fontSize: 'var(--text-xs)' }}>
                      {n.cohort_code}
                    </span>
                  ) : null}
                </div>
                <span
                  className="num"
                  style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}
                >
                  {new Date(n.created_date).toLocaleString()}
                </span>
              </div>
              <p style={{ margin: '0 0 var(--space-2)', fontSize: 'var(--text-sm)' }}>
                {n.message}
              </p>
              <div style={{ display: 'flex', gap: 'var(--space-2)', alignItems: 'center' }}>
                {!n.is_read ? (
                  <button
                    type="button"
                    className="btn"
                    style={{ minHeight: '36px', fontSize: 'var(--text-xs)' }}
                    onClick={() => markMutation.mutate([n.notification_id])}
                  >
                    Mark read
                  </button>
                ) : (
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    Read
                  </span>
                )}
                {canDelete ? (
                  <button
                    type="button"
                    className="btn btn-danger"
                    style={{ minHeight: '32px', padding: '0 10px', fontSize: 'var(--text-xs)' }}
                    onClick={() => deleteMut.mutate(n.notification_id)}
                  >
                    <Trash2 size={13} strokeWidth={1.75} aria-hidden="true" />
                    <span>Delete</span>
                  </button>
                ) : null}
              </div>
            </article>
          ))}
          {notifQuery.hasNextPage ? (
            <div style={{ display: 'flex', justifyContent: 'center', marginTop: 'var(--space-2)' }}>
              <button
                type="button"
                className="btn-secondary"
                disabled={notifQuery.isFetchingNextPage}
                onClick={() => void notifQuery.fetchNextPage()}
              >
                {notifQuery.isFetchingNextPage ? 'Loading older...' : 'Load older notifications'}
              </button>
            </div>
          ) : null}
        </div>
      )}

      {createOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Create notification"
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
              maxWidth: '420px',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-3)',
            }}
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              createMut.mutate({
                receiver_user_id: receiverId,
                notification_type: notifType,
                message: notifMessage,
              });
            }}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Create Notification</h2>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Receiver User ID
              <input
                type="number"
                min={1}
                className="input"
                required
                value={receiverId}
                onChange={(e) => setReceiverId(Number(e.target.value))}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Type
              <input
                className="input"
                required
                value={notifType}
                onChange={(e) => setNotifType(e.target.value)}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Message
              <textarea
                className="input"
                rows={3}
                required
                value={notifMessage}
                onChange={(e) => setNotifMessage(e.target.value)}
              />
            </label>
            <div style={{ display: 'flex', gap: 'var(--space-2)', justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setCreateOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={createMut.isPending}>
                {createMut.isPending ? 'Sending...' : 'Create'}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
