import { useEffect } from 'react';
import { X } from 'lucide-react';
import { confirmHitlRequest } from '../lib/api';
import type { HITLRequest } from '../lib/types';
import { ConfirmationCard } from './ConfirmationCard';

interface HitlModalProps {
  hitl: HITLRequest | null;
  onClose: () => void;
  onResolved: (status: string) => void;
}

export function HitlModal({ hitl, onClose, onResolved }: HitlModalProps) {
  useEffect(() => {
    if (!hitl) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [hitl, onClose]);

  if (!hitl) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={hitl.action_name}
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
      <div style={{ width: '100%', maxWidth: '540px', position: 'relative' }}>
        <button
          type="button"
          className="btn btn-ghost"
          aria-label="Close confirmation dialog"
          onClick={onClose}
          style={{
            position: 'absolute',
            top: '8px',
            right: '8px',
            minHeight: '32px',
            padding: '0 8px',
            zIndex: 2,
          }}
        >
          <X size={16} strokeWidth={1.75} aria-hidden="true" />
        </button>
        <ConfirmationCard
          hitl={hitl}
          onDecide={async (hitlId, threadId, decision) => {
            const res = await confirmHitlRequest({
              hitl_id: hitlId,
              thread_id: threadId,
              decision,
            });
            onResolved(res.status);
          }}
        />
      </div>
    </div>
  );
}
