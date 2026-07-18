# SENTRO Copilot Chat Layout Regression Fix Report

## Root cause

The main composer textarea autosize handler wrote a pixel height directly to `input.style.height` on every input event. The submit handler then cleared `input.value` but did not clear that inline height. Because inline sizing survives value changes, a textarea that had grown remained tall after the message was sent and continued to consume space needed by the chat body.

The investigation also found that the panel's height distribution depended on an implicit grid contract. The message list already had `min-height: 0` and `overflow-y: auto`, but the header, insights, metadata, composer, and message items did not all explicitly declare their shrink/grow behavior. This was not the initiating defect, but it made the layout less resilient to retained textarea height and app-wide form styles.

The other requested areas were checked and were not causes:

- The inline edit textarea is selected by `.copilot-inline-editor textarea`; it does not share the main `.copilot-composer textarea` selector.
- Message bubbles had no height or grow rule that would intentionally make them tall. They now explicitly opt out of vertical growth.
- Notification, action, metadata, and report-link styles use scoped selectors and do not set the composer or message-list height.
- `frontend/app.js` does not control the Copilot panel layout.

## Files changed

- `frontend/copilot.js`
- `frontend/copilot.css`
- `frontend/index.html`
- `tests/test_copilot_chat_ui_contract.py`
- `docs/copilot_chat_layout_regression_fix_report.md`

No backend logic, dependencies, or unrelated features were changed.

## Layout fix details

- The popup is an explicit fixed-height flex column.
- Header, notifications, response metadata, and composer retain their natural height and do not shrink.
- The message list is the only vertically flexible region with `flex: 1 1 auto`, `min-height: 0`, and `overflow-y: auto`.
- Existing message-list bottom padding and scroll padding remain in place so the final message has clearance above the composer.
- Each message row uses `flex: 0 0 auto`, preventing empty vertical stretching.
- The composer form uses `flex-shrink: 0`.
- The main composer selector remains class-specific and is not combined with the inline editor selector.
- Copilot asset query versions were incremented so clients receive the corrected CSS and JavaScript.

## Textarea autosize and reset behavior

- `resizeComposerHeight()` first measures from `height: auto`, then caps the rendered height at the shared 118px limit.
- The textarea keeps `overflow-y: hidden` below the cap and changes to `overflow-y: auto` only when its content exceeds the cap.
- `resetComposerHeight()` removes the inline height and restores hidden overflow.
- The submit path calls the reset immediately after clearing the value and before sending the message.
- Starting a new conversation uses the same reset helper.
- Enter still submits, while Shift+Enter continues to create a newline through the existing key handler.

## Message bubble behavior

User message padding, colors, edit/copy controls, and dark-theme styles remain unchanged. Assistant messages now use normal bubble padding without reserving a hidden footer, while multiline answers, lists, evidence content, and report actions retain their existing wrapping and formatting. Copy, inline edit, notification dismissal, assistant copy, and artifact/report actions remain covered by the UI contract tests.

## Assistant bubble root cause

The shared `.copilot-message.has-actions .copilot-message-body` rule set `padding-bottom: 38px` for every message with actions. This was appropriate for the two user controls positioned inside the user bubble, but it also applied to assistant messages with one absolutely positioned copy control. Although that assistant control was hidden until hover or focus, the 38px bottom padding remained, making a one-line answer look like a tall card.

No assistant bubble, article, content wrapper, or markdown element had a causal `min-height`, `height: 100%`, or growing flex rule. The avatar's centered alignment did not create the extra height, but assistant rows were changed to top alignment for predictable content flow.

## Assistant bubble CSS changes

- The 38px action-space rule is now scoped to `.copilot-message.user.has-actions` only.
- Assistant rows use `align-items: flex-start`.
- Assistant bodies explicitly use `width: fit-content`, `max-width: 100%`, `height: auto`, and `min-height: 0`.
- Assistant row width leaves a 32px action gutter for the copy control.
- The assistant copy control remains absolutely positioned beside the bubble, so it does not participate in or increase bubble height.
- The Copilot stylesheet query version was incremented so clients receive the new rules.

## Short-message bubble behavior

A one-line assistant answer now uses only its text line height plus the normal `11px 13px` bubble padding and border. The hidden copy action reserves no vertical space. Longer evidence answers still expand vertically from their content, wrap within the available width, and preserve paragraph, list, code, and report-link formatting.

