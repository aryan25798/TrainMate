interface TrainMateLogoProps {
  compact?: boolean;
  size?: number;
}

export function TrainMateLogo({ compact = false, size = 24 }: TrainMateLogoProps) {
  return (
    <span
      data-brand-logo="true"
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 'var(--space-2)',
        userSelect: 'none',
      }}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        aria-hidden="true"
        style={{ flexShrink: 0 }}
      >
        <rect
          width="24"
          height="24"
          rx="6"
          fill="var(--brand-soft)"
          stroke="var(--border-default)"
          strokeWidth="1"
        />
        <path d="M6 7.5H18V9.5H13.25V17H10.75V9.5H6V7.5Z" fill="var(--brand)" />
      </svg>

      {!compact ? (
        <span
          style={{
            fontWeight: 'var(--weight-semibold)',
            fontSize: 'var(--text-base)',
            letterSpacing: '-0.02em',
            color: 'var(--ink-primary)',
            lineHeight: 1,
          }}
        >
          TrainMate
        </span>
      ) : null}
    </span>
  );
}
