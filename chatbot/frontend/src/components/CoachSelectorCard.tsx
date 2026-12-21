import { useMemo, useState } from 'react';
import { Check, Search } from 'lucide-react';
import type { CoachOption } from '../lib/types';

interface CoachSelectorCardProps {
  coaches: CoachOption[];
  onSelect: (promptText: string) => void;
  disabled?: boolean;
}

export function CoachSelectorCard({ coaches, onSelect, disabled = false }: CoachSelectorCardProps) {
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return coaches;
    return coaches.filter(
      (c) => c.name.toLowerCase().includes(q) || c.email.toLowerCase().includes(q),
    );
  }, [coaches, search]);

  const isLocked = disabled || submitted;

  const handleConfirm = () => {
    if (selected === null || isLocked) return;
    setSubmitted(true);
    if (selected === 'unassigned') {
      onSelect('Leave the cohort coach unassigned (leave_unassigned: true).');
      return;
    }
    const chosen = coaches.find((c) => String(c.user_id) === selected);
    if (chosen) {
      onSelect(`Assign Coach ${chosen.name} (user_id: ${chosen.user_id}) as the cohort owner.`);
    }
  };

  return (
    <div
      className="card"
      role="group"
      aria-label="Select cohort owner coach"
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 'var(--space-2)',
        maxWidth: '540px',
        width: '100%',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-2)',
        }}
      >
        <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>Choose cohort owner</div>
        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }} className="num">
          {coaches.length} active {coaches.length === 1 ? 'coach' : 'coaches'}
        </span>
      </div>

      <div style={{ position: 'relative' }}>
        <Search
          size={14}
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
          className="input"
          aria-label="Search coach by name or email"
          placeholder="Search coach by name or email..."
          value={search}
          disabled={isLocked}
          onChange={(e) => setSearch(e.target.value)}
          style={{ paddingLeft: '32px', width: '100%' }}
        />
      </div>

      <div
        role="radiogroup"
        aria-label="Available coaches"
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: '4px',
          maxHeight: '240px',
          overflowY: 'auto',
          paddingRight: '2px',
        }}
      >
        <label
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            padding: '8px 10px',
            borderRadius: 'var(--radius-sm)',
            border:
              selected === 'unassigned'
                ? '1px solid var(--brand)'
                : '1px solid var(--border-subtle)',
            background: selected === 'unassigned' ? 'var(--bg-subtle)' : 'transparent',
            cursor: isLocked ? 'default' : 'pointer',
            fontSize: 'var(--text-xs)',
          }}
        >
          <input
            type="radio"
            name="coach-owner-choice"
            value="unassigned"
            checked={selected === 'unassigned'}
            disabled={isLocked}
            onChange={() => setSelected('unassigned')}
          />
          <span style={{ fontWeight: 500 }}>Leave unassigned</span>
        </label>

        {filtered.length === 0 ? (
          <div
            style={{
              padding: '10px',
              fontSize: 'var(--text-xs)',
              color: 'var(--ink-muted)',
              textAlign: 'center',
            }}
          >
            No matching coaches found.
          </div>
        ) : (
          filtered.map((coach) => {
            const value = String(coach.user_id);
            const isChecked = selected === value;
            return (
              <label
                key={coach.user_id}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '10px',
                  padding: '8px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: isChecked ? '1px solid var(--brand)' : '1px solid var(--border-subtle)',
                  background: isChecked ? 'var(--bg-subtle)' : 'transparent',
                  cursor: isLocked ? 'default' : 'pointer',
                  fontSize: 'var(--text-xs)',
                }}
              >
                <span style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                  <input
                    type="radio"
                    name="coach-owner-choice"
                    value={value}
                    checked={isChecked}
                    disabled={isLocked}
                    onChange={() => setSelected(value)}
                  />
                  <span style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                    <span
                      className="truncate"
                      style={{ fontWeight: 600, fontSize: 'var(--text-xs)' }}
                    >
                      {coach.name}
                    </span>
                    <span className="truncate" style={{ color: 'var(--ink-muted)' }}>
                      {coach.email}
                    </span>
                  </span>
                </span>
                <span className="num" style={{ color: 'var(--ink-secondary)', flexShrink: 0 }}>
                  {coach.cohort_count} {coach.cohort_count === 1 ? 'cohort' : 'cohorts'}
                </span>
              </label>
            );
          })
        )}
      </div>

      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 'var(--space-2)' }}>
        <button
          type="button"
          className="btn btn-primary"
          disabled={isLocked || selected === null}
          onClick={handleConfirm}
          style={{ minHeight: '34px', fontSize: 'var(--text-xs)' }}
        >
          {submitted ? (
            <>
              <Check size={14} strokeWidth={2} aria-hidden="true" />
              <span>Selected</span>
            </>
          ) : (
            <span>Use selected owner</span>
          )}
        </button>
      </div>
    </div>
  );
}
