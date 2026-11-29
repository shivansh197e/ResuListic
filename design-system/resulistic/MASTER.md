# ResuListic Design System — Teenage Engineering Hardware (v2.0)

> **PRECEDENCE RULE:** When building a specific stage or view, first check `design-system/resulistic/pages/[page-name].md` (`dashboard.md` for Stages 1, 2, 4; `quiz.md` for Stage 3 & Error Recovery). Page rules **override** this Master specification where explicitly stated; for all other tokens, typography, contrast, and component rules, follow this document strictly.

---

**Project:** ResuListic  
**Version:** 2.0 (Teenage Engineering Hardware + Ponytail Single-Source Architecture)  
**Target Shell:** `static/index.html` (`< 1,600` lines, `< 85 KB`, zero `@babel/standalone`, zero Tailwind Play CDN)  
**Brand Assets:** `static/logo-mark.svg`, `static/logo-master.svg`, `static/logo-lockup.svg`, `favicon.svg`  
**Scope Boundary:** `frontend/` remains untouched.

---

## 1. Visual Identity & Physical Metaphor

ResuListic is styled as a precision **Teenage Engineering Hardware Instrument Console** — a matte stone/putty chassis (`#ECEAE4`) housing crisp elevated instrument panels (`#F5F4F0`, `#FFFFFF`), recessed telemetry wells (`#E2DFD7`), high-contrast charcoal ink (`#18181B`), `1px` architectural grid rules (`#D4D0C7`, `#18181B`), and **Signal Orange (`#FF4D00`)** reserved deliberately for active states, primary triggers, and live telemetry indicators.

- **Canvas & Surfaces:** Matte stone/putty (`#ECEAE4`) with flat `#F5F4F0` panels, `#FFFFFF` elevated controls, `#E2DFD7` recessed wells, and `#18181B` / `#222226` dark hardware sub-chassis for code execution and fault diagnostics.
- **Tactile Geometry:** Strict `0px` to `4px` border-radius ceiling (`0px`, `2px`, `3px`, `4px`). Zero `rounded-full` pills.
- **Zero Visual Noise:** Zero rainbow/spectral gradients, zero blurry box-shadows (`blur > 0`), zero `backdrop-filter: blur(...)`, zero decorative animations, and zero raw emojis.

---

## 2. Three-Layer CSS Custom Property System

All styling MUST reference Semantic (`Layer 2`) or Component (`Layer 3`) CSS variables backed by the Primitive (`Layer 1`) palette below. **Never hardcode raw hex values inside components.**

