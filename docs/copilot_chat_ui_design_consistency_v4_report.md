# Copilot Chat Panel — Design Consistency Pass (v4)

Branch: `copilotv2` (main untouched, no push). Frontend-only; CSS-only change
plus a cache-version bump. No backend logic, guardrails, ConversationState,
RouteDispatcher, canonical-answer, zero-provider, or golden-transcript behaviour
touched. No new dependencies, no cloud/external APIs, no runtime tools. All prior
functionality preserved (copy, edit-branch, stop/abort, typing indicator, send
lock, hover-only non-flow action row, English-only UI, default language payload).

Prior passes: `copilot_chat_ui_polish_report.md`,
`copilot_chat_ui_compact_fix_report.md`,
`copilot_chat_ui_critical_fix_v2_report.md`,
`copilot_chat_ui_action_row_overlay_fix_report.md`.

## Step 1 — Design tokens (reference for all future panel edits)

These already existed as CSS variables in `styles.css` (`:root` and
`:root[data-theme="dark"]`); this pass adopts them everywhere and documents them.
A summary comment block was also added inline above the edit-box CSS.

- **Accent:** `--cp-accent` `#2563eb` (dark `#60a5fa`); hover/active
  `--cp-accent-strong` `#1d4ed8` (dark `#93c5fd`). Used for user bubble, Send
  button, and now the Save button — the single accent, used the same way.
- **Surfaces / neutrals:** `--cp-bg` `#ffffff` (panel), `--cp-panel` `#f8fafc`
  (inputs / assistant surface), `--cp-assistant-bg` `#eef4ff` (assistant bubble),
  `--cp-border` `#d7dee8`, text `--cp-text` `#172033`, secondary `--cp-muted`
  `#64748b`. Dark-theme equivalents defined in the same block.
- **Spacing scale:** 4 / 8 / 12 / 14 / 18 px steps already used across the panel
  (message list padding 18, message gap 12, composer padding 14, button padding
  7×14). No new step introduced.
- **Radius:** 12px inputs & buttons, 14px message bubbles, 999px pills (hover
  action row).
- **Type:** body 1rem / line-height 1.45; button label 0.82rem / weight 600;
  meta 0.78rem.
- **Button families:**
  - **Primary** = accent fill, white text (Send, Save).
  - **Secondary** = transparent/ghost, neutral border + muted text, panel tint
    on hover (Cancel) — this pass standardizes the one secondary style.
  - **Icon** = transparent, low-contrast, subtle hover tint (hover action row,
    header icon buttons).

## Step 2 — Edit-mode fix (before / after)

**Root cause:** inline editing renders the edit box *inside the message bubble*.
For a user message the bubble background is `--cp-user-bg` (solid accent-blue),
so the edit box appeared wrapped in a large saturated-blue rounded block; the
blue Save button blended into it (looked disabled) and the white Cancel button
clashed as an unrelated pill.

**Before:** oversized solid-blue block, white input floating inside, low-contrast
Save, mismatched white Cancel.

**After:**
- `.copilot-message.editing` neutralizes the bubble: transparent background, no
  border/shadow, `padding: 0`, full width — so the edit UI is no longer wrapped
  in the blue fill.
- `.copilot-edit-input` matches the composer textarea (radius 12px, padding
  11×12, `--cp-panel` surface, subtle border, focus ring) — a natural input, not
  oversized.
- **Save** = primary button (accent fill, white text, `--cp-accent-strong` on
  hover), clearly readable, disabled-look only when actually disabled.
- **Cancel** = secondary/ghost button (transparent, `--cp-border`, `--cp-muted`
  text, panel tint on hover) — visually lighter than Save but the *same family*:
  identical height, radius (12px), font-size (0.82rem/600) and padding, so the
  two sit together as a coherent pair.
- Esc = cancel, Ctrl/Cmd+Enter = save — unchanged.

## Step 3 — Consistency sweep

- **Header:** already tokenized (padding 16×18, 36px icon buttons using
  `--cp-border`/`--cp-panel`) — left as-is, confirmed consistent.
- **Bubbles:** radius 14px, padding 11×13, max-width 86%, gap 12px — already
  consistent; unchanged.
- **Hover action row:** transparent icon buttons + pill container from the prior
  pass — confirmed it uses the same icon-button tokens; unchanged.
- **Composer:** textarea radius 12px / `--cp-panel`; unified Send/Stop button
  radius 12px accent fill — now matches the Save button family (same radius,
  same accent, same white text). Confirmed.
- **Color usage:** one accent (user bubble / Send / Save) and one neutral set
  everywhere else — now holds after the Save button moved off the ambiguous
  bordered style onto the primary family.

Changed in this pass: the inline edit UI (bubble neutralization, input alignment,
Save/Cancel button family). Everything else was already consistent and left
untouched.

## Files changed

- `frontend/styles.css` — token reference comment; `.copilot-message.editing`
  bubble neutralization; edit input aligned to composer; Save (primary) / Cancel
  (secondary) unified button family.
- `frontend/index.html` — `styles.css` cache version `?v=130 → ?v=131`.

## Commands run

- `node --check frontend/app.js` → JS-OK
- `python -m compileall -q backend/copilot` → COMPILE-OK
- `python -m unittest discover tests` → **Ran 828 tests, OK**

No frontend build/lint tooling exists in this static repo, so none was run.

## Remaining limitations

- No automated visual-regression / headless-browser harness exists, so the
  rendered result (edit-mode appearance, button pairing, cross-component
  consistency at desktop and narrow width) is verified by code review against
  the documented tokens rather than pixel assertions. The cache-version bump
  ensures browsers load the corrected CSS.
