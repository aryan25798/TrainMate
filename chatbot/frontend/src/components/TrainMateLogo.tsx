interface TrainMateLogoProps {
  compact?: boolean;
  size?: number;
  subtitle?: string;
  pill?: string;
  onDark?: boolean;
  mono?: boolean;
}

export function TrainMateLogo({
  compact = false,
  size = 28,
  subtitle,
  pill,
  onDark = false,
  mono = false,
}: TrainMateLogoProps) {
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '10px',
        userSelect: 'none',
      }}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 40 40"
        fill="none"
        aria-hidden="true"
        style={{ flexShrink: 0 }}
      >
        <rect
          width="40"
          height="40"
          rx="10"
          fill={mono ? 'rgba(255,255,255,0.08)' : onDark ? '#0D1318' : 'var(--brand-soft)'}
        />
        <rect
          x="0.5"
          y="0.5"
          width="39"
          height="39"
          rx="9.5"
          stroke={onDark ? 'rgba(255,255,255,0.14)' : 'var(--glass-border-strong)'}
        />
        <path
          d="M9 10H15.5L21.5 16H15L9 10Z"
          fill={mono ? 'currentColor' : '#14B8A6'}
          opacity={mono ? 0.8 : 1}
        />
        <path
          d="M9 30H15.5L21.5 24H15L9 30Z"
          fill={mono ? 'currentColor' : '#14B8A6'}
          opacity={mono ? 0.8 : 1}
        />
        <path
          d="M17.5 10H22.5L32 19.5V20.5L22.5 30H17.5L27 20L17.5 10Z"
          fill={mono ? 'currentColor' : 'var(--brand)'}
        />
        <path
          d="M26.5 16.5L32 20L26.5 23.5L24.5 20L26.5 16.5Z"
          fill={mono ? 'currentColor' : '#22D3EE'}
          opacity={mono ? 0.9 : 1}
        />
        <circle cx="13.5" cy="20" r="1.7" fill={mono ? 'currentColor' : '#14B8A6'} />
        <circle cx="18.2" cy="20" r="1.7" fill={mono ? 'currentColor' : 'var(--brand)'} />
        <circle cx="22.4" cy="20" r="1.4" fill={mono ? 'currentColor' : '#22D3EE'} />
      </svg>

      {!compact ? (
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
          <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.15 }}>
            <span
              style={{
                fontWeight: 700,
                fontSize: '15px',
                letterSpacing: '-0.02em',
                color: onDark ? '#f4f4f5' : 'var(--ink-primary)',
              }}
            >
              TrainMate
            </span>
            {subtitle ? (
              <span
                style={{
                  fontSize: '11px',
                  fontWeight: 500,
                  color: onDark ? '#a1a1aa' : 'var(--ink-muted)',
                  letterSpacing: '0.01em',
                }}
              >
                {subtitle}
              </span>
            ) : null}
          </span>
          {pill ? (
            <span
              style={{
                fontSize: '11px',
                fontWeight: 500,
                padding: '2px 8px',
                borderRadius: '999px',
                background: 'rgba(255, 255, 255, 0.08)',
                border: '1px solid rgba(255, 255, 255, 0.14)',
                color: onDark ? '#d4d4d8' : 'var(--ink-secondary)',
              }}
            >
              {pill}
            </span>
          ) : null}
        </span>
      ) : null}
    </span>
  );
}