```css
/* ==========================================================================
   RESULISTIC DESIGN TOKENS — TEENAGE ENGINEERING HARDWARE SYSTEM (v2.0)
   3-Layer Architecture: Primitive -> Semantic -> Component
   WCAG 2.1 AA Verified (>= 4.5:1 all text, >= 3.0:1 all interactive borders)
   ========================================================================== */

:root {
  /* ------------------------------------------------------------------------
     LAYER 1: PRIMITIVE TOKENS (Raw Physical & Typographic Values)
     ------------------------------------------------------------------------ */
  /* Putty / Stone & Charcoal Neutrals */
  --p-stone-50:  #FFFFFF;
  --p-stone-100: #F5F4F0;
  --p-stone-200: #ECEAE4;
  --p-stone-300: #E2DFD7;
  --p-stone-400: #D4D0C7;
  --p-stone-600: #6E6B63;
  --p-zinc-400:  #A1A1AA;
  --p-zinc-600:  #52525B;
  --p-zinc-700:  #3F3F46;
  --p-zinc-850:  #222226;
  --p-zinc-900:  #18181B;

  /* Signal Orange Ramp */
  --p-orange-50:  #FFF0E8;
  --p-orange-400: #FF6624;
  --p-orange-500: #FF4D00;
  --p-orange-700: #B83700;
  --p-orange-750: #B03400;

  /* Industrial Status Ramp */
  --p-green-50:   #E6F4EA;
  --p-green-200:  #86EFAC;
  --p-green-400:  #4ADE80;
  --p-green-800:  #166534;

  --p-amber-50:   #FEF7E0;
  --p-amber-200:  #FDE047;
  --p-amber-400:  #FACC15;
  --p-amber-800:  #854D0E;

  --p-red-50:     #FDECEC;
  --p-red-200:    #FCA5A5;
  --p-red-400:    #F87171;
  --p-red-700:    #B91C1C;

  --p-blue-50:    #E8F0FE;
  --p-blue-200:   #93C5FD;
  --p-blue-400:   #60A5FA;
  --p-blue-700:   #1D4ED8;

  /* Typography Primitives */
  --p-font-mono: 'JetBrains Mono', 'IBM Plex Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  --p-font-sans: 'IBM Plex Sans', 'Inter', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;

  --p-text-2xs: 0.6875rem; /* 11px — hardware micro-labels */
  --p-text-xs:  0.75rem;   /* 12px — telemetry, badges, captions */
  --p-text-sm:  0.875rem;  /* 14px — dense UI controls & body-sm */
  --p-text-base: 1rem;     /* 16px — primary body & question text */
  --p-text-lg:  1.125rem;  /* 18px — panel section headings */
  --p-text-xl:  1.25rem;   /* 20px — view subheadings */
  --p-text-2xl: 1.5rem;    /* 24px — primary stage headers */
  --p-text-3xl: 1.875rem;  /* 30px — KPI readouts */
  --p-text-4xl: 2.25rem;   /* 36px — fault / hero display numerals */

  --p-leading-none:   1;
  --p-leading-tight:  1.2;
  --p-leading-snug:   1.35;
  --p-leading-normal: 1.5;
  --p-leading-relaxed: 1.6;

  /* Spacing Scale (4px / 8px Industrial Grid) */
  --p-space-0: 0;
  --p-space-1: 0.25rem;  /* 4px */
  --p-space-2: 0.5rem;   /* 8px */
  --p-space-3: 0.75rem;  /* 12px */
  --p-space-4: 1rem;     /* 16px */
  --p-space-5: 1.25rem;  /* 20px */
  --p-space-6: 1.5rem;   /* 24px */
  --p-space-8: 2rem;     /* 32px */
  --p-space-12: 3rem;    /* 48px */

  /* Radii Primitives (STRICT 0px-4px Ceiling — ZERO rounded-full) */
  --p-radius-none: 0px;
  --p-radius-xs:   2px;
  --p-radius-sm:   3px;
  --p-radius-md:   4px;

  /* Borders & Motion (Zero Blurry Shadows) */
  --p-border-1: 1px;
  --p-border-2: 2px;
  --p-shadow-none: none;
  --p-duration-snap: 80ms;
  --p-duration-fast: 140ms;

  /* ------------------------------------------------------------------------
     LAYER 2: SEMANTIC TOKENS (Role & Contrast-Verified Meaning)
     ------------------------------------------------------------------------ */
  /* Surfaces */
  --bg-canvas:        var(--p-stone-200); /* #ECEAE4 */
  --bg-panel:         var(--p-stone-100); /* #F5F4F0 */
  --bg-elevated:      var(--p-stone-50);  /* #FFFFFF */
  --bg-well:          var(--p-stone-300); /* #E2DFD7 */
  --bg-chassis-dark:  var(--p-zinc-900);  /* #18181B */
  --bg-chassis-panel: var(--p-zinc-850);  /* #222226 */

  /* Ink / Foreground */
  --fg-primary:       var(--p-zinc-900);    /* #18181B (13.3-17.7:1) */
  --fg-muted:         var(--p-zinc-600);    /* #52525B (5.8-7.7:1) */
  --fg-inverse:       var(--p-stone-100);   /* #F5F4F0 (16.1:1 on #18181B) */
  --fg-inverse-muted: var(--p-zinc-400);    /* #A1A1AA (6.91:1 on #18181B) */
  --fg-accent:        var(--p-orange-750);  /* #B03400 (>=4.73:1 on ALL light surfaces) */

  /* Signal Orange Interactive Accent */
  --accent-signal:       var(--p-orange-500); /* #FF4D00 */
  --accent-signal-hover: var(--p-orange-400); /* #FF6624 (6.06:1 w/ #18181B) */
  --accent-signal-fg:    var(--p-zinc-900);   /* #18181B (5.33:1 on #FF4D00) */
  --accent-signal-tint:  var(--p-orange-50);  /* #FFF0E8 */

  /* Rules & Boundaries */
  --border-grid:    var(--p-stone-400); /* #D4D0C7 — grid lines & seams */
  --border-control: var(--p-stone-600); /* #6E6B63 — >=4.0:1 UI control edges */
  --border-strong:  var(--p-zinc-900);  /* #18181B — structural chassis frame */
  --border-dark:    var(--p-zinc-700);  /* #3F3F46 — dark chassis internal rules */

  /* Status Semantics (Light Surfaces >= 4.86:1, Dark Surfaces >= 6.40:1) */
  --status-pass-fg:       var(--p-green-800);
  --status-pass-bg:       var(--p-green-50);
  --status-pass-border:   var(--p-green-200);
  --status-pass-dark-fg:  var(--p-green-400);

  --status-warn-fg:       var(--p-amber-800);
  --status-warn-bg:       var(--p-amber-50);
  --status-warn-border:   var(--p-amber-200);
  --status-warn-dark-fg:  var(--p-amber-400);

  --status-fail-fg:       var(--p-red-700);
  --status-fail-bg:       var(--p-red-50);
  --status-fail-border:   var(--p-red-200);
  --status-fail-dark-fg:  var(--p-red-400);

  --status-info-fg:       var(--p-blue-700);
  --status-info-bg:       var(--p-blue-50);
  --status-info-border:   var(--p-blue-200);

  /* Focus Outline */
  --focus-ring-color: var(--p-zinc-900);
  --focus-ring-dark:  var(--p-orange-500);
  --focus-ring-width: 2px;
  --focus-ring-offset: 2px;

  /* Typography Semantics */
  --font-display: var(--p-font-mono);
  --font-body:    var(--p-font-sans);
  --font-code:    var(--p-font-mono);

  /* ------------------------------------------------------------------------
     LAYER 3: COMPONENT TOKENS (Hardware Instrument Modules)
     ------------------------------------------------------------------------ */
  /* Top Instrument Bar & Stepper */
  --nav-bg:         var(--bg-panel);
  --nav-border:     var(--border-strong);
  --nav-height:     3.5rem; /* 56px */
  --led-radius:     var(--p-radius-none); /* Square SMD hardware LED */
  --led-online-bg:  var(--status-pass-fg);
  --led-demo-bg:    var(--accent-signal);

  --stepper-bg:           var(--bg-canvas);
  --stepper-item-bg:      var(--bg-panel);
  --stepper-item-fg:      var(--fg-muted);
  --stepper-item-border:  var(--border-grid);
  --stepper-active-bg:    var(--bg-chassis-dark);
  --stepper-active-fg:    var(--fg-inverse);
  --stepper-active-num:   var(--accent-signal);
  --stepper-done-bg:      var(--status-pass-bg);
  --stepper-done-fg:      var(--status-pass-fg);
  --stepper-done-border:  var(--status-pass-fg);
  --stepper-radius:       var(--p-radius-xs);

  /* Hardware Keycap Buttons */
  --btn-radius:             var(--p-radius-xs);
  --btn-font:               var(--font-display);
  --btn-primary-bg:         var(--accent-signal);
  --btn-primary-fg:         var(--accent-signal-fg);
  --btn-primary-hover-bg:   var(--accent-signal-hover);
  --btn-primary-active-bg:  var(--bg-chassis-dark);
  --btn-primary-active-fg:  var(--accent-signal);
  --btn-primary-border:     var(--border-strong);

  --btn-secondary-bg:       var(--bg-elevated);
  --btn-secondary-fg:       var(--fg-primary);
  --btn-secondary-hover-bg: var(--bg-well);
  --btn-secondary-border:   var(--border-strong);

  --btn-ghost-bg:           transparent;
  --btn-ghost-fg:           var(--fg-primary);
  --btn-ghost-hover-bg:     var(--bg-well);
  --btn-ghost-border:       var(--border-control);

  --btn-disabled-bg:        var(--bg-well);
  --btn-disabled-fg:        var(--fg-muted);
  --btn-disabled-border:    var(--border-grid);

  /* Instrument Panels & Cards */
  --panel-bg:            var(--bg-panel);
  --panel-elevated-bg:   var(--bg-elevated);
  --panel-well-bg:       var(--bg-well);
  --panel-border:        var(--border-grid);
  --panel-border-strong: var(--border-strong);
  --panel-radius:        var(--p-radius-md);
  --panel-padding:       var(--p-space-5);

  /* Inputs & Dropzone */
  --input-bg:             var(--bg-elevated);
  --input-fg:             var(--fg-primary);
  --input-placeholder:    var(--fg-muted);
  --input-border:         var(--border-control);
  --input-focus-border:   var(--border-strong);
  --input-radius:         var(--p-radius-xs);

  --dropzone-bg:            var(--bg-panel);
  --dropzone-border:        var(--border-control);
  --dropzone-active-bg:     var(--accent-signal-tint);
  --dropzone-active-border: var(--accent-signal);
  --dropzone-radius:        var(--p-radius-md);

  /* Skill Tags / Tactile Switches */
  --tag-bg:            var(--bg-elevated);
  --tag-fg:            var(--fg-primary);
  --tag-border:        var(--border-control);
  --tag-active-bg:     var(--bg-chassis-dark);
  --tag-active-fg:     var(--fg-inverse);
  --tag-active-accent: var(--accent-signal);
  --tag-radius:        var(--p-radius-xs);

  /* Quiz Timer & 3-Track Matrix Keys */
  --timer-bg:          var(--bg-well);
  --timer-fg:          var(--fg-primary);
  --timer-border:      var(--border-strong);
  --timer-warn-bg:     var(--status-warn-bg);
  --timer-warn-fg:     var(--status-warn-fg);
  --timer-urgent-bg:   var(--status-fail-bg);
  --timer-urgent-fg:   var(--status-fail-fg);

  --key-bg:            var(--bg-elevated);
  --key-fg:            var(--fg-primary);
  --key-border:        var(--border-control);
  --key-curr-bg:       var(--accent-signal);
  --key-curr-fg:       var(--accent-signal-fg);
  --key-curr-border:   var(--border-strong);
  --key-done-bg:       var(--bg-chassis-dark);
  --key-done-fg:       var(--fg-inverse);
  --key-radius:        var(--p-radius-xs);

  /* Code Editor & Fault Recovery Chassis */
  --editor-bg:         var(--bg-chassis-dark);
  --editor-gutter-bg:  var(--bg-chassis-panel);
  --editor-fg:         var(--fg-inverse);
  --editor-gutter-fg:  var(--fg-inverse-muted);
  --editor-accent:     var(--accent-signal);
  --editor-border:     var(--border-strong);
  --editor-radius:     var(--p-radius-md);

  --fault-bg:          var(--bg-chassis-dark);
  --fault-panel-bg:    var(--bg-chassis-panel);
  --fault-fg:          var(--fg-inverse);
  --fault-muted:       var(--fg-inverse-muted);
  --fault-accent:      var(--accent-signal);
  --fault-rule:        var(--border-dark);
  --fault-radius:      var(--p-radius-md);

  /* Telemetry Meters, Gauges & Radar */
  --meter-track-bg:    var(--bg-well);
  --meter-fill-bg:     var(--accent-signal);
  --meter-fill-pass:   var(--status-pass-fg);
  --meter-fill-ink:    var(--bg-chassis-dark);
  --meter-radius:      var(--p-radius-none);

  --radar-grid-stroke: var(--border-grid);
  --radar-axis-stroke: var(--border-control);
  --radar-poly-stroke: var(--accent-signal);
  --radar-poly-fill:   rgba(255, 77, 0, 0.16);
  --radar-node-fill:   var(--bg-chassis-dark);

  /* Dialog & Toast */
  --dialog-bg:         var(--bg-panel);
  --dialog-border:     var(--border-strong);
  --dialog-backdrop:   rgba(24, 24, 27, 0.72);
  --dialog-radius:     var(--p-radius-md);

  --toast-bg:          var(--bg-chassis-dark);
  --toast-fg:          var(--fg-inverse);
  --toast-border:      var(--border-strong);
  --toast-radius:      var(--p-radius-xs);
}
```

