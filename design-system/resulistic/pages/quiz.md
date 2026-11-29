# ResuListic Quiz & Error Recovery Overrides (Stage 3)

> **PROJECT:** ResuListic  
> **VERSION:** 2.0 (Teenage Engineering Hardware)  
> **APPLIES TO:** Stage 3 (Timed 25-Question Assessment Workspace & Error Recovery Fault Console) in `static/index.html`.  
> **PRECEDENCE:** Rules below **override** `design-system/resulistic/MASTER.md` for Stage 3 workspace layout, timer HUD, 3-track hardware key matrix, dark code editor well, and Error Recovery fault panel. All base tokens, contrast ratios, radii (`0px`–`4px`), focus rings, and zero-pill/zero-emoji/zero-gradient rules remain inherited from `MASTER.md`.

---

## 1. Layout & Density Overrides

### Assessment Workspace (`1440x900` Desktop)

- **Max Width:** `1280px` centered on `--bg-canvas` (`#ECEAE4`).
- **Top Sticky Timer HUD:** Full-width instrument strip (`1px solid var(--border-strong)`, `--bg-panel` surface) displaying:
  - Session ID (`tabular-nums`, `--font-mono`, `--fg-muted`) & Mode Tag (`LIVE` / `MOCK` / `DEMO`, `2px` radius)
  - Progress Telemetry (`ANSWERED X / 25`, `tabular-nums`, flat `0px`-radius progress meter `--meter-track-bg` / `--meter-fill-bg`)
  - Drift-proof 120-minute Countdown Clock (`tabular-nums`, `--p-text-xl`) computed from `expires_at`
  - Primary `Submit Assessment` trigger (`--btn-primary-bg` `#FF4D00`, `--btn-primary-fg` `#18181B`)
- **12-Column Assessment Grid (`grid-template-columns: repeat(12, minmax(0, 1fr))`, `gap: var(--p-space-4)`):**
  - **Left Rail (`3` columns, sticky):** 3-Track 25-Key Hardware Matrix Sidebar.
  - **Active Question & Editor Bay (`9` columns):** Active MCQ stem + option switches OR Coding problem prompt + `#18181B` Code Editor Well + `/api/evaluate` execution output.

---

## 2. Stage 3 Component Specifications (Token-Driven)

### 2.1 Drift-Proof Countdown Timer States

| Remaining Time | Background Token | Foreground Token | Border Token | Behavior |
|---|---|---|---|---|
| `> 15:00` (Normal) | `--timer-bg` (`#E2DFD7`) | `--timer-fg` (`#18181B`) | `--timer-border` (`#18181B`) | Standard `tabular-nums` readout |
| `<= 15:00` (Warning) | `--timer-warn-bg` (`#FEF7E0`) | `--timer-warn-fg` (`#854D0E`) | `--status-warn-fg` (`#854D0E`) | High-visibility amber alert state |
| `<= 05:00` (Urgent) | `--timer-urgent-bg` (`#FDECEC`) | `--timer-urgent-fg` (`#B91C1C`) | `--status-fail-fg` (`#B91C1C`) | Critical red readout; auto-submits at `00:00` |

### 2.2 3-Track 25-Key Hardware Matrix

Organized into three explicit hardware tracks matching the 100-mark evaluation schema:
1. **Track 01 — MCQ (`Q1–Q20`, `1M` each = `20M`):** `5 x 4` grid of tactile numeric keys.
2. **Track 02 — MODERATE CODING (`Q21–Q23`, `10M` each = `30M`):** `3`-key row.
3. **Track 03 — HARD CODING (`Q24–Q25`, `25M` each = `50M`):** `2`-key row.

**Keycap States (`--key-radius: 2px`, zero `rounded-full`):**
- **Unanswered:** `--key-bg` (`#FFFFFF`), `--key-fg` (`#18181B`), `1px solid var(--key-border)` (`#6E6B63`).
- **Answered:** `--key-done-bg` (`#18181B`), `--key-done-fg` (`#F5F4F0`), `1px solid var(--border-strong)`.
- **Current Active Key:** `--key-curr-bg` (`#FF4D00`), `--key-curr-fg` (`#18181B`), `2px solid var(--key-curr-border)` (`#18181B`).

### 2.3 MCQ Options & Persistence

