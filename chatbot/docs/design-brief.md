# TrainMate Operations Chatbot — Design Brief

## 1. Audience & Primary Tasks

TrainMate Operations Chatbot is a daily-use internal operations console for Cognizant Academy staff. It shares the live TrainMate database and complements the Angular dashboard with a fast, auditable conversational workflow.

### Coaches (`COACH`)
1. **Create & allocate cohorts quickly**: specify cohort metadata or import from Admin intake emails and verify the assigned trainer and 100-point score.
2. **Sync Admin intake emails**: review Admin cohort requests in the Coach inbox, run deterministic intake sync, and inspect per-email outcomes (`CREATED`, `SKIPPED_DUPLICATE`, `REJECTED_INCOMPLETE`, `REJECTED_SENDER`).
3. **Update or cancel own cohorts**: modify skills, dates, or status (`ACTIVE`, `COMPLETED`, `CANCELLED` with confirmation), and reallocate trainers when schedules change.

### Admins (`ADMIN`)
1. **Monitor organization-wide allocation health**: inspect unassigned cohorts, trainer capacity utilization, and live workload distribution.
2. **Handle exceptions safely**: override trainer assignments with an explicit audit reason, toggle trainer availability windows, or delete obsolete cohorts behind Human-in-the-Loop confirmation.
3. **Dispatch Admin intake requests**: send structured cohort requests to Coaches via the simulated Admin mailbox.

### Trainers (`TRAINER`)
1. **Review assigned schedule**: inspect cohorts assigned to them, dates, locations, and trainee counts (strictly read-only).
2. **Track capacity & availability**: view current vs. maximum workload ratio and active availability dates.
3. **Triage mailbox notifications**: review assignment and reassignment alerts and mark notifications read.

---

## 2. Tone & Copy Principles

- **Practical, quiet, trustworthy**: concise operational phrasing; never playful, promotional, or anthropomorphized.
- **Plain labels**: "Sync Admin emails", "Reassign trainer", "3 unassigned cohorts", "Confirm cancellation". Never "AI-powered", "Magic", or "Smart assistant".
- **Actionable states**: empty, loading, rate-limited, offline, and error states state exactly what happened and the next concrete action (for example, "No unprocessed emails in inbox. Ask an Admin to send a cohort request or check back later.").

---

## 3. Visual System & Design Tokens

### Color Palette
- **Restrained Brand Accent**:
  - Light theme: Deep Slate Blue `#1E3A5F` (hover `#162B47`, subtle tint `#EEF3F8`)
  - Dark theme: Steel Slate Blue `#6EA1E5` (hover `#89B4EE`, subtle tint `#1A283A`)
- **Neutrals**:
  - Light surfaces: `#F8FAFC` app canvas, `#FFFFFF` elevated card/panel, `#F1F5F9` subtle surface, `#E2E8F0` borders, `#0F172A` primary ink, `#475569` secondary ink (all >= 4.5:1 AA contrast).
  - Dark surfaces: `#0B111A` app canvas, `#121A26` elevated card/panel, `#192333` subtle surface, `#263449` borders, `#F1F5F9` primary ink, `#94A3B8` secondary ink.
- **Semantic Status Colors (always paired with text label + Lucide icon, never color alone)**:
  - Success / Assigned / Available: `#15803D` (light) / `#4ADE80` (dark)
  - Warning / Pending / At Capacity: `#B45309` (light) / `#FBBF24` (dark)
  - Danger / Cancelled / Destructive / Rejected: `#B91C1C` (light) / `#F87171` (dark)
  - Info / Processing: `#1D4ED8` (light) / `#60A5FA` (dark)

### Typography
- **Primary UI Sans**: `'IBM Plex Sans', system-ui, -apple-system, sans-serif` (`font-display: swap`)
- **Monospace (cohort codes, timestamps, IDs)**: `'JetBrains Mono', ui-monospace, monospace`
- **Type Scale**: `12px`, `14px`, `16px`, `20px`, `24px`, `32px` (with fluid `clamp()` on headings)
- **Tabular Numerals**: `font-variant-numeric: tabular-nums` enforced on all scores, workloads, counts, and timers.
- **Line Length**: message prose capped at `68ch` for comfortable scanning.

### Iconography & Motion
- **Icon Set**: `lucide-react` at a uniform `1.75px` stroke weight (`size={18}` default).
- **Motion**: crisp `150ms–200ms cubic-bezier(0.2, 0, 0, 1)` transitions; disabled entirely under `@media (prefers-reduced-motion: reduce)`.

---

## 4. Layout & Responsiveness (320px to 1920px+)

- **App Shell**:
  - `>= 1024px`: fixed 232px left navigation rail (workspace links, active role badge, conditional role switcher, unread notification badge, theme toggle, sign out) + flexible main column + optional 360px context side drawer for cohort details, 100-point breakdowns, or pending HITL confirmations.
  - `< 1024px`: compact top header + full-width main workspace + persistent bottom navigation bar (`>= 44x44px` touch targets); context drawer becomes a full-screen accessible modal sheet.
- **Mobile-First Composer**: uses `100dvh` and `env(safe-area-inset-bottom)` so the message composer remains pinned above virtual keyboards.
- **Tables & Cards**: tables switch cleanly to stacked cards or sticky-first-column horizontal scroll regions below `640px`. Long cohort codes and emails truncate with native `title` tooltips and `overflow-wrap: anywhere` where expanded.
- **Explicit Anti-Cliché Rules**:
  - No purple-to-blue gradients, glowing orbs, sparkle icons, glassmorphism blurs, mascot avatars, decorative emoji, or marketing hero copy.