---

## 3. WCAG 2.1 AA Contrast Matrix

Every foreground/background pairing and interactive control boundary is verified against WCAG 2.1 AA (`>= 4.5:1` for normal text, `>= 3.0:1` for UI control boundaries).

| Foreground | Background | Ratio | WCAG Status | Rule / Usage Verdict |
|---|---|---|---|---|
| `#18181B` (Charcoal Ink) | `#ECEAE4` (Canvas) | **14.73:1** | AAA | Primary body & heading ink on canvas |
| `#18181B` (Charcoal Ink) | `#F5F4F0` (Panel) | **16.10:1** | AAA | Primary ink on instrument panels |
| `#18181B` (Charcoal Ink) | `#FFFFFF` (Elevated) | **17.72:1** | AAA | Primary ink on elevated inputs & cards |
| `#18181B` (Charcoal Ink) | `#E2DFD7` (Well) | **13.30:1** | AAA | Primary ink on recessed wells |
| `#52525B` (Muted Ink) | `#ECEAE4` (Canvas) | **6.43:1** | AA | Safe secondary/muted text on canvas |
| `#52525B` (Muted Ink) | `#F5F4F0` (Panel) | **7.02:1** | AAA | Safe muted text on panels |
| `#52525B` (Muted Ink) | `#FFFFFF` (Elevated) | **7.73:1** | AAA | Safe muted text on elevated white |
| `#52525B` (Muted Ink) | `#E2DFD7` (Well) | **5.80:1** | AA | Safe muted text on recessed wells |
| `#71717A` (Zinc-500) | `#ECEAE4` / `#E2DFD7` | **4.02:1 / 3.63:1** | FAIL (<4.5) | **REJECT** for light-surface text |
| `#18181B` (Charcoal Ink) | `#FF4D00` (Signal Orange) | **5.33:1** | AA | **USE** for primary Signal Orange buttons & active keys |
| `#FFFFFF` (White) | `#FF4D00` (Signal Orange) | **3.33:1** | FAIL (<4.5) | **FORBIDDEN** — never place white text on `#FF4D00` |
| `#18181B` (Charcoal Ink) | `#FF6624` (Signal Hover) | **6.06:1** | AA | **USE** for Signal Orange hover state |
| `#18181B` (Charcoal Ink) | `#E04300` (Darker Orange) | **4.19:1** | FAIL (<4.5) | **REJECT** darkened orange hover with `#18181B` |
| `#FFFFFF` (White) | `#E04300` (Darker Orange) | **4.22:1** | FAIL (<4.5) | **REJECT** darkened orange hover with `#FFFFFF` |
| `#FF4D00` (Signal Orange) | `#ECEAE4` / `#F5F4F0` / `#FFFFFF` | **2.76 / 3.02 / 3.33:1** | FAIL (<4.5) | **FORBIDDEN** as small text on light surfaces |
| `#FF4D00` (Signal Orange) | `#18181B` (Dark Chassis) | **5.33:1** | AA | **USE** on dark chassis & `:active` key press (`#18181B` bg) |
| `#FF4D00` (Signal Orange) | `#222226` (Dark Panel) | **4.77:1** | AA | **USE** on dark sub-panels (`#222226` bg) |
| `#B83700` (Signal Text) | `#FFFFFF` / `#F5F4F0` / `#ECEAE4` | **5.86 / 5.32 / 4.87:1** | AA | Passes on elevated, panel, canvas (`4.40:1` on `#E2DFD7`) |
| `#B03400` (Signal Text Deep) | `#FFFFFF` / `#F5F4F0` / `#ECEAE4` / `#E2DFD7` | **6.29 / 5.72 / 5.23 / 4.73:1** | AA | **USE** as universal `--fg-accent` across all 4 light surfaces |
| `#166534` (Pass Green) | `#ECEAE4` / `#F5F4F0` / `#FFFFFF` / `#E2DFD7` / `#E6F4EA` | **5.93 / 6.48 / 7.13 / 5.35 / 6.28:1** | AA | **USE** (`#15803D` fails on `#ECEAE4` at `4.17:1`) |
| `#854D0E` (Warn Amber) | `#ECEAE4` / `#F5F4F0` / `#FFFFFF` / `#E2DFD7` / `#FEF7E0` | **5.69 / 6.23 / 6.85 / 5.14 / 6.39:1** | AA | **USE** (`#A16207` fails on `#ECEAE4` at `4.09:1`) |
| `#B91C1C` (Fail Red) | `#ECEAE4` / `#F5F4F0` / `#FFFFFF` / `#E2DFD7` / `#FDECEC` | **5.38 / 5.88 / 6.47 / 4.86 / 5.66:1** | AA | **USE** |
| `#1D4ED8` (Info Blue) | `#ECEAE4` / `#F5F4F0` / `#FFFFFF` / `#E2DFD7` / `#E8F0FE` | **5.57 / 6.09 / 6.70 / 5.03 / 5.85:1** | AA | **USE** |
| `#F5F4F0` / `#A1A1AA` | `#18181B` (Dark Chassis) | **16.10:1 / 6.91:1** | AAA / AA | **USE** on code editor & Error Recovery (`#71717A` is `3.67:1` — reject) |
| `#4ADE80` / `#FACC15` / `#F87171` | `#18181B` (Dark Chassis) | **10.17 / 11.57 / 6.40:1** | AAA / AA | **USE** for dark-chassis pass/warn/fail telemetry |
| `#D4D0C7` (Hairline Grid) | `#ECEAE4` (Canvas) | **1.28:1** | Decorative | Structural grid lines & seams ONLY |
| `#6E6B63` (Control Border) | `#ECEAE4` / `#E2DFD7` | **4.42:1 / 4.00:1** | >=3.0:1 UI | **USE** for interactive input/button/checkbox boundaries |

