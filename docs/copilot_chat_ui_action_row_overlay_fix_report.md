# Copilot Chat — Message Action Row Overlay Fix (v3)

Branch: `copilotv2` (main untouched, no push). Frontend-only, CSS-only change.
No backend logic, guardrails, ConversationState, RouteDispatcher,
canonical-answer, zero-provider, or golden-transcript behaviour touched. No new
dependencies, no cloud/external APIs, no runtime tools. All prior work (icon
sizing/transparency/glyphs, unified Send/Stop, typing indicator, send lock,
default `selected_language`, English-only UI) preserved.

Prior passes: `copilot_chat_ui_polish_report.md`,
`copilot_chat_ui_compact_fix_report.md`,
`copilot_chat_ui_critical_fix_v2_report.md`.

## Root cause

`.copilot-msg-actions` was a normal in-flow flex block inside the message
bubble with `margin-top: 7px` and only `opacity: 0` when hidden. `opacity: 0`
hides paint but keeps the element in layout flow, so the row (plus its
margin) permanently reserved vertical space under every message — a fixed gap
whether or not it was hovered.

## Fix applied

Converted the action row into a non-flow floating overlay:

- `.copilot-message` now has `position: relative` so it is the positioning
  context for its own action row.
- `.copilot-msg-actions` is now `position: absolute`, anchored just below the
  bubble (`top: calc(100% - 6px)`, `left: 6px`; right-anchored for user
  messages). Being absolutely positioned, it is removed from document flow and
  reserves **zero** layout space. `margin` reset to 0.
- Default state: `opacity: 0; pointer-events: none;` — invisible and
  non-interactive (no ghost hit-box).
- On `.copilot-message:hover` / `:focus-within`: `opacity: 1; pointer-events:
  auto;` with a 120ms opacity transition.
- The row is now a compact rounded **pill** (`border-radius: 999px`, 1px
  border, `var(--cp-bg)`, subtle `box-shadow`, 2px/4px padding) so it reads as
  a lightweight floating control sitting in the existing gap between messages.
- The existing icon buttons (size, transparency, hover tint, SVG glyphs) are
  unchanged — only the container's positioning and space behaviour changed.
- `.copilot-message.editing .copilot-msg-actions { display: none }` still
  applies, so the overlay is suppressed during inline edit.

`styles.css` cache version bumped `?v=129 → ?v=130` so browsers load the change.

## No layout shift

Because the row is `position: absolute` (out of flow), toggling hover/unhover
cannot change the height of the bubble, the message wrapper, or neighbouring
messages, and cannot move scroll position. The bubble itself is never resized.
The overlay only fades opacity in/out in place.

## Files changed

- `frontend/styles.css` — `.copilot-message` gets `position: relative`;
  `.copilot-msg-actions` becomes an absolute, zero-space, pill-shaped hover
  overlay (with `pointer-events` gating); user-message variant anchors right.
- `frontend/index.html` — `styles.css` cache version `?v=129 → ?v=130`.

## Commands run

- `node --check frontend/app.js` → JS-OK
- `python -m compileall -q backend/copilot` → COMPILE-OK
- `python -m unittest discover tests` → **Ran 828 tests, OK**

No frontend build/lint tooling exists in this static repo, so none was run.

## Remaining limitations

- No automated visual-regression / headless-browser harness exists, so the
  hover-overlay appearance and the absence of layout shift are verified by code
  reasoning (absolute positioning removes the element from flow) rather than
  pixel assertions.
- The overlay sits ~6px above the bubble's bottom edge and extends into the
  inter-message gap; because it is a hover-only floating toolbar with a raised
  `z-index`, it may visually overlap the very top of the next message while
  shown (standard floating-toolbar behaviour, matching the reference pattern).
  For the last message in the list, it renders within the list's bottom padding.
