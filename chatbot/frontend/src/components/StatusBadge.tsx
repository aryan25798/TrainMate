import { AlertCircle, CheckCircle2, Clock, Info, XCircle } from 'lucide-react';

interface StatusBadgeProps {
  status: string;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const norm = status.toUpperCase();

  let bg = 'var(--bg-subtle)';
  let fg = 'var(--ink-secondary)';
  let border = 'var(--border-default)';
  let Icon = Info;

  if (
    ['ASSIGNED', 'ACTIVE', 'COMPLETED', 'CREATED', 'EXECUTED', 'AVAILABLE', 'APPROVED'].includes(
      norm,
    )
  ) {
    bg = 'var(--status-success-bg)';
    fg = 'var(--status-success-fg)';
    border = 'var(--status-success-border)';
    Icon = CheckCircle2;
  } else if (['PENDING', 'PROCESSING', 'SKIPPED_DUPLICATE', 'AT_CAPACITY'].includes(norm)) {
    bg = 'var(--status-warning-bg)';
    fg = 'var(--status-warning-fg)';
    border = 'var(--status-warning-border)';
    Icon = Clock;
  } else if (
    [
      'CANCELLED',
      'REJECTED',
      'REJECTED_SENDER',
      'REJECTED_INCOMPLETE',
      'FAILED',
      'EXPIRED',
      'UNAVAILABLE',
    ].includes(norm)
  ) {
    bg = 'var(--status-danger-bg)';
    fg = 'var(--status-danger-fg)';
    border = 'var(--status-danger-border)';
    Icon = XCircle;
  } else if (norm === 'UNASSIGNED') {
    bg = 'var(--status-warning-bg)';
    fg = 'var(--status-warning-fg)';
    border = 'var(--status-warning-border)';
    Icon = AlertCircle;
  }

  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '5px',
        padding: '2px 8px',
        borderRadius: 'var(--radius-sm)',
        backgroundColor: bg,
        color: fg,
        border: `1px solid ${border}`,
        fontSize: 'var(--text-xs)',
        fontWeight: 600,
        whiteSpace: 'nowrap',
      }}
    >
      <Icon size={13} strokeWidth={1.75} aria-hidden="true" />
      <span>{norm}</span>
    </span>
  );
}