---

## 4. Typography Scale & Tabular Numerals

### Font Stacks & Loading

- **Display / Telemetry / Code (`--font-display`, `--font-code`):** `'JetBrains Mono', 'IBM Plex Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace`
- **Body / Prose (`--font-body`):** `'IBM Plex Sans', 'Inter', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif`
- **Google Fonts `<link>` (Non-blocking with full offline monospace/sans fallback parity):**
  ```html
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap" />
  ```

### Type Scale & Roles

| Token | Size | Family | Rules | Usage |
|---|---|---|---|---|
| `--p-text-2xs` | `0.6875rem` (`11px`) | `--font-display` | `text-transform: uppercase; letter-spacing: 0.06em; font-weight: 600;` | Hardware micro-labels, track headers, key indices |
| `--p-text-xs` | `0.75rem` (`12px`) | `--font-display` | `tabular-nums; font-feature-settings: "tnum" 1, "zero" 1;` | Status tags, session IDs, latency/health telemetry |
| `--p-text-sm` | `0.875rem` (`14px`) | `--font-body` / `--font-display` | `line-height: 1.5;` | Dense controls, button labels, option text, table rows |
| `--p-text-base` | `1rem` (`16px`) | `--font-body` | `line-height: 1.5; max-width: 68ch;` | Question stems, resume previews, answer explanations |
| `--p-text-lg` | `1.125rem` (`18px`) | `--font-display` | `line-height: 1.35; font-weight: 600;` | Panel & module section headings |
| `--p-text-xl` | `1.25rem` (`20px`) | `--font-display` | `line-height: 1.2; font-weight: 600;` | View subheadings |
| `--p-text-2xl` | `1.5rem` (`24px`) | `--font-display` | `line-height: 1.2; font-weight: 700;` | Primary stage headers |
| `--p-text-3xl` | `1.875rem` (`30px`) | `--font-display` | `tabular-nums; line-height: 1;` | KPI readouts, scores, predicted LPA |
| `--p-text-4xl` | `2.25rem` (`36px`) | `--font-display` | `tabular-nums; line-height: 1;` | Fault code numerals (`404` / `ERR`), hero score gauge |

