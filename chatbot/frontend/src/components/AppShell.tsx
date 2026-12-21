import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Bell,
  Inbox,
  Layers3,
  LogOut,
  MailPlus,
  Menu,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  ScrollText,
  Search,
  Sun,
  UserCog,
  UsersRound,
  X,
} from 'lucide-react';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
  type UIEvent,
} from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { fetchHistory, fetchThreads, fetchUnreadCount } from '../lib/api';
import { useAuth } from '../lib/authContext';
import { ShellContext } from '../lib/shellContext';
import { useTheme } from '../lib/themeContext';
import { hasPermission, type Role, type ThreadSummary } from '../lib/types';
import { TrainMateLogo } from './TrainMateLogo';

const SIDEBAR_STORAGE_KEY = 'tm_sidebar_collapsed';

interface AppShellProps {
  children: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const { user, logout, switchRole, sessionExpired, login, dismissExpired } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();

  const [collapsed, setCollapsed] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true';
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const [online, setOnline] = useState(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true,
  );
  const [reauthPassword, setReauthPassword] = useState('');
  const [reauthError, setReauthError] = useState<string | null>(null);
  const [reauthBusy, setReauthBusy] = useState(false);
  const [threadSearch, setThreadSearch] = useState('');
  const [debouncedThreadSearch, setDebouncedThreadSearch] = useState('');
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const profileContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!profileMenuOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (!profileContainerRef.current?.contains(e.target as Node)) {
        setProfileMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setProfileMenuOpen(false);
    };
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [profileMenuOpen]);

  useEffect(() => {
    const onOnline = () => setOnline(true);
    const onOffline = () => setOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  // Lock background scroll and support Escape when mobile drawer is open
  useEffect(() => {
    if (!mobileOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKey);
    };
  }, [mobileOpen]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedThreadSearch(threadSearch.trim());
    }, 300);
    return () => window.clearTimeout(timer);
  }, [threadSearch]);

  const unreadQuery = useQuery({
    queryKey: ['unread-count', user?.user_id, user?.role],
    queryFn: fetchUnreadCount,
    enabled: Boolean(user) && !sessionExpired,
    refetchInterval: 60000,
    refetchIntervalInBackground: false,
  });

  const threadsQuery = useInfiniteQuery({
    queryKey: ['threads', user?.user_id, debouncedThreadSearch],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      fetchThreads({
        cursor: pageParam,
        q: debouncedThreadSearch || undefined,
        limit: 30,
        signal,
      }),
    getNextPageParam: (lastPage) =>
      lastPage.has_more ? (lastPage.next_cursor ?? undefined) : undefined,
    enabled: Boolean(user) && !sessionExpired,
  });

  const threads = useMemo(() => {
    const seen = new Set<string>();
    const out: ThreadSummary[] = [];
    for (const page of threadsQuery.data?.pages ?? []) {
      for (const item of page.threads) {
        if (!seen.has(item.thread_id)) {
          seen.add(item.thread_id);
          out.push(item);
        }
      }
    }
    return out;
  }, [threadsQuery.data?.pages]);

  if (!user) return <>{children}</>;

  const unreadCount = unreadQuery.data?.unread_count ?? 0;
  const activeThreadParam = location.pathname.startsWith('/chat/')
    ? decodeURIComponent(location.pathname.slice('/chat/'.length))
    : new URLSearchParams(location.search).get('thread');

  const handleThreadsScroll = (e: UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    if (
      el.scrollHeight - el.scrollTop - el.clientHeight < 80 &&
      threadsQuery.hasNextPage &&
      !threadsQuery.isFetchingNextPage
    ) {
      void threadsQuery.fetchNextPage();
    }
  };

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, String(next));
      return next;
    });
  };

  const handleNewChat = () => {
    setMobileOpen(false);
    navigate(`/?new=${Date.now()}`);
  };

  const handleSelectThread = (tid: string) => {
    setMobileOpen(false);
    navigate(`/chat/${encodeURIComponent(tid)}`);
  };

  const handleRoleChange = async (role: Role) => {
    if (role !== user.role) {
      await switchRole(role);
    }
  };

  const handleReauth = async (e: FormEvent) => {
    e.preventDefault();
    setReauthError(null);
    setReauthBusy(true);
    try {
      await login(user.email, reauthPassword);
      setReauthPassword('');
    } catch (err) {
      setReauthError(err instanceof Error ? err.message : 'Sign-in failed');
    } finally {
      setReauthBusy(false);
    }
  };

  const navItems = [
    { to: '/', label: 'Chat', icon: MessageSquare, show: true },
    { to: '/cohorts', label: 'Cohorts', icon: Layers3, show: hasPermission(user, 'cohort:read') },
    {
      to: '/trainers',
      label: 'Trainers',
      icon: UsersRound,
      show: hasPermission(user, 'trainer:read'),
    },
    { to: '/inbox', label: 'Coach Inbox', icon: Inbox, show: hasPermission(user, 'email:sync') },
    {
      to: '/compose-email',
      label: 'Send Email',
      icon: MailPlus,
      show: hasPermission(user, 'email:send_simulated'),
    },
    { to: '/users', label: 'Users', icon: UserCog, show: hasPermission(user, 'user:read') },
    { to: '/audit', label: 'Audit Log', icon: ScrollText, show: hasPermission(user, 'audit:read') },
    {
      to: '/notifications',
      label: 'Notifications',
      icon: Bell,
      badge: unreadCount > 0 ? unreadCount : undefined,
      show: hasPermission(user, 'notification:read'),
    },
  ].filter((i) => i.show);

  const initials = user.name
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('');

  const isCollapsedDesktop = collapsed && !mobileOpen;

  return (
    <ShellContext.Provider value={{ openMobileSidebar: () => setMobileOpen(true), online }}>
      <div className="app-shell">
        <div className="ambient-canvas" aria-hidden="true">
          <span className="ambient-orb ambient-orb-teal" />
          <span className="ambient-orb ambient-orb-cyan" />
          <span className="ambient-orb ambient-orb-deep" />
          <span className="ambient-orb ambient-orb-center" />
        </div>
        <a href="#main-content" className="skip-link">
          Skip to content
        </a>

        {mobileOpen ? (
          <div
            className="sidebar-backdrop"
            aria-hidden="true"
            onClick={() => setMobileOpen(false)}
          />
        ) : null}

        {/* Collapsible Sidebar (Desktop) & Slide-in Drawer (Mobile/Tablet) */}
        <aside
          className={`sidebar liquid-glass ${isCollapsedDesktop ? 'collapsed' : ''} ${mobileOpen ? 'mobile-open' : ''}`}
          aria-label="Sidebar navigation"
        >
          {/* Top Row: Clickable Brand + Collapse/Close */}
          <div
            style={{
              display: 'flex',
              flexDirection: isCollapsedDesktop ? 'column' : 'row',
              alignItems: 'center',
              justifyContent: isCollapsedDesktop ? 'center' : 'space-between',
              gap: 'var(--space-2)',
              marginBottom: 'var(--space-3)',
              width: '100%',
            }}
          >
            <Link
              to="/"
              aria-label="TrainMate Home"
              data-tooltip={isCollapsedDesktop ? 'TrainMate Home' : undefined}
              onClick={() => setMobileOpen(false)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                textDecoration: 'none',
                position: 'relative',
              }}
            >
              {isCollapsedDesktop ? (
                <TrainMateLogo compact size={28} />
              ) : (
                <TrainMateLogo size={28} subtitle="Operations" />
              )}
            </Link>

            {mobileOpen ? (
              <button
                type="button"
                className="btn btn-ghost"
                style={{ width: '40px', minHeight: '40px', padding: 0 }}
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
              >
                <X size={16} strokeWidth={1.75} />
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-ghost"
                style={{ width: '34px', minHeight: '34px', padding: 0 }}
                onClick={toggleCollapsed}
                data-tooltip={isCollapsedDesktop ? 'Expand sidebar' : undefined}
                title={isCollapsedDesktop ? 'Expand sidebar' : 'Collapse sidebar'}
                aria-label={isCollapsedDesktop ? 'Expand sidebar' : 'Collapse sidebar'}
              >
                {isCollapsedDesktop ? (
                  <PanelLeftOpen size={16} strokeWidth={1.75} />
                ) : (
                  <PanelLeftClose size={16} strokeWidth={1.75} />
                )}
              </button>
            )}
          </div>

          {/* Compact Primary New Chat Action */}
          <button
            type="button"
            className="sidebar-new-chat"
            onClick={handleNewChat}
            data-tooltip={isCollapsedDesktop ? 'New Chat' : undefined}
            title="New Chat"
            aria-label="New Chat"
            style={{ marginBottom: '12px' }}
          >
            <Plus size={16} strokeWidth={2} aria-hidden="true" />
            {!isCollapsedDesktop ? <span>New Chat</span> : null}
          </button>

          {/* Primary Role-Scoped Links */}
          <nav
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: isCollapsedDesktop ? 'center' : 'stretch',
              gap: '2px',
              width: '100%',
            }}
          >
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/'}
                  data-tooltip={isCollapsedDesktop ? item.label : undefined}
                  title={item.label}
                  aria-label={item.label}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}
                >
                  <span
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '10px',
                      minWidth: 0,
                    }}
                  >
                    <Icon size={16} strokeWidth={1.75} aria-hidden="true" />
                    {!isCollapsedDesktop ? <span className="truncate">{item.label}</span> : null}
                  </span>
                  {!isCollapsedDesktop && item.badge ? (
                    <span
                      className="num"
                      style={{
                        padding: '1px 7px',
                        borderRadius: '999px',
                        background: 'var(--brand)',
                        color: 'var(--ink-on-brand)',
                        fontSize: '11px',
                        fontWeight: 600,
                      }}
                    >
                      {item.badge}
                    </span>
                  ) : null}
                  {isCollapsedDesktop && item.badge ? (
                    <span className="sidebar-badge-dot" aria-hidden="true" />
                  ) : null}
                </NavLink>
              );
            })}
          </nav>

          {/* Conversation History (Expanded only, real backend threads) */}
          {!isCollapsedDesktop ? (
            <div
              onScroll={handleThreadsScroll}
              style={{
                flex: '1 1 auto',
                minHeight: 0,
                overflowY: 'auto',
                marginTop: 'var(--space-4)',
                paddingTop: 'var(--space-3)',
                borderTop: '1px solid var(--border-subtle)',
              }}
            >
              <div
                style={{
                  fontSize: '11px',
                  fontWeight: 600,
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  color: 'var(--ink-muted)',
                  padding: '0 var(--space-2) var(--space-2)',
                }}
              >
                Recent Chats
              </div>
              {threads.length > 0 || threadSearch.trim().length > 0 ? (
                <div style={{ position: 'relative', marginBottom: 'var(--space-2)' }}>
                  <Search
                    size={13}
                    strokeWidth={1.75}
                    aria-hidden="true"
                    style={{
                      position: 'absolute',
                      left: '10px',
                      top: '50%',
                      transform: 'translateY(-50%)',
                      color: 'var(--ink-muted)',
                      pointerEvents: 'none',
                    }}
                  />
                  <input
                    type="search"
                    value={threadSearch}
                    onChange={(e) => setThreadSearch(e.target.value)}
                    placeholder="Search chats"
                    aria-label="Filter recent chats"
                    className="input"
                    style={{
                      minHeight: '32px',
                      paddingLeft: '30px',
                      fontSize: 'var(--text-xs)',
                      background: 'var(--glass-input)',
                      borderColor: 'var(--glass-border)',
                    }}
                  />
                </div>
              ) : null}
              {threads.length === 0 ? (
                <div
                  style={{
                    fontSize: 'var(--text-xs)',
                    color: 'var(--ink-muted)',
                    padding: '4px 10px',
                  }}
                >
                  {threadsQuery.isLoading || threadsQuery.isFetching
                    ? 'Loading...'
                    : debouncedThreadSearch
                      ? 'No matches'
                      : 'No chats yet'}
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                  {threads.map((t) => {
                    const isActive = location.pathname === '/' && activeThreadParam === t.thread_id;
                    return (
                      <button
                        key={t.thread_id}
                        type="button"
                        onClick={() => handleSelectThread(t.thread_id)}
                        onMouseEnter={() => {
                          void queryClient.prefetchQuery({
                            queryKey: ['history', t.thread_id],
                            queryFn: ({ signal }) =>
                              fetchHistory(t.thread_id, { limit: 30, signal }),
                            staleTime: 30_000,
                          });
                        }}
                        onFocus={() => {
                          void queryClient.prefetchQuery({
                            queryKey: ['history', t.thread_id],
                            queryFn: ({ signal }) =>
                              fetchHistory(t.thread_id, { limit: 30, signal }),
                            staleTime: 30_000,
                          });
                        }}
                        className={`sidebar-link sidebar-thread-link ${isActive ? 'active' : ''}`}
                        style={{ fontWeight: isActive ? 600 : 400 }}
                        title={t.title ?? t.thread_id}
                      >
                        <span className="truncate">{t.title || 'Untitled conversation'}</span>
                      </button>
                    );
                  })}
                  {threadsQuery.isFetchingNextPage ? (
                    <div
                      style={{
                        fontSize: 'var(--text-xs)',
                        color: 'var(--ink-muted)',
                        padding: '6px 10px',
                      }}
                    >
                      Loading more...
                    </div>
                  ) : null}
                </div>
              )}
            </div>
          ) : (
            <div style={{ flex: '1 1 auto' }} />
          )}

          {/* User Profile & Role Switcher Footer */}
          <div
            ref={profileContainerRef}
            style={{
              position: 'relative',
              width: '100%',
              paddingTop: 'var(--space-3)',
              borderTop: '1px solid var(--border-subtle)',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-2)',
              alignItems: isCollapsedDesktop ? 'center' : 'stretch',
            }}
          >
            {profileMenuOpen ? (
              <div role="menu" aria-label="Account details" className="profile-popover">
                <div style={{ marginBottom: 'var(--space-2)' }}>
                  <div style={{ fontSize: 'var(--text-sm)', fontWeight: 700 }}>{user.name}</div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    {user.email}
                  </div>
                  <div style={{ marginTop: '6px' }}>
                    <span
                      style={{
                        fontSize: '11px',
                        fontWeight: 600,
                        padding: '2px 8px',
                        borderRadius: '999px',
                        background: 'var(--brand-soft)',
                        color: 'var(--brand)',
                      }}
                    >
                      {user.role}
                    </span>
                  </div>
                </div>

                {user.available_roles.length > 1 ? (
                  <div style={{ marginBottom: 'var(--space-2)' }}>
                    <label
                      htmlFor="popover-role-switch"
                      style={{
                        display: 'block',
                        fontSize: '11px',
                        color: 'var(--ink-muted)',
                        marginBottom: '4px',
                      }}
                    >
                      Switch role
                    </label>
                    <select
                      id="popover-role-switch"
                      className="input"
                      style={{ minHeight: '36px', fontSize: 'var(--text-xs)' }}
                      value={user.role}
                      onChange={(e) => void handleRoleChange(e.target.value as Role)}
                    >
                      {user.available_roles.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : null}

                <button
                  type="button"
                  role="menuitem"
                  className="btn"
                  style={{ width: '100%', minHeight: '36px', justifyContent: 'flex-start' }}
                  onClick={() => {
                    setProfileMenuOpen(false);
                    void logout();
                  }}
                >
                  <LogOut size={14} strokeWidth={1.75} aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              </div>
            ) : null}

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: isCollapsedDesktop ? 'center' : 'space-between',
                gap: 'var(--space-2)',
              }}
            >
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setProfileMenuOpen((prev) => !prev)}
                aria-expanded={profileMenuOpen}
                aria-haspopup="menu"
                aria-label="Account and profile"
                data-tooltip={isCollapsedDesktop ? `${user.name} (${user.role})` : undefined}
                style={{
                  padding: isCollapsedDesktop ? 0 : '4px 6px',
                  width: isCollapsedDesktop ? '44px' : 'auto',
                  minWidth: 0,
                  flex: isCollapsedDesktop ? '0 0 auto' : '1 1 auto',
                  justifyContent: isCollapsedDesktop ? 'center' : 'flex-start',
                  textAlign: 'left',
                }}
              >
                <span
                  aria-hidden="true"
                  style={{
                    width: '32px',
                    height: '32px',
                    borderRadius: '50%',
                    background: 'var(--brand-soft)',
                    color: 'var(--brand)',
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontSize: 'var(--text-xs)',
                    fontWeight: 700,
                    flexShrink: 0,
                  }}
                >
                  {initials || 'TM'}
                </span>
                {!isCollapsedDesktop ? (
                  <div style={{ minWidth: 0 }}>
                    <div
                      className="truncate"
                      style={{ fontSize: 'var(--text-xs)', fontWeight: 600 }}
                    >
                      {user.name}
                    </div>
                    <div style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>{user.role}</div>
                  </div>
                ) : null}
              </button>

              {!isCollapsedDesktop ? (
                <button
                  type="button"
                  className="btn btn-ghost"
                  style={{ width: '44px', padding: 0, flexShrink: 0 }}
                  onClick={() => void logout()}
                  title="Sign out"
                  aria-label="Sign out"
                >
                  <LogOut size={16} strokeWidth={1.75} />
                </button>
              ) : null}
            </div>

            {isCollapsedDesktop ? (
              <button
                type="button"
                className="btn btn-ghost"
                style={{ width: '44px', padding: 0 }}
                onClick={() => void logout()}
                data-tooltip="Sign out"
                title="Sign out"
                aria-label="Sign out"
              >
                <LogOut size={16} strokeWidth={1.75} />
              </button>
            ) : null}
          </div>
        </aside>

        {/* Main Column: Secondary Route Header + Full-Height Content */}
        <div className="workspace-column">
          {location.pathname !== '/' ? (
            <header className="chat-header">
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 'var(--space-2)',
                  minWidth: 0,
                }}
              >
                <button
                  type="button"
                  className="btn btn-ghost mobile-menu-btn"
                  style={{ width: '44px', padding: 0 }}
                  onClick={() => setMobileOpen(true)}
                  aria-label="Open navigation menu"
                >
                  <Menu size={18} strokeWidth={1.75} />
                </button>

                <span style={{ fontWeight: 600, fontSize: 'var(--text-sm)', whiteSpace: 'nowrap' }}>
                  TrainMate Operations
                </span>

                <span
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    fontSize: 'var(--text-xs)',
                    color: online ? 'var(--status-success-fg)' : 'var(--status-warning-fg)',
                    paddingLeft: 'var(--space-2)',
                  }}
                >
                  <span
                    aria-hidden="true"
                    style={{
                      width: '7px',
                      height: '7px',
                      borderRadius: '50%',
                      background: online ? 'var(--brand)' : 'var(--status-warning-fg)',
                    }}
                  />
                  <span>{online ? 'Online' : 'Offline'}</span>
                </span>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                <span
                  style={{
                    fontSize: '11px',
                    fontWeight: 600,
                    padding: '3px 9px',
                    borderRadius: '999px',
                    background: 'var(--glass-secondary)',
                    border: '1px solid var(--glass-border)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  {user.role}
                </span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={theme === 'dark'}
                  className="theme-pill-switch"
                  onClick={toggleTheme}
                  title={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
                  aria-label={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
                >
                  {theme === 'light' ? (
                    <Moon size={14} strokeWidth={1.75} aria-hidden="true" />
                  ) : (
                    <Sun size={14} strokeWidth={1.75} aria-hidden="true" />
                  )}
                  <span>{theme === 'dark' ? 'Dark' : 'Light'}</span>
                </button>
              </div>
            </header>
          ) : null}

          <main id="main-content" className="main-content">
            {children}
          </main>
        </div>

        {/* Session Expired Re-login Modal (preserves chat draft) */}
        {sessionExpired ? (
          <div
            className="modal-backdrop"
            role="dialog"
            aria-modal="true"
            aria-labelledby="reauth-title"
          >
            <div className="modal-dialog">
              <h2 id="reauth-title" style={{ marginTop: 0, fontSize: 'var(--text-lg)' }}>
                Session expired
              </h2>
              <p style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                Sign in again as <strong>{user.email}</strong> to continue without losing your
                draft.
              </p>
              <form
                onSubmit={handleReauth}
                style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}
              >
                <div>
                  <label
                    htmlFor="reauth-password"
                    style={{ display: 'block', fontSize: 'var(--text-xs)', marginBottom: '4px' }}
                  >
                    Password
                  </label>
                  <input
                    id="reauth-password"
                    type="password"
                    className="input"
                    value={reauthPassword}
                    onChange={(e) => setReauthPassword(e.target.value)}
                    required
                    autoFocus
                  />
                </div>
                {reauthError ? (
                  <div
                    role="alert"
                    style={{ color: 'var(--status-danger-fg)', fontSize: 'var(--text-xs)' }}
                  >
                    {reauthError}
                  </div>
                ) : null}
                <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
                  <button
                    type="submit"
                    className="btn btn-primary"
                    style={{ flex: 1 }}
                    disabled={reauthBusy}
                  >
                    {reauthBusy ? 'Signing in...' : 'Resume session'}
                  </button>
                  <button type="button" className="btn" onClick={dismissExpired}>
                    Sign out
                  </button>
                </div>
              </form>
            </div>
          </div>
        ) : null}
      </div>
    </ShellContext.Provider>
  );
}
