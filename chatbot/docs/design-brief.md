# TrainMate Operations Chatbot — Design Brief

## 1. Audience & Primary Tasks

TrainMate Operations Chatbot is an internal daily-use operations tool for Cognizant Learning Academy staff. It shares the live TrainMate database and provides a fast, auditable conversational workspace alongside focused operational views.

### Coaches (`COACH`)
1. **Create and allocate cohorts:** review incoming cohort requests, assign eligible trainers, and inspect the 100-point score breakdown.
2. **Sync Admin intake emails:** open the Coach inbox, run deterministic email sync, and verify per-email outcomes (`CREATED`, `SKIPPED_DUPLICATE`, `REJECTED_INCOMPLETE`, `REJECTED_SENDER`).
3. **Update or cancel own cohorts:** edit dates, skills, or status behind confirmation when schedules change.

### Admins (`ADMIN`)
1. **Monitor allocation health:** locate unassigned cohorts and trainers near capacity.
2. **Handle exceptions safely:** override trainer assignments with an audit reason, manage user accounts, or cancel/delete cohorts behind Human-in-the-Loop confirmation.
3. **Send intake requests:** dispatch structured cohort requests to Coaches.

### Trainers (`TRAINER`)
1. **Check assigned cohorts:** review dates, locations, and trainee counts (read-only).
2. **Track workload capacity:** inspect current vs. maximum workload and availability window.
3. **Read notifications:** triage assignment and reassignment alerts.

---

## 2. Tone & Copy Principles

- **Calm, practical, trustworthy.** The interface is a work tool used by staff all day, not a product showcase.
- **Short sentence-case labels:** `Sync Admin emails`, `Reassign trainer`, `3 unassigned cohorts`, `Sign in`. Never marketing slogans, taglines, or words such as `AI-powered`, `copilot`, `smart`, or `magic`.
- **Data over prose:** display codes, counts, dates, names, and statuses directly without sentences restating them.
- **One primary action per view.** Secondary controls are quieter (`btn-ghost` or bordered neutral).
- **Actionable empty and error states:** state what is missing or what failed, give one next action, and include `requestId` in small text on errors.

---

## 3. Repetition Budget

Enforced automatically by `e2e/ui-quality.spec.ts`:

| Element | Allowed | Not allowed |
| --- | --- | --- |
| Logo / product name | Once per screen (in sidebar on `>=640px`, top bar on `<640px`, or once on Sign in) and favicon | Inside message bubbles, cards, empty states, dialogs, footers, or duplicated in mobile drawer |
| Assistant name / avatar | Omitted per message; distinguished by alignment and plain-text treatment | Name, avatar, or badge above every message |
| Timestamps | Day separator (`Today`, `Yesterday`, or date); exact time on hover/focus (`title`) | Time under every message |
| Message actions | Small icon-only copy button with `aria-label`, hover/focus on pointer, reachable on touch | Repeated `"Copy"` text button per message |
| Helper text | Only to prevent mistakes (formats, limits, consequences) | Subtitles restating headings or descriptions under every field |
| Headings | One per section | Headings restating nav labels or taglines |
| Status badges | Only where row values differ | Same role/status badge repeated on every card |
| Any phrase > 3 words | At most twice per screen outside data rows | Repeated disclaimers or helper sentences |

---

## 4. Visual System & Design Rationale

### Color Palette (single tokens file: `src/styles/tokens.css`)
- **Neutral scale:** warm off-white canvas (`#F7F7F5`) and crisp white surfaces (`#FFFFFF`) in light mode; muted charcoal (`#111214`) and elevated slate (`#181A1D`) in dark mode. Warm neutrals reduce glare during long operations shifts better than stark `#000`/`#FFF` or blue-tinted darks.
- **Single accent color:** Forest Teal (`#0F6E56` light / `#34B892` dark). High contrast (`>= 4.5:1` with white/dark ink), calm, and distinct from generic purple/blue AI templates.
- **Semantic status colors (always paired with text or icon):**
  - Success: `#146C43` (light) / `#4ADE80` (dark)
  - Warning: `#9A5B04` (light) / `#FBBF24` (dark)
  - Danger: `#B42318` (light) / `#F87171` (dark)
  - Info: `#1D4ED8` (light) / `#60A5FA` (dark)
- **Zero decorative effects:** no gradients on surfaces or text, no glows, no `backdrop-filter` glass panels, no colored shadows, no emoji, no sparkle/robot/brain imagery.

### Typography
- **Typeface:** `IBM Plex Sans` (`400` regular, `600` semibold) chosen for crisp tabular numerals, high x-height, and readability in dense tables and multi-turn conversations. Monospace (`JetBrains Mono`, `400`) used strictly for cohort codes, IDs, and technical metadata.
- **Scale (px):** `12` (badges/metadata only), `14` (dense UI/table rows), `16` (body, messages, and phone inputs to stop iOS zoom), `20` (section titles), `28` (page titles).
- **Two weights only:** `400` and `600`.
- **Tabular numerals:** `font-variant-numeric: tabular-nums` on all scores, workloads, counts, and dates.
- **Measure:** conversation text capped at `70ch`.

### Shape, Depth & Motion
- **Two corner radii:** `--radius-sm: 6px` (buttons, inputs, badges, messages) and `--radius-md: 10px` (dialogs, bordered cards, tables).
- **Depth via borders and spacing:** `1px solid var(--border-subtle)` and surface stepping instead of drop shadows.
- **Density:** `4px` / `8px` spacing rhythm; compact table rows; generous whitespace around messages.
- **Icons:** `lucide-react`, single `1.75` stroke width, used only for navigation, actions, and status.
- **Motion:** `120ms`–`160ms` functional transitions; disabled under `prefers-reduced-motion: reduce`. No looping decorative animations.

---

## 5. Responsive Layout Architecture

Mobile-first CSS Grid/Flex using `--app-height` (synced to `window.visualViewport`) with `100dvh` fallback so the header, scrollable conversation, and message box adapt cleanly to iOS Safari and Android Chrome on-screen keyboards.

| Tier | Width | Navigation & History | Chat | Context Panel | Tables |
| --- | --- | --- | --- | --- | --- |
| **Phone** | `< 640px` | Compact top bar (`<=52px`) + menu drawer (no duplicate logo) | Single full-width column, in-flow composer at bottom | Full-height sheet (`--app-height`) | Stacked cards with 2–3 key fields |
| **Tablet** | `640–1023px` | Collapsible rail (`64px` / `256px`) | Centered column up to `720px` | Slide-over panel from right | Key columns only |
| **Desktop** | `1024–1439px` | Fixed `260px` sidebar (collapsible to `64px`) | Centered column up to `760px` | Docked panel when opened | Full sticky-header table |
| **Wide** | `>= 1440px` | Same `260px` sidebar | Same `760px` column cap | Docked panel, wider | Full table capped at `1200px` |

- **Touch targets:** minimum `44×44px` with `>= 8px` gap on touch screens.
- **Viewport meta:** `width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content`.
- **Safe areas:** `env(safe-area-inset-top)` on header, `env(safe-area-inset-bottom)` on composer and sheet footers.
