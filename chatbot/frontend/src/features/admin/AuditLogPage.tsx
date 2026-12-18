import { useInfiniteQuery } from '@tanstack/react-query';
import { Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { StatusBadge } from '../../components/StatusBadge';
import { fetchAuditLogs } from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { hasPermission } from '../../lib/types';

export default function AuditLogPage() {
  const { user } = useAuth();
  const [toolFilter, setToolFilter] = useState('');
  const [debouncedTool, setDebouncedTool] = useState('');
  const [actorId, setActorId] = useState('');

  useEffect(() => {
    const id = window.setTimeout(() => setDebouncedTool(toolFilter.trim()), 300);
    return () => window.clearTimeout(id);
  }, [toolFilter]);

  const parsedActor = actorId.trim() ? Number(actorId.trim()) : undefined;
  const validActor =
    parsedActor && Number.isInteger(parsedActor) && parsedActor > 0 ? parsedActor : undefined;

  const auditQuery = useInfiniteQuery({
    queryKey: ['audit-logs', debouncedTool, validActor],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam, signal }) =>
      fetchAuditLogs({
        tool_name: debouncedTool || undefined,
        actor_user_id: validActor,
        limit: 30,
        before_id: pageParam,
        signal,
      }),
    getNextPageParam: (lastPage) =>
      lastPage.has_more ? (lastPage.next_id ?? undefined) : undefined,
    enabled: hasPermission(user, 'audit:read'),
  });

  const logs = auditQuery.data?.pages.flatMap((p) => p.logs ?? []) ?? [];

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
          <h1 style={{ margin: '0 0 4px', fontSize: 'var(--text-xl)' }}>Audit Log</h1>
          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
            Append-only record of mutating tool calls, RBAC denials, and HITL decisions
          </p>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-2)' }}>
          <div style={{ position: 'relative', width: '210px' }}>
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
              aria-label="Filter by tool name"
              placeholder="Filter by tool..."
              value={toolFilter}
              onChange={(e) => setToolFilter(e.target.value)}
              style={{ paddingLeft: '36px' }}
            />
          </div>
          <input
            type="number"
            min={1}
            className="input"
            aria-label="Filter by actor user ID"
            placeholder="Actor ID"
            value={actorId}
            onChange={(e) => setActorId(e.target.value)}
            style={{ width: '110px' }}
          />
        </div>
      </div>

      {auditQuery.isLoading ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          Loading audit entries...
        </div>
      ) : logs.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          No audit log entries match the current filters.
        </div>
      ) : (
        <div className="responsive-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Actor</th>
                <th>Action</th>
                <th>Tool</th>
                <th>Status</th>
                <th>Summary</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((row) => (
                <tr key={row.audit_id}>
                  <td className="num" style={{ fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>
                    {new Date(row.created_at).toLocaleString()}
                  </td>
                  <td style={{ fontSize: 'var(--text-xs)' }}>
                    <strong>{row.actor_name ?? `#${row.actor_user_id}`}</strong> ({row.actor_role})
                  </td>
                  <td className="mono" style={{ fontSize: 'var(--text-xs)' }}>
                    {row.action_type}
                  </td>
                  <td className="mono" style={{ fontSize: 'var(--text-xs)' }}>
                    {row.tool_name}
                  </td>
                  <td>
                    <StatusBadge status={row.result_status} />
                  </td>
                  <td className="mono" style={{ fontSize: '11px', maxWidth: '280px' }}>
                    <span className="truncate" style={{ display: 'block' }}>
                      {JSON.stringify(row.result_summary)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {auditQuery.hasNextPage ? (
        <div style={{ display: 'flex', justifyContent: 'center', marginTop: 'var(--space-4)' }}>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={auditQuery.isFetchingNextPage}
            onClick={() => void auditQuery.fetchNextPage()}
          >
            {auditQuery.isFetchingNextPage ? 'Loading older...' : 'Load older audit entries'}
          </button>
        </div>
      ) : null}
    </div>
  );
}