**Tabular Numeral Mandate:** Every timer (`119:42`), mark (`100.0`), percentage (`94%`), LPA figure (`14.5 LPA`), session counter, and matrix key index MUST apply:
```css
.tnum {
  font-variant-numeric: tabular-nums;
  font-feature-settings: "tnum" 1, "zero" 1;
}
```

---

## 5. Component Specifications (Token-Driven)

All components use CSS custom properties exclusively (`var(--...)`) and obey the `0px`–`4px` radius ceiling.

### 5.1 Tactile Keycap Buttons

```css
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--p-space-2);
  min-height: 44px;
  padding: 0 var(--p-space-4);
  font-family: var(--btn-font);
  font-size: var(--p-text-sm);
  font-weight: 600;
  letter-spacing: 0.02em;
  border-radius: var(--btn-radius); /* 2px */
  border: var(--p-border-1) solid var(--btn-secondary-border);
  cursor: pointer;
  transition: background-color var(--p-duration-snap) linear,
              color var(--p-duration-snap) linear,
              transform var(--p-duration-snap) linear;
}

.btn-primary {
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  border-color: var(--btn-primary-border);
  box-shadow: 0 2px 0 0 var(--border-strong); /* Crisp zero-blur mechanical ledge */
}
.btn-primary:hover:not(:disabled) {
  background: var(--btn-primary-hover-bg);
}
.btn-primary:active:not(:disabled) {
  background: var(--btn-primary-active-bg);
  color: var(--btn-primary-active-fg);
  box-shadow: var(--p-shadow-none);
  transform: translateY(1px);
}

.btn-secondary {
  background: var(--btn-secondary-bg);
  color: var(--btn-secondary-fg);
  border-color: var(--btn-secondary-border);
}
.btn-secondary:hover:not(:disabled) {
  background: var(--btn-secondary-hover-bg);
}

.btn-ghost {
  background: var(--btn-ghost-bg);
  color: var(--btn-ghost-fg);
  border-color: var(--btn-ghost-border);
}
.btn-ghost:hover:not(:disabled) {
  background: var(--btn-ghost-hover-bg);
}

.btn:disabled {
  background: var(--btn-disabled-bg);
  color: var(--btn-disabled-fg);
  border-color: var(--btn-disabled-border);
  box-shadow: var(--p-shadow-none);
  cursor: not-allowed;
}
```

