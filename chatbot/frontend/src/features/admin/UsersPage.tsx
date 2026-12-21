import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Plus, Power, Search, Trash2, UserCog } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { StatusBadge } from '../../components/StatusBadge';
import {
  createUser,
  executeSafeDeleteUser,
  fetchCoaches,
  fetchUserDeletePreview,
  fetchUsers,
  sendPasswordResetLink,
  updateUser,
} from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import {
  hasPermission,
  type AdminUserItem,
  type Role,
  type UserDeletePreview,
} from '../../lib/types';

const PAGE_SIZE = 30;

export default function UsersPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState(() => searchParams.get('q') ?? '');
  const [debouncedSearch, setDebouncedSearch] = useState(() =>
    (searchParams.get('q') ?? '').trim(),
  );
  const [roleFilter, setRoleFilter] = useState<Role | ''>(
    () => (searchParams.get('role') as Role | '') ?? '',
  );
  const [createOpen, setCreateOpen] = useState(false);
  const [editUser, setEditUser] = useState<AdminUserItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AdminUserItem | null>(null);
  const [deletePreview, setDeletePreview] = useState<UserDeletePreview | null>(null);
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState('');
  const [deleteChatHistory, setDeleteChatHistory] = useState(true);
  const [cohortReassign, setCohortReassign] = useState<Record<string, string>>({});
  const [busyUserId, setBusyUserId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);

  const [formName, setFormName] = useState('');
  const [formEmail, setFormEmail] = useState('');
  const [formRole, setFormRole] = useState<Role>('COACH');
  const [confirmEmailChange, setConfirmEmailChange] = useState(false);

  useEffect(() => {
    const id = window.setTimeout(() => {
      const cleaned = search.trim();
      setDebouncedSearch(cleaned);
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (cleaned) next.set('q', cleaned);
          else next.delete('q');
          if (roleFilter) next.set('role', roleFilter);
          else next.delete('role');
          return next;
        },
        { replace: true },
      );
    }, 300);
    return () => window.clearTimeout(id);
  }, [search, roleFilter, setSearchParams]);

  const usersQuery = useInfiniteQuery({
    queryKey: ['admin-users', debouncedSearch, roleFilter],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) =>
      fetchUsers({
        query: debouncedSearch || undefined,
        role: roleFilter,
        limit: PAGE_SIZE,
        offset: pageParam,
        signal,
      }),
    getNextPageParam: (lastPage, allPages) =>
      lastPage.users.length < PAGE_SIZE ? undefined : allPages.length * PAGE_SIZE,
    enabled: hasPermission(user, 'user:read'),
  });

  const coachesQuery = useQuery({
    queryKey: ['coaches'],
    queryFn: () => fetchCoaches(),
    enabled: Boolean(deleteTarget),
  });

  const createMut = useMutation({
    mutationFn: () => createUser({ name: formName, email: formEmail, role: formRole }),
    onSuccess: (res) => {
      setCreateOpen(false);
      setFormName('');
      setFormEmail('');
      setActionError(null);
      setActionInfo(
        res.invite_status === 'INVITED'
          ? `User created and invite link prepared for ${res.user.email}.`
          : `User ${res.user.email} created.`,
      );
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : 'Failed to create user'),
  });

  const handleUpdateSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editUser) return;
    setActionError(null);
    setBusyUserId(editUser.user_id);
    const emailChanged = formEmail.trim().toLowerCase() !== editUser.email.trim().toLowerCase();
    try {
      await updateUser(editUser.user_id, {
        name: formName,
        email: formEmail,
        role: formRole !== editUser.role ? formRole : undefined,
        confirm_email_change: emailChanged ? confirmEmailChange : false,
      });
      setEditUser(null);
      setConfirmEmailChange(false);
      setActionInfo(`Updated ${formEmail}.`);
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update user');
    } finally {
      setBusyUserId(null);
    }
  };

  const handleToggleActive = async (target: AdminUserItem) => {
    setActionError(null);
    setBusyUserId(target.user_id);
    const nextActive = target.active === false;
    try {
      await updateUser(target.user_id, { active: nextActive });
      setActionInfo(
        nextActive
          ? `${target.email} reactivated.`
          : `${target.email} deactivated and open sessions revoked.`,
      );
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update active status');
    } finally {
      setBusyUserId(null);
    }
  };

  const handleResetLink = async (target: AdminUserItem) => {
    setActionError(null);
    setBusyUserId(target.user_id);
    try {
      const res = await sendPasswordResetLink(target.user_id);
      setActionInfo(res.message || `Reset link sent for ${target.email}.`);
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to send reset link');
    } finally {
      setBusyUserId(null);
    }
  };

  const handleOpenDelete = async (target: AdminUserItem) => {
    setActionError(null);
    setDeleteTarget(target);
    setDeletePreview(null);
    setConfirmEmail('');
    setDeleteChatHistory(true);
    setCohortReassign({});
    setDeleteLoading(true);
    try {
      const prev = await fetchUserDeletePreview(target.user_id);
      setDeletePreview(prev);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to load delete preview');
      setDeleteTarget(null);
    } finally {
      setDeleteLoading(false);
    }
  };

  const handleConfirmSafeDelete = async (e: FormEvent) => {
    e.preventDefault();
    if (!deleteTarget || !deletePreview) return;
    setActionError(null);
    setBusyUserId(deleteTarget.user_id);
    const mappedReassign: Record<string, number | null> = {};
    for (const ch of deletePreview.blocking_cohorts) {
      const choice = cohortReassign[String(ch.cohort_id)];
      if (!choice) {
        setActionError(`Choose a new Coach or 'Leave unassigned' for cohort ${ch.cohort_code}.`);
        setBusyUserId(null);
        return;
      }
      mappedReassign[String(ch.cohort_id)] = choice === '__UNASSIGNED__' ? null : Number(choice);
    }
    try {
      await executeSafeDeleteUser(deleteTarget.user_id, {
        confirm_email: confirmEmail,
        delete_chat_history: deleteChatHistory,
        cohort_reassignments: mappedReassign,
      });
      setActionInfo(`Safely deleted user ${deleteTarget.email}.`);
      setDeleteTarget(null);
      setDeletePreview(null);
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
      void queryClient.invalidateQueries({ queryKey: ['cohorts'] });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to delete user');
    } finally {
      setBusyUserId(null);
    }
  };

  const users = usersQuery.data?.pages.flatMap((p) => p.users ?? []) ?? [];
  const canCreate = hasPermission(user, 'user:create');
  const canUpdate = hasPermission(user, 'user:update');
  const canDelete = hasPermission(user, 'user:delete');
  const canReset = hasPermission(user, 'user:reset_password');

  return (
    <div className="page-scroll">
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 'var(--space-3)',
          marginBottom: 'var(--space-4)',
        }}
      >
        <div>
          <h1 style={{ margin: '0 0 4px', fontSize: 'var(--text-xl)' }}>Users</h1>
          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
            Manage TrainMate accounts, invites, activation, roles, password resets, and safe deletes
          </p>
        </div>

        <div
          style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-2)', alignItems: 'center' }}
        >
          <div style={{ position: 'relative', width: 'min(240px, 100%)' }}>
            <Search
              size={15}
              strokeWidth={1.75}
              aria-hidden="true"
              style={{
                position: 'absolute',
                left: '12px',
                top: '50%',
                transform: 'translateY(-50%)',
                color: 'var(--ink-muted)',
              }}
            />
            <input
              type="search"
              className="input"
              aria-label="Search users"
              placeholder="Search name or email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ paddingLeft: '36px' }}
            />
          </div>
          <select
            className="input"
            aria-label="Filter by role"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value as Role | '')}
            style={{ width: '130px' }}
          >
            <option value="">All roles</option>
            <option value="ADMIN">ADMIN</option>
            <option value="COACH">COACH</option>
            <option value="TRAINER">TRAINER</option>
          </select>
          {canCreate ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setActionError(null);
                setFormName('');
                setFormEmail('');
                setFormRole('COACH');
                setCreateOpen(true);
              }}
            >
              <Plus size={15} strokeWidth={2} aria-hidden="true" />
              <span>New User</span>
            </button>
          ) : null}
        </div>
      </div>

      {actionError ? (
        <div
          role="alert"
          className="card"
          style={{
            marginBottom: 'var(--space-3)',
            color: 'var(--status-danger-fg)',
            borderColor: 'var(--status-danger-border)',
            fontSize: 'var(--text-xs)',
          }}
        >
          {actionError}
        </div>
      ) : null}
      {actionInfo ? (
        <div
          role="status"
          className="card"
          style={{
            marginBottom: 'var(--space-3)',
            color: 'var(--status-success-fg)',
            fontSize: 'var(--text-xs)',
          }}
        >
          {actionInfo}
        </div>
      ) : null}

      {usersQuery.isLoading ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          Loading users...
        </div>
      ) : users.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          No users match the current filter.
        </div>
      ) : (
        <div className="responsive-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const isActive = u.active !== false;
                const isBusy = busyUserId === u.user_id;
                return (
                  <tr key={u.user_id}>
                    <td className="num mono">{u.user_id}</td>
                    <td style={{ fontWeight: 600 }}>{u.name}</td>
                    <td className="mono">{u.email}</td>
                    <td>
                      <StatusBadge status={u.role} />
                    </td>
                    <td>
                      <StatusBadge
                        status={
                          isActive
                            ? u.invite_status === 'INVITED'
                              ? 'INVITED'
                              : 'ACTIVE'
                            : 'INACTIVE'
                        }
                      />
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        {canUpdate ? (
                          <button
                            type="button"
                            className="btn"
                            disabled={isBusy}
                            style={{
                              minHeight: '32px',
                              padding: '0 10px',
                              fontSize: 'var(--text-xs)',
                            }}
                            onClick={() => {
                              setActionError(null);
                              setEditUser(u);
                              setFormName(u.name);
                              setFormEmail(u.email);
                              setFormRole(u.role);
                              setConfirmEmailChange(false);
                            }}
                          >
                            <UserCog size={13} strokeWidth={1.75} aria-hidden="true" />
                            <span>Edit</span>
                          </button>
                        ) : null}
                        {canUpdate && u.user_id !== user?.user_id ? (
                          <button
                            type="button"
                            className="btn"
                            disabled={isBusy}
                            style={{
                              minHeight: '32px',
                              padding: '0 10px',
                              fontSize: 'var(--text-xs)',
                            }}
                            onClick={() => void handleToggleActive(u)}
                          >
                            <Power size={13} strokeWidth={1.75} aria-hidden="true" />
                            <span>
                              {isBusy ? 'Saving...' : isActive ? 'Deactivate' : 'Activate'}
                            </span>
                          </button>
                        ) : null}
                        {canReset ? (
                          <button
                            type="button"
                            className="btn"
                            disabled={isBusy}
                            style={{
                              minHeight: '32px',
                              padding: '0 10px',
                              fontSize: 'var(--text-xs)',
                            }}
                            onClick={() => void handleResetLink(u)}
                          >
                            <KeyRound size={13} strokeWidth={1.75} aria-hidden="true" />
                            <span>{isBusy ? 'Sending...' : 'Reset Link'}</span>
                          </button>
                        ) : null}
                        {canDelete && u.user_id !== user?.user_id ? (
                          <button
                            type="button"
                            className="btn btn-danger"
                            disabled={isBusy}
                            style={{
                              minHeight: '32px',
                              padding: '0 10px',
                              fontSize: 'var(--text-xs)',
                            }}
                            onClick={() => void handleOpenDelete(u)}
                          >
                            <Trash2 size={13} strokeWidth={1.75} aria-hidden="true" />
                            <span>Delete</span>
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {usersQuery.hasNextPage ? (
        <div style={{ display: 'flex', justifyContent: 'center', marginTop: 'var(--space-4)' }}>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={usersQuery.isFetchingNextPage}
            onClick={() => void usersQuery.fetchNextPage()}
          >
            {usersQuery.isFetchingNextPage ? 'Loading more...' : 'Load more users'}
          </button>
        </div>
      ) : null}

      {createOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Invite new user"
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
              gap: 'var(--space-2)',
            }}
            onSubmit={(e) => {
              e.preventDefault();
              createMut.mutate();
            }}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Add User (Invite Link)</h2>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Name
              <input
                className="input"
                required
                value={formName}
                onChange={(e) => setFormName(e.target.value)}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Email
              <input
                type="email"
                className="input"
                required
                value={formEmail}
                onChange={(e) => setFormEmail(e.target.value)}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Role
              <select
                className="input"
                value={formRole}
                onChange={(e) => setFormRole(e.target.value as Role)}
              >
                <option value="ADMIN">ADMIN</option>
                <option value="COACH">COACH</option>
                <option value="TRAINER">TRAINER</option>
              </select>
            </label>
            <div
              style={{
                display: 'flex',
                justifyContent: 'flex-end',
                gap: 'var(--space-2)',
                marginTop: 'var(--space-2)',
              }}
            >
              <button type="button" className="btn" onClick={() => setCreateOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={createMut.isPending}>
                {createMut.isPending ? 'Sending Invite...' : 'Create & Invite'}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {editUser ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Edit user"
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
              gap: 'var(--space-2)',
            }}
            onSubmit={handleUpdateSubmit}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Edit User</h2>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Name
              <input
                className="input"
                required
                value={formName}
                onChange={(e) => setFormName(e.target.value)}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Email
              <input
                type="email"
                className="input"
                required
                value={formEmail}
                onChange={(e) => setFormEmail(e.target.value)}
              />
            </label>
            {formEmail.trim().toLowerCase() !== editUser.email.trim().toLowerCase() ? (
              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  fontSize: 'var(--text-xs)',
                }}
              >
                <input
                  type="checkbox"
                  checked={confirmEmailChange}
                  onChange={(e) => setConfirmEmailChange(e.target.checked)}
                />
                <span>Confirm changing email from {editUser.email}</span>
              </label>
            ) : null}
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Role
              <select
                className="input"
                value={formRole}
                onChange={(e) => setFormRole(e.target.value as Role)}
              >
                <option value="ADMIN">ADMIN</option>
                <option value="COACH">COACH</option>
                <option value="TRAINER">TRAINER</option>
              </select>
            </label>
            <div
              style={{
                display: 'flex',
                justifyContent: 'flex-end',
                gap: 'var(--space-2)',
                marginTop: 'var(--space-2)',
              }}
            >
              <button type="button" className="btn" onClick={() => setEditUser(null)}>
                Cancel
              </button>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={
                  busyUserId === editUser.user_id ||
                  (formEmail.trim().toLowerCase() !== editUser.email.trim().toLowerCase() &&
                    !confirmEmailChange)
                }
              >
                {busyUserId === editUser.user_id ? 'Saving...' : 'Save Changes'}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {deleteTarget ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Safe delete user"
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 80,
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
              maxWidth: '520px',
              maxHeight: '85vh',
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-2)',
            }}
            onSubmit={handleConfirmSafeDelete}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>
              Delete User: {deleteTarget.name}
            </h2>
            {deleteLoading || !deletePreview ? (
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                Calculating impact preview...
              </div>
            ) : (
              <>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  <strong>Removed automatically:</strong>{' '}
                  {deletePreview.remove_automatically.sessions} sessions,{' '}
                  {deletePreview.remove_automatically.password_reset_tokens} reset tokens,{' '}
                  {deletePreview.remove_automatically.notifications} notifications,{' '}
                  {deletePreview.remove_automatically.synced_emails} synced emails.
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  <strong>Kept for history:</strong> {deletePreview.kept_history.audit_logs} audit
                  rows, {deletePreview.kept_history.bulk_jobs} bulk jobs.
                  {deletePreview.soft_delete_trainer
                    ? ` Linked trainer #${deletePreview.soft_delete_trainer.trainer_id} will be soft-deleted.`
                    : ''}
                </div>
                <label
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                    fontSize: 'var(--text-xs)',
                  }}
                >
                  <input
                    type="checkbox"
                    checked={deleteChatHistory}
                    onChange={(e) => setDeleteChatHistory(e.target.checked)}
                  />
                  <span>
                    Delete chat history ({deletePreview.optional_chat_history.threads} threads,{' '}
                    {deletePreview.optional_chat_history.messages} messages)
                  </span>
                </label>

                {deletePreview.blocking_cohorts.length > 0 ? (
                  <div
                    style={{
                      padding: 'var(--space-2)',
                      borderRadius: 'var(--radius-md)',
                      background: 'var(--status-warn-bg)',
                      border: '1px solid var(--status-warn-border)',
                      fontSize: 'var(--text-xs)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '6px',
                    }}
                  >
                    <strong>
                      Reassign {deletePreview.blocking_cohorts.length} owned cohort(s) before
                      deleting:
                    </strong>
                    {deletePreview.blocking_cohorts.map((ch) => (
                      <div
                        key={ch.cohort_id}
                        style={{ display: 'flex', gap: '8px', alignItems: 'center' }}
                      >
                        <span className="mono" style={{ minWidth: '110px' }}>
                          {ch.cohort_code}
                        </span>
                        <select
                          className="input"
                          required
                          value={cohortReassign[String(ch.cohort_id)] ?? ''}
                          onChange={(e) =>
                            setCohortReassign((prev) => ({
                              ...prev,
                              [String(ch.cohort_id)]: e.target.value,
                            }))
                          }
                        >
                          <option value="">-- Choose new owner --</option>
                          {(coachesQuery.data?.coaches ?? [])
                            .filter((c) => c.user_id !== deleteTarget.user_id)
                            .map((c) => (
                              <option key={c.user_id} value={String(c.user_id)}>
                                {c.name} ({c.email})
                              </option>
                            ))}
                          <option value="__UNASSIGNED__">Leave unassigned</option>
                        </select>
                      </div>
                    ))}
                  </div>
                ) : null}

                <label style={{ fontSize: 'var(--text-xs)' }}>
                  Type <strong>{deleteTarget.email}</strong> to confirm safe deletion
                  <input
                    type="email"
                    className="input"
                    required
                    value={confirmEmail}
                    onChange={(e) => setConfirmEmail(e.target.value)}
                    placeholder={deleteTarget.email}
                  />
                </label>

                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'flex-end',
                    gap: 'var(--space-2)',
                    marginTop: 'var(--space-2)',
                  }}
                >
                  <button type="button" className="btn" onClick={() => setDeleteTarget(null)}>
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="btn btn-danger"
                    disabled={
                      busyUserId === deleteTarget.user_id ||
                      confirmEmail.trim().toLowerCase() !== deleteTarget.email.trim().toLowerCase()
                    }
                  >
                    {busyUserId === deleteTarget.user_id ? 'Deleting...' : 'Confirm Safe Delete'}
                  </button>
                </div>
              </>
            )}
          </form>
        </div>
      ) : null}
    </div>
  );
}
