# TrainMate Chatbot — Before UI Audit & Keyboard Root-Cause Report

**Phase:** BEFORE redesign
**Artifacts:** Screenshots saved in [`docs/ui-audit/before/`](./ui-audit/before/), raw metrics in [`docs/ui-audit/before-metrics.json`](./ui-audit/before-metrics.json).
**Viewports captured:** `320×640`, `360×640`, `390×844`, `430×932`, `768×1024`, `1024×768`, `1440×900`, `1920×1080`, phone landscape `844×390`, and simulated phone keyboard `390×470`.

---

## 1. Summary Metrics (Before Redesign)

| Screen / Viewport | Horizontal Overflow | Visible Logos | Assistant Name Repeats | `"Copy"` Text Buttons | `backdrop-filter` Elements | Gradient Elements | `<14px` Text Nodes | `<16px` Phone Inputs | `<44px` Phone Touch Targets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `signin-1440` | No (`1440`) | **2** | 0 | 0 | **3** | **4** | **3** | 0 | 0 |
| `chat-long-1440` | No (`1440`) | **8** | **7** | **6** | **44** | **5** | **47** | 0 | 0 |
| `chat-long-390` | No (`390`) | **7** | **7** | **6** | **32** | **4** | **35** | **1** (`14px`) | **18** |

---

## 2. Inventory of Issues

### 2.1 Repetition & Excess Copy
- **Logo repeated 7–8 times on Chat** (sidebar + chat header + every assistant message bubble avatar) and **2 times on Sign in** (desktop split panel + login card header).
- **`"TrainMate Assistant"` repeated 7 times** (chat header + above every assistant message in a 12-message conversation).
- **`"Copy"` text button repeated 6 times** (visible on every assistant message).
- **Per-message timestamps and user avatar circles** repeated on every row instead of day separators with hover/focus exact time.
- **Unnecessary promotional/explanatory copy:**
  - Sign in: `"Training Operations, Unified."`, `"Coordinate cohorts, deterministic trainer allocations..."`, `"Role-scoped access · Auditable workflows"`, `"Sign in to access your training operations workspace."`, `"Authorized corporate access only · TrainMate Directory"`.
  - Chat header: `"Operations copilot for cohorts, trainers & allocations"`.
  - Empty state: `"Hello! Welcome to TrainMate."` + `"Your operations assistant is ready. What would you like to manage today?"` + oversized brand mark.
  - Secondary pages: subtitles restating the heading (e.g., `Users` -> `"Manage TrainMate accounts, roles, and password resets"`).

### 2.2 AI-Generated / Over-Decorated Look
- **44 `backdrop-filter` elements** on `chat-long-1440` (32 on mobile) creating heavy frosted-glass layering.
- **4–5 CSS gradients** per screen: `.ambient-orb-*` radial blurs, `linear-gradient` New Chat button, `linear-gradient` Send button.
- **Colored glow shadows** (`--brand-glow`, `0 0 0 3px var(--brand-soft)` focus halos).
- **Split-screen stock photo login card** with dark glass scrim and floating orbs.
- **Large rounded pill composer (`border-radius: 24px`)** and mismatched corner radii (`4px`, `6px`, `7px`, `8px`, `10px`, `14px`, `16px`, `18px`, `20px`, `24px`, `999px`).
- **Decorative icons on every Quick Insights metric card** and repeated circular initials avatars in chat bubbles.

### 2.3 Responsive & Touch Defects
- **18 interactive controls under `44×44px`** on the `390×844` chat screen (header controls, copy buttons, sidebar/drawer links, composer send button at `42×42px`).
- **35–47 text nodes smaller than `14px`** (`11px`–`12px` labels, timestamps, metadata, thread titles).
- **Quick Insights panel always shown on desktop (`>=1200px`)** even when no cohort breakdown or confirmation is open, squeezing chat workspace and duplicating navigation counts.
- **Split desktop/mobile breakpoint at `1200px`** leaves `1024px` laptops without a persistent sidebar.

---

## 3. Confirmed Causes of the Phone Keyboard Problem

Simulated resize `390×844` (composer focused) → `390×470`:
- `textareaFontSize`: **`14px`** (< `16px` triggers automatic zoom-in on iOS Safari focus).
- `lastMsgBottom`: **`691px`** while visible viewport height is **`470px`** (the newest message is pushed **221px below the viewport** behind the keyboard!).

Root causes identified in code:
1. **`index.html` line 5:** viewport meta tag is missing `interactive-widget=resizes-content`.
2. **No `window.visualViewport` sync:** `src/app/App.tsx` does not listen to `visualViewport` `resize`/`scroll` events to update `--app-height` for browsers (notably iOS Safari) that overlay the virtual keyboard instead of shrinking `100dvh`.
3. **`.composer-textarea` (`src/styles/layout.css` line 660):** uses `font-size: var(--text-sm)` (`14px`), causing iOS Safari auto-zoom on focus; `max-height: 180px` is fixed instead of `40%` of visible height.
4. **`.chat-scroll` (`src/styles/layout.css` line 583):** missing `overscroll-behavior: contain` and `min-height: 0` grid row containment; `ChatWorkspace` does not re-scroll to bottom when the virtual viewport shrinks while `nearBottomRef.current` is true.
5. **No `scrollIntoView` on form fields inside dialogs/sheets** when the keyboard opens on mobile.
6. **Dialogs (`UsersPage`, `CohortDetailPage`, `HitlModal`)** are centered floating overlays instead of full-height `--app-height` sheets on `<640px`.

---

## 4. Before Screenshots Captured

Saved under `docs/ui-audit/before/`:
- `signin-{320,360,390,430,768,1024,1440,1920,landscape}.png`
- `chat-empty-{320,360,390,430,768,1024,1440,1920,landscape}.png`
- `chat-long-{320,360,390,430,768,1024,1440,1920,landscape}.png`
- `users-{390,768,1440}.png`
- `cohort-detail-{390,768,1440}.png`
- `inbox-{390,768,1440}.png`
- `notifications-{390,768,1440}.png`
- `history-drawer-390.png`
- `chat-keyboard-390x470.png`