- **MCQ Option Rows:** Full-width rectangular blocks (`--p-radius-xs: 2px`, `min-height: 44px`, `1px solid var(--border-control)`). Prefix key (`A`, `B`, `C`, `D`) in `--font-mono`; selected option switches to `--tag-active-bg` (`#18181B`) with `--accent-signal` (`#FF4D00`) prefix key and `--fg-inverse` (`#F5F4F0`) text.
- **Autosave & Paste Policy:** Answers, code drafts, and evaluation results persist continuously to `localStorage` under `resulistic_assessment_state_<session_id>` and are purged via `localStorage.removeItem` upon submission. **Never block clipboard paste or keyboard tab editing.**

### 2.4 Code Editor Well & Live Judge Feedback

- **Dark Chassis Well:** `--editor-bg` (`#18181B`), `--editor-gutter-bg` (`#222226`), `--editor-fg` (`#F5F4F0`), `--editor-gutter-fg` (`#A1A1AA`), `1px solid var(--editor-border)`, `--editor-radius: 4px`.
- **Typography:** `--font-code` (`JetBrains Mono` / `IBM Plex Mono` / `Fira Code`), `14px` desktop (`13px` mobile), `line-height: 1.55`, internal `overflow-x: auto`.
- **Judge Telemetry:** `Run & Evaluate` trigger calls `POST /api/evaluate` (`{ user_id, question_id, code, problem_description, mock }`). Renders pass/fail status (`--status-pass-dark-fg` `#4ADE80` / `--status-fail-dark-fg` `#F87171`), score (`tabular-nums`), time complexity, and feedback inside `--editor-gutter-bg` (`#222226`).
- **Focus Ring:** Dark-surface focus MUST use `outline: 2px solid var(--focus-ring-dark)` (`#FF4D00`) with `2px` offset.

### 2.5 Error Recovery Fault Console (404 / Generation Failure)

When `POST /api/start-test` fails with an API/server error (or session cannot be found/created), render a dedicated hardware fault unit instead of leaving the candidate stranded:

- **Container:** `max-width: 896px` centered `--fault-bg` (`#18181B`) chassis with `--fault-radius: 4px`, `1px solid var(--border-strong)`, and `--fault-accent` (`#FF4D00`) fault header bar (`FAULT // TEST GENERATION FAILED` + HTTP status numeral in `--p-text-4xl` `tabular-nums`).
- **Diagnostic Table (`--fault-panel-bg` `#222226`, `1px solid var(--fault-rule)`):** 2-column monospace table displaying `HTTP STATUS`, `USER ID`, `SESSION ID`, `SELECTED SKILLS`, and `DIAGNOSTIC REASON` using `--fault-fg` (`#F5F4F0`) and `--fault-muted` (`#A1A1AA` — `6.91:1` AA on `#18181B`).
- **Three Actionable Recovery Triggers (`min-height: 44px`, zero `rounded-full`, zero emojis, geometric SVGs only):**
  1. `Retry Test Generation` (Primary `--btn-primary-bg` `#FF4D00` / `--btn-primary-fg` `#18181B`)
  2. `Select Alternate Skills` (Secondary hardware trigger returning to Stage 2)
  3. `Upload New Resume` (Ghost/Secondary hardware trigger returning to Stage 1)

---

## 3. Responsive Overrides (`1440x900` & `375x812`)

- **Desktop (`1440x900`):** 12-column split (`3` cols sticky 3-track sidebar + `9` cols active question/editor); Error Recovery diagnostics render as a 2-column table with horizontal 3-button action bar.
- **Mobile (`375x812`):**
  - **Sidebar -> Quick-Scrubber:** The 3-track sidebar hides below `1024px` and is replaced by a compact horizontal `overflow-x: auto` quick-scrubber bar at the top of the question area with `min-width: 44px; min-height: 44px;` tactile keys.
  - **Timer HUD:** Wraps cleanly into two compact rows within `351px` inner width without clipping or overflowing `375px`.
  - **Code Editor & Error Recovery:** Editor drops to `font-size: 13px` with internal `overflow-x: auto`; Error Recovery diagnostic grid and 3 recovery buttons stack vertically (`1fr`) with `min-height: 44px` and zero horizontal overflow (`scrollWidth <= innerWidth`).
