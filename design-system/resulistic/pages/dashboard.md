# ResuListic Dashboard & Console Overrides (Stages 1, 2, 4)

> **PROJECT:** ResuListic  
> **VERSION:** 2.0 (Teenage Engineering Hardware)  
> **APPLIES TO:** Stage 1 (Resume Intake), Stage 2 (Verified Skills), and Stage 4 (4-in-1 Career Intelligence Console) in `static/index.html`.  
> **PRECEDENCE:** Rules below **override** `design-system/resulistic/MASTER.md` for layout, density, and console-specific telemetry modules. All color, typography, contrast, radius (`0px`–`4px`), focus, and zero-pill/zero-emoji/zero-gradient rules remain inherited from `MASTER.md`.

---

## 1. Layout & Density Overrides

### Global Instrument Frame

- **Max Width:** `1280px` centered on `--bg-canvas` (`#ECEAE4`) with `1px solid var(--border-grid)` structural alignment.
- **Surface Hierarchy:** `--bg-canvas` (`#ECEAE4`) -> `--bg-panel` (`#F5F4F0`) -> `--bg-elevated` (`#FFFFFF`) / `--bg-well` (`#E2DFD7`), separated exclusively by `1px` rules (`--border-grid` or `--border-strong`) and zero blurry shadows.
- **Content Density:** High-clarity instrument telemetry — crisp tabular-mono key-value pairs (`11px` uppercase `--fg-muted` labels paired with `--fg-primary` `tabular-nums` values).

### Stage-Specific Grid Geometry (`1440x900` Desktop)

1. **Stage 1 — Resume Intake Unit:**
   - Single centered hardware module (`max-width: 720px`) inside the `1280px` workspace.
   - Contains: User ID input/display row (`--input-bg`, `--input-border`), dashed `2px` dropzone (`--dropzone-bg`, `--dropzone-border`; switches to `--dropzone-active-bg` / `--dropzone-active-border` on dragover) accepting `.pdf`, `.docx`, `.png`, `.jpg`, `.jpeg` (`<= 10 MB`), flat `0px`-radius progress telemetry bar (`--meter-track-bg` / `--meter-fill-bg`), non-blocking offline Demo Fallback banner (`--status-warn-bg` / `--status-warn-fg` when API is unreachable after `1000ms`), and parsed profile readout well (`--bg-well`).
2. **Stage 2 — Verified Skills Taxonomy Console:**
   - Centered `max-width: 1024px` console.
   - **Top Control Strip:** Live search input, `Select All` / `Clear` ghost triggers, and `live` vs `mock` Assessment Mode Selector (tactile 2-key hardware switch: active mode uses `--tag-active-bg` `#18181B` with `--tag-active-accent` `#FF4D00` indicator bar and `--tag-active-fg` `#F5F4F0` text).
   - **Skill Matrix:** 2-column grid (`High Confidence` / `Medium Confidence` panels) of tactile skill keys (`--tag-radius: 2px`, zero `rounded-full` pills) plus custom skill input + `Add Skill` trigger and selected-count readout (`tabular-nums`).
3. **Stage 4 — 4-in-1 Career Intelligence Console:**
   - **12-Column Grid (`grid-template-columns: repeat(12, minmax(0, 1fr))`, `gap: var(--p-space-4)`):**
     - **Left Rail (`3` columns, sticky):** 4-in-1 Hardware Module Switcher (`01 PERFORMANCE`, `02 DOMAIN`, `03 PATHWAYS`, `04 COMPENSATION`), candidate summary plate (User ID, Grade badge, overall percentage), and `Retake Assessment` secondary trigger.
     - **Main Telemetry Bay (`9` columns):** Renders the active module panel without layout shift.

---

## 2. Stage 4 Module Specifications (Token-Driven)

### Module 01: Test Performance (`performance`)