## User bubble root cause

After the assistant action reserve was removed, the user-specific `.copilot-message.user.has-actions .copilot-message-body` rule still applied `padding-bottom: 38px`. It permanently reserved an internal footer for the absolutely positioned edit and copy controls, even though those controls were hidden until hover or focus. A short user message therefore used normal top padding but 38px bottom padding and appeared as a tall vertical card.

The user article, content wrapper, role label, and normal bubble had no causal `min-height`, fixed height, flex growth, or grid stretch. The inline editor's 64px minimum height is scoped to `.copilot-inline-editor textarea` and applies only after edit mode starts.

## User bubble CSS changes

- User rows remain right-aligned and now use `align-items: flex-start` with a `calc(100% - 58px)` maximum width that leaves room for the two controls.
- User bodies explicitly use `width: fit-content`, `max-width: 100%`, `height: auto`, and `min-height: 0`.
- The 38px user action-footer padding rule was removed, restoring the normal `11px 13px` bubble padding.
- The user edit/copy group remains absolutely positioned but now sits in the left-side gutter, so hidden controls do not affect bubble height.
- Because the controls no longer sit on the blue bubble, their user-specific colors now use the existing neutral card, border, muted-text, and hover treatment for readable light and dark themes.
- The Copilot stylesheet query version was incremented so clients receive the corrected rules.

## Short user-message bubble behavior

Messages such as `hello` and `how are u` now size from their text plus normal bubble padding. The `YOU` label remains a small separate role label and does not set bubble width or height. Longer user messages expand and wrap up to the row's maximum width without changing assistant or composer sizing.

## Copy and edit preservation

The existing message event delegation and action attributes were not changed. Hovering or focusing a user message still reveals edit and copy controls; their absolute side-gutter placement does not participate in bubble height. Starting edit mode still replaces only that message body's content with the scoped inline editor, hides the normal action group, and preserves cancel/save behavior. Assistant copy continues to use its separate action control.

## Tests and checks run

- Focused regression test before implementation: failed for the missing reset and layout constraints as expected.
- Focused regression tests after implementation: 4 tests passed.
- `node --check frontend/copilot.js`: passed.
- `python -m compileall backend`: passed.
- `python -m unittest tests.test_copilot_chat_ui_contract`: passed; 19 tests ran.
- `python -m unittest discover tests`: passed; 241 tests ran, 1 skipped.

The added contracts cover submit-time textarea reset, capped overflow, flex/shrink layout constraints, non-growing message rows, content-sized assistant bubbles, assistant action positioning, separate inline-editor/composer selectors, and updated asset references.

## Manual verification steps

1. Open Copilot.
2. Send `hello`.
3. Confirm the composer stays compact.
4. Send several short messages.
5. Confirm message bubbles remain normal size and the message area scrolls.
6. Type a multi-line message with Shift+Enter.
7. Confirm the textarea grows only up to its maximum height and then scrolls internally.
8. Send the multi-line message and confirm the textarea immediately returns to its compact height.
9. Edit an old user message.
10. Confirm the inline edit textarea does not resize or otherwise affect the main composer.
11. Confirm the final message remains visible above the composer.
12. Spot-check user copy, assistant copy, notification dismiss, and any artifact/report link in a response.

### Assistant bubble continuation

1. Open Copilot.
2. Send `hello`.
3. Confirm the assistant bubble height fits one short sentence.
4. Send a prompt that produces a long evidence or file-list answer.
5. Confirm the long answer wraps normally and does not overflow.
6. Confirm the composer remains compact.
7. Confirm assistant copy and user copy/edit controls still work.

### User bubble continuation

1. Open Copilot.
2. Send `hello`.
3. Confirm the user bubble is compact.
4. Confirm the assistant bubble is compact.
5. Send `how are u`.
6. Confirm both user and assistant bubbles fit their content naturally.
7. Hover or focus the user message and confirm copy/edit controls still work.
8. Edit a user message and confirm the inline editor still works.
9. Confirm the composer remains compact.
10. Send a long user message and confirm it wraps normally.

## Remaining risks

No browser backend was connected in this session, so interactive visual verification could not be automated. Automated syntax and source-contract coverage passed, but the manual steps above should still be completed in a supported browser at desktop and narrow/mobile widths. The fix uses standard flexbox, textarea sizing, and overflow behavior, so browser compatibility risk is low.
