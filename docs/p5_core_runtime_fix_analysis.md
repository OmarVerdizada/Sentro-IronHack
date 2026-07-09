# P5 Core Runtime Fix — Analysis

Date: 2026-07-08 · Branch: `copilotv2` · Companion: `docs/p5_core_runtime_fix_report.md`

Scope (from the targeted runtime reports' recommended cleanup order, steps 1–3):

1. EvidenceSensitive classifier (code-debt item 1.4 — critical, hallucination risk)
2. Correction / severity / language detector consolidation (items 1.1–1.3)
3. CorrectionController (item 1.1 handling + architecture report section I)

## Reports read

- `docs/targeted_runtime_code_debt_report.md` (primary blueprint)
- `docs/targeted_runtime_architecture_analysis.md` (primary blueprint)
- `docs/dspm_ai_copilot_overall_report_en.md` (product goal)
- `docs/dspm_copilot_root_quality_fix_report.md` / `_analysis.md`
- `docs/model_upgrade_implementation_report.md` / `_benchmark_report.md` (headers)
- `docs/english_first_real_ui_regression_fix_report.md`,
  `docs/english_first_ai_reachability_fix_report.md`,
  `docs/language_runtime_analyze_fix_report.md` (context; verified against source)

## Root causes verified against source

### 1. Evidence sensitivity was a quantity-keyed, message-only bolt-on

`service._is_evidence_sensitive_question` (service.py:1005 before the fix)
required an evidence noun **and** a quantity word, and the gate at the
provider-final branch fired only for `plan.task_type == "general"`.
Verified consequences:

- Explanation-style fact assertions ("why is this high?", "is this
  critical?", "how risky is our environment") had a severity/posture noun but
  no quantity term → classifier returned False → free provider-final call
  could rationalize a severity it never verified.
- The helper read only the current message: a bare "and the rest?" after a
  count/distribution answer carried no signal, even though session context
  (`last_count_scope_severities`, `last_answer_type`) proved the follow-up
  was about DSPM facts.
- Any plan that reached the provider-final branch with a task type other
  than `"general"` bypassed the gate entirely.

### 2. Correction/severity detection was scattered with drifted phrase lists

Verified drift at the time of analysis:

- `route_dispatcher.detect_wrong_route_complaint` **lacked** the
  "that is incorrect / incorrect answer" family that `service` and `planner`
  had (added in the root-quality pass to only two of the three copies). A
  wrong-numbers complaint matched at different layers depending on which
  code path ran first.
- `_mentioned_severities` existed twice with byte-identical spec tables
  (`intent_router.py:167`, `planner.py:685`) — one more edit away from drift.
- `_detect_count_conflict_explanation` / `_detect_why_previous_answer` had
  three near-copies (service, dispatcher, planner) with different
  previous-answer marker lists ("yazdiniz", "evvelki" present in some).

### 3. Correction handling was not a controller

- No typed correction model: each call site re-derived "is this a severity
  correction" ad hoc.
- `conversation_state.mark_failed_route` existed but **nothing wrote it**
  except one hardcoded site (`service.py:2414`, aggregate complaints), and
  **nothing consulted it**: after "I didn't ask for that" about a
  selected-finding answer, `current_item` survived and an ambiguous "give me
  details" follow-up re-selected the same rejected route.
- Correction turns did not record which route was rejected.

## Chosen approach

Follow the code-debt report's order exactly; keep changes narrow and
behavior-preserving where the item is a consolidation:

1. **`backend/copilot/evidence_sensitivity.py`** — first-class classifier
   returning a typed `EvidenceDecision` (`mode`, `topic`, `reason`):
   - preserves the existing noun+quantity and definitional-exemption
     behavior verbatim;
   - adds fact-assertion patterns (why-is-this-severity, is-this-severity,
     classified-as, how-risky-is-environment, posture-rundown) with a
     negative lookahead so generic adjective uses ("high security
     standards") stay exempt;
   - adds context inheritance: short follow-ups (≤6 words with a
     continuation cue or severity token) are evidence-sensitive when session
     context shows a previous count/list/distribution answer.
   - The service gate now runs the classifier (with session state) for
     **every** plan reaching the provider-final branch except
     contract-tested `small_talk` / `capability_help` plans (fact-free by
     construction; exempting them avoids re-routing "can you count alerts?"
     capability questions into clarifications).

2. **`backend/copilot/correction_detection.py`** — the only home for the
   wrong-route / count-conflict / why-previous phrase families (union of the
   three drifted copies); `severity.mentioned_severities` — the only home
   for the severity-mention spec table. `service`, `route_dispatcher`,
   `planner`, `intent_router` delegate. Language detection was already
   single-sourced in `language_service` (service delegates); the correction
   controller adds directive-aware requested-language resolution on top.

3. **`backend/copilot/correction_controller.py`** — typed
   `CorrectionType` (`count_conflict`, `wrong_fact`, `wrong_route`,
   `meta_why`, `wrong_language`) + `CorrectionDecision` carrying the
   rejected route (from `last_task_type`/`last_answer_type`),
   `needs_evidence_recheck`, `requested_language`, and
   `clear_selected_finding`. Service correction turns persist
   `last_failed_route` + `last_user_correction` via a new `extra_state`
   parameter on `_meta_no_provider_response`, and wrong-route corrections
   drop `current_item`. The planner consults the rejected-route memory: an
   ambiguous details follow-up after a rejected selected-finding route
   yields a clarification instead of re-running the rejected route.

## What was deliberately NOT changed (per the reports' "do not change yet")

- The `_controlled_verbalizer_runtime_block_reason` evidence hard-block.
- The deterministic renderers (still the only source of DSPM facts).
- The six-layer routing structure (consolidation step 6 — out of scope).
- No new English phrases were bolted onto AZ-first phrase lists; the
  consolidation keeps existing behavior and the classifier uses
  language-neutral signals (nouns, patterns, context) rather than new
  canned replies.
