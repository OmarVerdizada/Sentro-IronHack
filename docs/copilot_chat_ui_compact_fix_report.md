# Copilot Chat Panel — Compact Icon Controls (Visual Regression Fix)

Branch: `copilotv2` (main untouched, no push). Frontend-only, smallest-diff
patch. No backend Copilot logic, guardrails, ConversationState, RouteDispatcher,
canonical-answer, zero-provider, or golden-transcript behaviour was changed. No
new dependencies, no cloud/external APIs, no runtime tools. All prior features
(typing indicator, stop/abort, safe edit-branch, copy, send-lock) preserved.

Prior work reference: `docs/copilot_chat_ui_polish_report.md`.

## Files changed

- `frontend/index.html` — removed the language `<select>` block from the header;
  bumped `app.js?v=127` → `?v=128`.
- `frontend/app.js` — Copy/Edit buttons now icon-only with English
  `title`/`aria-label`; copy feedback uses ✓/✕ glyph swap; edit Save/Cancel and
  stop/typing strings translated to English; language handling reduced to a fixed
  default (`COPILOT_DEFAULT_LANGUAGE = "az"`), selector references removed.
- `frontend/styles.css` — compact ~26px circular low-contrast icon-button styling
  (light + dark), thin/subtle scrollbars for composer, edit box, and message list;
  edited tag text `(redaktə edilib)` → `(edited)`.
- `tests/test_frontend_language_selector.py` — updated to assert the selector was
  removed and the language ships as a fixed default; the `selected_language`
  payload assertion still passes.

## Copy/Edit button fix — before / after

- **Before:** full-size text-label pill buttons ("Kopyala" / "Redaktə") that
  visually dominated the bubble.
- **After:** icon-only buttons — `⧉` (copy) and `✎` (edit) — ~26px circular,
  `rgba(15,23,42,.08)` background / `rgba(15,23,42,.65)` icon (dark-theme
  variants provided), revealed on hover/focus of the message. No visible text
  label; meaning is exposed via English `title` and `aria-label` ("Copy message"
  / "Edit message"). Copy confirmation swaps the glyph to `✓` (title "Copied")
  for 1.4s instead of widening the button, so short-message bubble height is
  unchanged. Action row stays in a small bottom-right footer; text-wrapping rules
  (`overflow-wrap: anywhere`, `word-break: break-word`, `white-space: pre-wrap`)
  are untouched.

## Language selector removal

- The visible dropdown was removed from the header DOM. The header remains a
  flex `space-between` row (title left, two icon buttons right) with no dead
  space.
- The backend still receives `selected_language`: `currentCopilotLanguage()` now
  returns the fixed default `COPILOT_DEFAULT_LANGUAGE = "az"` (the backend's
  existing default), shipped silently with every request. Selector element,
  init, and change-listener code were removed.

## Scrollbar fix

- Composer textarea, inline edit textarea, and the message list use
  `scrollbar-width: thin` + `scrollbar-color` and a 6px WebKit thumb
  (`rgba(148,163,184,.45)`, transparent track). Auto-grow behaviour is unchanged,
  so no scrollbar appears for short/medium input that fits the max-height.

## Layout / sizing

- Header tightened implicitly by removing the selector (flex space-between, no
  gap left behind). Message list keeps its own independent scroll. Icon buttons
  and preserved wrapping rules prevent horizontal overflow at narrow width.

## Preserved behaviour (verified in code)

- Copy copies original raw text (`_rawContent`) with temporary confirmation.
- Edit opens inline, branches into a new conversation on save (Strategy B),
  disables Save when empty/unchanged/while pending.
- Stop aborts via `AbortController`, removes the typing indicator, stores no
  partial message.
- Typing indicator (animated dots) appears while pending, never persisted.
- Send lock prevents double-submission.

## Commands run

- `node --check frontend/app.js` → JS-OK
- `python -m compileall -q backend/copilot` → COMPILE-OK
- `python -m unittest tests.test_frontend_language_selector -v` → OK (3 tests)
- `python -m unittest discover tests` → **Ran 828 tests, OK**

No frontend build/lint tooling exists in this repo (static HTML/JS), so none was
run.

## Remaining limitations

- No automated visual-regression / headless-browser test framework exists, so
  the compact-icon appearance, hover reveal, dark-theme colors, and narrow-width
  balance are verified by code review and manual inspection rather than DOM/pixel
  assertions.
