import { useEffect, useState } from 'react';
import { ShieldAlert } from 'lucide-react';
import type { HITLRequest } from '../lib/types';
import { StatusBadge } from './StatusBadge';

interface ConfirmationCardProps {
  hitl: HITLRequest;
  onDecide: (hitlId: string, threadId: string, decision: 'APPROVE' | 'REJECT') => Promise<void>;
}

function formatRemaining(expiresAtIso: string): { label: string; expired: boolean } {
  const diffMs = new Date(expiresAtIso).getTime() - Date.now();
  if (Number.isNaN(diffMs) || diffMs <= 0) {
    return { label: 'Expired', expired: true };
  }
  const mins = Math.floor(diffMs / 60000);
  const secs = Math.floor((diffMs % 60000) / 1000);
  return { label: `${mins}m ${String(secs).padStart(2, '0')}s remaining`, expired: false };
}

export function ConfirmationCard({ hitl, onDecide }: ConfirmationCardProps) {
  const [submitting, setSubmitting] = useState<'APPROVE' | 'REJECT' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [remaining, setRemaining] = useState(() => formatRemaining(hitl.expires_at));

  const isPending = hitl.status === 'PENDING' && !remaining.expired;

  useEffect(() => {
    if (hitl.status !== 'PENDING') return;
    const id = window.setInterval(() => {
      setRemaining(formatRemaining(hitl.expires_at));
    }, 1000);
    return () => window.clearInterval(id);
  }, [hitl.expires_at, hitl.status]);

  const handleClick = async (decision: 'APPROVE' | 'REJECT') => {
    setError(null);
    setSubmitting(decision);
    try {
      await onDecide(hitl.hitl_id, hitl.thread_id, decision);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Confirmation failed');
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <section
      className="card"
      aria-label={`Confirmation required: ${hitl.action_name}`}
      style={{
        borderLeft: `3px solid ${
          hitl.destructive ? 'var(--status-danger-border)' : 'var(--brand)'
        }`,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-2)',
          flexWrap: 'wrap',
          marginBottom: 'var(--space-2)',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 'var(--space-2)',
            fontWeight: 700,
            fontSize: 'var(--text-sm)',
          }}
        >
          <ShieldAlert size={16} strokeWidth={1.75} aria-hidden="true" />
          <span>{hitl.action_name}</span>
        </div>
        <StatusBadge
          status={remaining.expired && hitl.status === 'PENDING' ? 'EXPIRED' : hitl.status}
        />
      </div>

      <p
        style={{
          margin: '0 0 var(--space-2)',
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-secondary)',
          lineHeight: 1.5,
        }}
      >
        {hitl.consequence_summary}
      </p>

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 'var(--space-2)',
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-muted)',
          marginBottom: 'var(--space-3)',
        }}
      >
        <span className="mono">Targets: {hitl.target_ids.join(', ')}</span>
        {hitl.status === 'PENDING' ? <span className="num">{remaining.label}</span> : null}
      </div>

      {error ? (
        <div
          role="alert"
          style={{
            color: 'var(--status-danger-fg)',
            fontSize: 'var(--text-xs)',
            marginBottom: 'var(--space-2)',
          }}
        >
          {error}
        </div>
      ) : null}

      {isPending ? (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-2)' }}>
          <button
            type="button"
            className="btn"
            disabled={submitting !== null}
            onClick={() => handleClick('REJECT')}
          >
            {submitting === 'REJECT' ? 'Cancelling...' : 'Cancel'}
          </button>
          <button
            type="button"
            className={hitl.destructive ? 'btn btn-danger' : 'btn btn-primary'}
            style={{ fontWeight: 600 }}
            disabled={submitting !== null}
            onClick={() => handleClick('APPROVE')}
          >
            {submitting === 'APPROVE' ? 'Confirming...' : 'Confirm'}
          </button>
        </div>
      ) : (
        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
          Recorded decision:{' '}
          <strong>
            {remaining.expired && hitl.status === 'PENDING' ? 'EXPIRED' : hitl.status}
          </strong>
        </div>
      )}
    </section>
  );
}