### 5.2 Instrument Panels, Wells & Inputs

```css
.panel {
  background: var(--panel-bg);
  border: var(--p-border-1) solid var(--panel-border-strong);
  border-radius: var(--panel-radius); /* 4px */
  padding: var(--panel-padding);
  box-shadow: var(--p-shadow-none);
}

.panel-well {
  background: var(--panel-well-bg);
  border: var(--p-border-1) solid var(--panel-border);
  border-radius: var(--p-radius-xs); /* 2px */
}

.input {
  width: 100%;
  min-height: 44px;
  padding: var(--p-space-2) var(--p-space-3);
  background: var(--input-bg);
  color: var(--input-fg);
  border: var(--p-border-1) solid var(--input-border);
  border-radius: var(--input-radius); /* 2px */
  font-family: var(--font-body);
  font-size: var(--p-text-sm);
}
.input::placeholder {
  color: var(--input-placeholder);
}
.input:focus-visible {
  border-color: var(--input-focus-border);
}
```

### 5.3 Top Instrument Bar, Square LEDs & Stepper

- **Navbar (`--nav-height: 56px`):** Full-width `--nav-bg` (`#F5F4F0`) with `1px solid var(--nav-border)` bottom rule. Houses brand lockup, live `/api/health` telemetry indicator (`8px x 8px` square LED with `--led-radius: 0px`, `--led-online-bg` when connected, `--led-demo-bg` in Demo/Offline mode + monospace label), active User ID readout, and `Start Over` secondary trigger.
- **4-Stage Stepper:** Segmented horizontal strip (`01 INTAKE`, `02 SKILLS`, `03 TEST`, `04 INTEL`) with `1px` rules (`--stepper-item-border`), `--stepper-radius: 2px`, active step inverted to `--stepper-active-bg` (`#18181B`) with `--stepper-active-num` (`#FF4D00`) index and `--stepper-active-fg` (`#F5F4F0`) label, completed steps in `--stepper-done-bg` / `--stepper-done-fg`.