- **100-Mark Breakdown Strip:** 4-cell horizontal telemetry grid (`OVERALL / 100`, `MCQ / 20`, `MODERATE / 30`, `HARD / 50`) using `--p-text-3xl` `tabular-nums` numerals and `--meter-track-bg` / `--meter-fill-bg` linear bars (`0px` radius).
- **Score Gauge SVG:** Solid arc (`stroke="var(--accent-signal)"`, `stroke-linecap="butt"`, `fill="none"`) over `--meter-track-bg` (`#E2DFD7`) base arc; central `--p-text-4xl` `tabular-nums` score + Grade readout (`--fg-primary`). Zero `#score_gauge_spectral` gradients.
- **Competency Radar SVG:** Concentric `--radar-grid-stroke` (`#D4D0C7`) rings, `--radar-axis-stroke` (`#6E6B63`) radial axes, `--radar-poly-stroke` (`#FF4D00`) data polygon with `--radar-poly-fill` (`rgba(255, 77, 0, 0.16)`) and `--radar-node-fill` (`#18181B`) vertices. Zero `#radar_spectral_glow_static` filters.
- **25-Question Answer Review:** Filter bar (`ALL (25)`, `INCORRECT`, `MCQ (20)`, `CODING (5)`) using rectangular `2px`-radius segmented tabs (`min-height: 44px`). Each review row shows `Q#`, track type, skill label, earned/max marks, pass/fail status (`--status-pass-fg` / `--status-fail-fg`), pedagogical explanation (`--font-body`), and (for coding items) time/space complexity readout + collapsible/dialog code diff (`--editor-bg` `#18181B` well).

### Module 02: Domain Prediction (`domain`)

- **Primary Domain Readout:** `--bg-chassis-dark` (`#18181B`) headline card with `--accent-signal` (`#FF4D00`) predicted domain title, `--fg-inverse` confidence readout (`tabular-nums`), and overall test score index.
- **Probability Distribution Bars:** Sorted horizontal bar list (`--meter-track-bg` track, `--meter-fill-ink` / `--meter-fill-bg` solid bars, `0px` radius).

### Module 03: Career Switch Pathways (`switch`)

- **Pathway Cards:** Grid of target career switch cards displaying domain title, feasibility status tag (`--status-pass-*` / `--status-warn-*` / `--status-info-*`), confidence meter, `Overlap Skills` rectangular chips (`--status-pass-bg` / `--status-pass-fg`), and `Missing Skills` rectangular chips (`--status-warn-bg` / `--status-warn-fg`).

### Module 04: Compensation Intelligence (`salary`)

- **Controls & Gates:** Interactive `experience_tier` selector (`Fresher`, `Mid-Level`, `Senior`, etc.). If `is_unemployed` is true, display an explicit `--status-fail-bg` / `--status-fail-fg` calibration gate notice instead of fabricating an active offer band.
- **Compensation Telemetry:** `--p-text-3xl` `tabular-nums` `predicted_lpa`, `min_lpa`–`max_lpa` range bar, `compensation_tier`, `college_tier` / `college_name`, `domain_baseline_lpa`, and itemized adjustment `factors` table.

---

## 3. Responsive Overrides (`1440x900` & `375x812`)

- **Desktop (`1440x900`):** 12-column Stage 4 console (`3` cols rail + `9` cols telemetry bay); 2-column High/Medium skill matrix in Stage 2; `720px` intake module in Stage 1.
- **Mobile (`375x812`):**
  - All grids collapse to single-column (`grid-template-columns: 1fr`) with `12px` outer horizontal padding and `min-width: 0` on every grid/flex child.
  - **Stage 4 Module Switcher:** Renders at top as a `2x2` segmented grid (`grid-template-columns: repeat(2, minmax(0, 1fr))`, `gap: 4px`) where every switcher key has `min-height: 44px`.
  - **SVG & Table Containment:** Competency Radar & Score Gauge enforce `max-width: 100%; height: auto;` inside the `351px` inner column; wide code/factor blocks scroll internally (`overflow-x: auto`) so `document.documentElement.scrollWidth <= window.innerWidth` holds strictly.
  - **Touch Targets:** Every upload trigger, skill switch, mode selector, filter tab, and review row button meets `min-height: 44px`.
