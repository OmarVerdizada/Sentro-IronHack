# Copilot Chat Panel — Critical Visual Regression Fix (v2)

Branch: `copilotv2` (main untouched, no push). Frontend-only. No backend Copilot
logic, guardrails, ConversationState, RouteDispatcher, canonical-answer,
zero-provider, or golden-transcript behaviour changed. No new dependencies, no
cloud/external APIs, no runtime tools. All functional behaviour (copy, edit
branch, stop/abort, typing indicator, send lock, English-only UI, default
`selected_language`) preserved.

Prior passes: `docs/copilot_chat_ui_polish_report.md`,
`docs/copilot_chat_ui_compact_fix_report.md`.

## Primary root cause (explains most of the screenshot)

`frontend/index.html` still linked `styles.css?v=126` — the stylesheet query
version was **never bumped** across the two prior passes (only `app.js` was).
The browser therefore served CSS from before both the polish and compact-icon
fixes, so the user saw pre-fix styling: oversized gradient action buttons and a
mis-placed stop control, even though the CSS file on disk already contained
newer rules. Both `styles.css` and `app.js` are now versioned to `?v=129`, so
the corrected CSS actually loads. On top of the cache fix, the controls were
restructured cleanly per the spec below.

## Root cause + fix per observed bug

1. **Detached/floating Stop button.** There were two separate button elements
   (`#copilot-send-btn` + `#copilot-stop-btn`) toggled via `.hidden`; under the
   stale grid CSS the stop button wrapped to its own row.
   *Fix:* removed the second button entirely. There is now a single
   `#copilot-send-btn` in the composer row.
2. **Send/Stop not one control.** *Fix:* the single button toggles by state — an
   `is-sending` class swaps the send arrow SVG for a stop-square SVG, updates
   `aria-label`/`title` (Send ↔ Stop), turns the button red while pending, and
   the form-submit handler calls `stopCopilotResponse()` (existing
   `AbortController`) instead of submitting while pending. Same element, same
   position, same size.
3. **Large circular gradient avatar-like Copy/Edit buttons.** Caused by the stale
   cached CSS (pre-compact-fix). *Fix:* cache bump + rewritten
   `.copilot-msg-action.copilot-icon-btn` rule: 22px hit area, `background:
   transparent`, no border, no shadow, low-contrast neutral icon
   (`rgba(15,23,42,.45)`), placed in a small flex row below the text (`margin-top`)
   so it never overlaps the bubble text.
4. **Crude/blocky copy glyph.** The text glyphs (`⧉`/`✎`) rendered poorly.
   *Fix:* replaced both with clean inline SVG icons (2px stroke, consistent weight
   — a two-rectangle copy icon and a pencil edit icon); copy confirmation swaps to
   a check SVG for 1.4s.
5. **No transparency/subtlety.** *Fix:* icons are transparent by default; only a
   very subtle `rgba(15,23,42,.06)` tint with `border-radius:6px` appears on
   hover/focus (dark-theme variants included).
6. **General layout drift.** *Fix:* removed the redundant second button and its
   `.hidden`/`.copilot-stop-btn` override rules rather than layering more
   overrides; the composer grid now holds exactly `[textarea][one button]`. No
   absolute/fixed positioning is used for the composer or action controls; the
   panel remains header → scrollable list → composer.
7. **Textarea spinner/resize-handle artifact.** The base rule set
   `resize: vertical`, which shows the corner resize grip.
   *Fix:* corrected the base rule to `resize: none` (auto-grow is handled by JS);
   the thin custom scrollbar from the prior pass is retained.

## Files changed

- `frontend/index.html` — single toggling Send/Stop button (two inline SVGs, one
  element); removed separate stop button; bumped `styles.css?v=126→129` and
  `app.js?v=128→129`.
- `frontend/app.js` — removed `copilotStopBtn`; single-button toggle in
  `setCopilotSending`; `updateCopilotSendState` keeps the button enabled while
  sending (so it can act as Stop); submit handler aborts when pending; clean
  inline SVG copy/edit/check icons.
- `frontend/styles.css` — flat transparent icon-button styling; single Send/Stop
  icon-swap + red pending state; removed old stop-button/`.hidden` toggle rules;
  `resize: none` on the composer textarea.

## Confirmations

- **Send/Stop:** one DOM button, one composer position, toggled by request state.
- **Action icons:** ~22px, transparent by default, no bg/border/shadow, subtle
  hover tint, positioned in a row below the message text — no overlap.
- **Textarea:** `resize: none`, no spinner/resize grip; thin custom scrollbar
  only when content exceeds max-height.
- Copy (raw text + confirmation), edit (inline, new-conversation branch, Save
  disabled when empty/unchanged/pending), stop (abort + typing cleanup, no
  partial message, "Stopped." status), typing dots, and send lock all unchanged.
- Language selector stays removed; `selected_language` still ships a fixed
  default.

## Commands run

- `node --check frontend/app.js` → JS-OK
- `python -m compileall -q backend/copilot` → COMPILE-OK
- `python -m unittest discover tests` → **Ran 828 tests, OK**

No frontend build/lint tooling exists in this static repo, so none was run.

## Remaining limitations

- No automated visual-regression / headless-browser harness exists, so the
  rendered appearance (icon size/color, hover tint, single-button toggle, dark
  theme, narrow width) is verified by code review, not pixel assertions. The
  cache-version bump is the mechanism that guarantees a browser actually loads
  the corrected CSS.