### 5.4 Dialogs, Toasts & Meters

- **Dialog:** `--dialog-backdrop` (`rgba(24, 24, 27, 0.72)`, zero `backdrop-filter: blur`), `--dialog-bg`, `1px solid var(--dialog-border)`, `--dialog-radius: 4px`.
- **Toast:** Bottom/top corner hardware strip using `--toast-bg`, `--toast-fg`, `1px solid var(--toast-border)`, `--toast-radius: 2px`.
- **Progress / Telemetry Meters:** Flat `4px` or `6px` height track (`--meter-track-bg`), solid fill (`--meter-fill-bg` / `--meter-fill-pass` / `--meter-fill-ink`), `--meter-radius: 0px`, zero gradients.

---

## 6. Iconography, Brand Marks & Focus Accessibility

### 6.1 Inline SVG Discipline

- **Zero Emojis:** Never use raw Unicode emojis (`[\U00010000-\U0010ffff]|[\u2600-\u27ff]`) or HTML entity emojis anywhere in DOM or documentation.
- **Standardized UI Icons:** All inline UI SVGs MUST share:
  - `width="16"` / `height="16"` or `width="20"` / `height="20"` on `viewBox="0 0 24 24"`
  - `fill="none"`, `stroke="currentColor"`, `stroke-width="1.75"` (or `"2"`), `stroke-linecap="square"`, `stroke-linejoin="miter"`
  - `aria-hidden="true"` when paired with visible text; `aria-label="..."` and `role="img"` when standalone.
- **Data Visualization Strokes:**
  - Score Gauge arc: solid `--accent-signal` (`#FF4D00`) stroke (`stroke-linecap="butt"`) over `--meter-track-bg` (`#E2DFD7`) track. Zero `#score_gauge_spectral` gradients.
  - Competency Radar: `--radar-grid-stroke` (`#D4D0C7`) rings, `--radar-axis-stroke` (`#6E6B63`) axes, `--radar-poly-stroke` (`#FF4D00`) polygon with `--radar-poly-fill` (`rgba(255, 77, 0, 0.16)`) and `--radar-node-fill` (`#18181B`) vertices. Zero `#radar_spectral_glow_static` glow filters.

### 6.2 Brand SVG Specification

- **`static/logo-mark.svg` & `favicon.svg`:** `viewBox="0 0 64 64"`, `#18181B` (`rx="2"`) hardware chassis, `1px` registration frame, continuous geometric `R/V` signal-trace polyline in `#FF4D00` (`stroke-width="6"`, `stroke-linecap="square"`, `stroke-linejoin="miter"`), and crisp `#F5F4F0` `6x6` square apex node. Zero gradients, zero `#080E1C`, zero `rx="200"` squircles.
- **`static/logo-master.svg`:** Identical hardware mark scaled to `1024x1024` (`rx="24"`).
- **`static/logo-lockup.svg`:** `220x44` viewBox pairing the hardware mark with `ResuListic` monospace/geometric wordmark (`#18181B`) and a `2px`-radius `[CAREER.AI]` spec plate (`fill="#E2DFD7" stroke="#18181B"`).
- **`static/index.html` Icon Link:** `<link rel="icon" type="image/svg+xml" href="/static/logo-mark.svg" />` and `<meta name="theme-color" content="#ECEAE4" />` so FastAPI returns `200 OK` with zero `/favicon.svg` 404 console errors.

### 6.3 Visible Keyboard Focus (`:focus-visible`)

```css
:focus-visible {
  outline: var(--focus-ring-width) solid var(--focus-ring-color);
  outline-offset: var(--focus-ring-offset);
}

.chassis-dark :focus-visible,
[data-surface="dark"] :focus-visible {
  outline: var(--focus-ring-width) solid var(--focus-ring-dark);
  outline-offset: var(--focus-ring-offset);
}
```
Never suppress `:focus-visible` with `outline: none` unless replaced by an equivalent `>= 3:1` high-contrast ring. Respect `@media (prefers-reduced-motion: reduce)`.

