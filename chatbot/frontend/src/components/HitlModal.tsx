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
    <div className="dialog-backdrop" role="dialog" aria-modal="true" aria-label={hitl.action_name}>
      <div className="dialog-sheet">
        <div className="dialog-header">
          <h2 style={{ margin: 0, fontSize: 'var(--text-base)' }}>{hitl.action_name}</h2>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            aria-label="Close confirmation dialog"
            onClick={onClose}
          >
            <X size={18} strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>
        <div className="dialog-body">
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
    </div>
  );
}
