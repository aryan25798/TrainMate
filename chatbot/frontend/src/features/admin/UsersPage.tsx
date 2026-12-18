import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Plus, Search, Trash2, UserCog } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { HitlModal } from '../../components/HitlModal';
import { StatusBadge } from '../../components/StatusBadge';
import { createUser, deleteUser, fetchUsers, resetUserPassword, updateUser } from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { hasPermission, type AdminUserItem, type HITLRequest, type Role } from '../../lib/types';

const PAGE_SIZE = 30;

export default function UsersPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<Role | ''>('');
  const [createOpen, setCreateOpen] = useState(false);
  const [editUser, setEditUser] = useState<AdminUserItem | null>(null);
  const [resetUser, setResetUser] = useState<AdminUserItem | null>(null);
  const [pendingHitl, setPendingHitl] = useState<HITLRequest | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);

  const [formName, setFormName] = useState('');
  const [formEmail, setFormEmail] = useState('');
  const [formPassword, setFormPassword] = useState('');
  const [formRole, setFormRole] = useState<Role>('COACH');
  const [newPassword, setNewPassword] = useState('');

  useEffect(() => {
    const id = window.setTimeout(() => setDebouncedSearch(search.trim()), 300);
    return () => window.clearTimeout(id);
  }, [search]);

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

  const createMut = useMutation({
    mutationFn: createUser,
    onSuccess: () => {
      setCreateOpen(false);
      setFormName('');
      setFormEmail('');
      setFormPassword('');
      setActionInfo('User created.');
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : 'Failed to create user'),
  });

  const handleUpdateSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editUser) return;
    setActionError(null);
    try {
      const res = await updateUser(editUser.user_id, {
        name: formName,
        email: formEmail,
        role: formRole !== editUser.role ? formRole : undefined,
      });
      setEditUser(null);
      if (res.status === 'CONFIRMATION_REQUIRED' && res.hitl_request) {
        setPendingHitl(res.hitl_request);
        return;
      }
      setActionInfo('User updated.');
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update user');
    }
  };

  const handleDeleteClick = async (target: AdminUserItem) => {
    setActionError(null);
    try {
      const res = await deleteUser(target.user_id);
      if (res.status === 'CONFIRMATION_REQUIRED' && res.hitl_request) {
        setPendingHitl(res.hitl_request);
        return;
      }
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to initiate user deletion');
    }
  };

  const handleResetSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!resetUser) return;
    setActionError(null);
    try {
      await resetUserPassword(resetUser.user_id, newPassword);
      setResetUser(null);
      setNewPassword('');
      setActionInfo(`Password reset for ${resetUser.email}.`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to reset password');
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
            Manage TrainMate accounts, roles, and password resets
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
                setFormPassword('');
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
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.user_id}>
                  <td className="num mono">{u.user_id}</td>
                  <td style={{ fontWeight: 600 }}>{u.name}</td>
                  <td className="mono">{u.email}</td>
                  <td>
                    <StatusBadge status={u.role} />
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                      {canUpdate ? (
                        <button
                          type="button"
                          className="btn"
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
                          }}
                        >
                          <UserCog size={13} strokeWidth={1.75} aria-hidden="true" />
                          <span>Edit</span>
                        </button>
                      ) : null}
                      {canReset ? (
                        <button
                          type="button"
                          className="btn"
                          style={{
                            minHeight: '32px',
                            padding: '0 10px',
                            fontSize: 'var(--text-xs)',
                          }}
                          onClick={() => {
                            setActionError(null);
                            setResetUser(u);
                            setNewPassword('');
                          }}
                        >
                          <KeyRound size={13} strokeWidth={1.75} aria-hidden="true" />
                          <span>Reset Password</span>
                        </button>
                      ) : null}
                      {canDelete && u.user_id !== user?.user_id ? (
                        <button
                          type="button"
                          className="btn btn-danger"
                          style={{
                            minHeight: '32px',
                            padding: '0 10px',
                            fontSize: 'var(--text-xs)',
                          }}
                          onClick={() => void handleDeleteClick(u)}
                        >
                          <Trash2 size={13} strokeWidth={1.75} aria-hidden="true" />
                          <span>Delete</span>
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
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
          aria-label="Create user"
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
            onSubmit={(e) => {
              e.preventDefault();
              createMut.mutate({
                name: formName,
                email: formEmail,
                password: formPassword,
                role: formRole,
              });
            }}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Create User</h2>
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
              Password
              <input
                type="password"
                className="input"
                required
                minLength={6}
                value={formPassword}
                onChange={(e) => setFormPassword(e.target.value)}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Role
              <select
                className="input"
                value={formRole}
                onChange={(e) => setFormRole(e.target.value as Role)}
              >
                <option value="COACH">COACH</option>
                <option value="TRAINER">TRAINER</option>
                <option value="ADMIN">ADMIN</option>
              </select>
            </label>
            <div style={{ display: 'flex', gap: 'var(--space-2)', justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setCreateOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={createMut.isPending}>
                {createMut.isPending ? 'Creating...' : 'Create'}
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
              gap: 'var(--space-3)',
            }}
            onSubmit={(e) => void handleUpdateSubmit(e)}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Edit User #{editUser.user_id}</h2>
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
              Role (role changes require confirmation)
              <select
                className="input"
                value={formRole}
                onChange={(e) => setFormRole(e.target.value as Role)}
              >
                <option value="COACH">COACH</option>
                <option value="TRAINER">TRAINER</option>
                <option value="ADMIN">ADMIN</option>
              </select>
            </label>
            <div style={{ display: 'flex', gap: 'var(--space-2)', justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setEditUser(null)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary">
                Save
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {resetUser ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Reset password"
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
              maxWidth: '400px',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-3)',
            }}
            onSubmit={(e) => void handleResetSubmit(e)}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Reset Password</h2>
            <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              Set a new bcrypt-hashed password for{' '}
              <strong className="mono">{resetUser.email}</strong>.
            </p>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              New Password
              <input
                type="password"
                className="input"
                required
                minLength={6}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </label>
            <div style={{ display: 'flex', gap: 'var(--space-2)', justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setResetUser(null)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary">
                Reset Password
              </button>
            </div>
          </form>
        </div>
      ) : null}

      <HitlModal
        hitl={pendingHitl}
        onClose={() => setPendingHitl(null)}
        onResolved={(status) => {
          setPendingHitl(null);
          setActionInfo(`Confirmation recorded: ${status}`);
          void queryClient.invalidateQueries({ queryKey: ['admin-users'] });
        }}
      />
    </div>
  );
}