---

## 7. ResuListic 4-Stage Product Workflow & Responsive Grid

ResuListic is a 4-stage single-page engineering assessment and career intelligence console (no marketing landing pages, mega-menus, or sales funnels):

1. **Stage 1 — Resume Intake (`dashboard.md`):** User ID input/display, drag-and-drop / browse upload (`.pdf`, `.docx`, `.png`, `.jpg`, `.jpeg`, `<= 10 MB`), upload telemetry bar, `POST /api/parse-resume` with `1000ms` offline demo fallback banner, and parsed profile readout.
2. **Stage 2 — Verified Skills (`dashboard.md`):** Auto-fetched High/Medium confidence skills (`GET /api/user-skills/{user_id}` or parsed profile), live search filter, `Select All` / `Clear`, interactive tactile skill switches, custom skill input, and `live` vs `mock` Assessment Mode Selector.
3. **Stage 3 — Timed 25-Question Assessment & Error Recovery (`quiz.md`):** `POST /api/start-test` launching 20 MCQs (1M each) + 3 Moderate coding (10M each) + 2 Hard coding (25M each) = 100 marks; drift-proof 120-minute countdown timer; 3-track 25-key hardware matrix (desktop) + quick-scrubber (mobile); `#18181B` code editor well with `POST /api/evaluate` execution feedback; `localStorage` autosave/recovery (`resulistic_assessment_state_<session_id>`); `POST /api/submit-test`; and dedicated `#18181B` / `#FF4D00` Error Recovery fault console if generation fails.
4. **Stage 4 — Career Intelligence Console (`dashboard.md`):** 4-in-1 module switcher covering (1) Test Performance (100-mark breakdown, Score Gauge, Competency Radar, 25Q filterable answer review), (2) Domain Prediction (`POST /api/predict-domain`), (3) Career Switch Pathways, and (4) Compensation Intelligence (`POST /api/predict-salary` with `experience_tier` selector and unemployed gate).

### Responsive Breakpoints (`1440x900` Desktop & `375x812` Mobile)

- **Container:** `max-width: 1280px` centered on `--bg-canvas` (`#ECEAE4`).
- **Desktop (`1440x900`):** Multi-column industrial grids (`12`-column console for Stages 3 and 4; `720px` intake unit for Stage 1; `1024px` taxonomy console for Stage 2) with crisp `1px` seams.
- **Mobile (`375x812`):** Single-column stack (`grid-template-columns: 1fr`), `12px` outer horizontal gutters, `min-width: 0` on all flex/grid children, zero horizontal overflow (`document.documentElement.scrollWidth <= window.innerWidth`), compact 4-cell stepper (`01 INTAKE`, `02 SKILLS`, `03 TEST`, `04 INTEL`), and `min-height: 44px` on all interactive buttons, options, tabs, and scrubber keys.

---

## 8. Banned Anti-Patterns & Pre-Delivery Checklist

### Banned Patterns (Zero Tolerance)

- [BAN] `rounded-full` or `border-radius > 4px` on any button, pill, badge, stepper, key, or meter
- [BAN] Rainbow/spectral gradients (`--gradient-spectral`, `.bg-spectral`, `.text-spectral`, `#score_gauge_spectral`, `#radar_spectral_glow_static`)
- [BAN] Blurry SaaS shadows (`box-shadow` with `blur > 0`) or `backdrop-filter: blur(...)`
- [BAN] White text (`#FFFFFF`) on Signal Orange (`#FF4D00`), or `#FF4D00` small text on light surfaces
- [BAN] Raw Unicode or HTML entity emojis anywhere in visible UI or source
- [BAN] External runtime bloat (`@babel/standalone`, React UMD, Tailwind Play CDN, Axios)
- [BAN] Unrelated marketing copy (e.g., Enterprise Gateway, Contact Sales, client logo carousels)

### Pre-Delivery Verification Checklist

- [ ] `static/index.html` uses the exact 3-layer `:root` tokens from Section 2 (`#ECEAE4` canvas, `#18181B` ink, `#FF4D00` Signal Orange)
- [ ] All foreground/background pairs meet `>= 4.5:1` and all UI borders meet `>= 3.0:1`
- [ ] All numeric readouts, timers, scores, and indices use `--font-mono` with `tabular-nums`
- [ ] All inline SVGs use geometric `24x24` `square`/`miter` linework with zero emojis
- [ ] All interactive controls expose `>= 44x44px` touch targets on mobile and visible `:focus-visible` rings
- [ ] Zero horizontal overflow (`scrollWidth <= innerWidth`) verified at `1440x900` and `375x812`
- [ ] `static/index.html` remains `< 1,600` lines and `< 85 KB`, and `frontend/` remains 100% unmodified
