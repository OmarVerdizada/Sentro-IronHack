# P4AB Structured Follow-up Regression Fix Report

## Root cause

P4A/P4B introduced an earlier brainmap/verbalizer path that could classify short follow-ups such as `nə etməliyəm`, `step by step başa sal`, and `what i must do` as ambiguous/meta fallback instead of structured DSPM remediation. The controlled verbalizer also had a generic Azerbaijani fallback string, `Bu cavabı təhlükəsiz və qısa formada saxlayıram.`, which could become visible to users.

Selected finding state was incomplete: single shown findings were stored as shown items, but not consistently promoted to a safe current selected finding. Explicit filename turns could also be out-prioritized by active scope/list context.

## Routing order fix

Added a pre-dispatch structured route for selected-finding remediation/detail follow-ups. It runs before route dispatcher, response brainmap fallback, and controlled verbalizer fallback, but it defers to existing aggregate/list/teaching/professional routes when the user asks about a set, asks for a new random/top finding, references numbered items, asks general advice, or uses legacy `about this` planner-backed phrasing.

## Selected finding persistence fix

When one concrete finding is shown, safe selected metadata is written to `current_item`, `last_item`, and structured payload state. Stored fields are safe identifiers only: filename, severity, risk score, risk types, scan id, metric, and source. Raw file contents and raw sensitive values are not stored.

## Remediation follow-up signal group

Added `ACTION_ADVICE_OR_REMEDIATION_FOLLOWUP`-style grouped detection for Azerbaijani and English action/advice/remediation phrases, including `nə etməliyəm`, `nə məsləhət görürsən`, `step by step`, `how to fix`, `what i must do`, and remediation/recommendation language.

## Explicit filename override behavior

Explicit filenames in the current user message are extracted before scope/random/top selection. The exact filename is resolved against scan findings and rendered as selected finding detail. Existing multi-item shown lists are preserved so later explicit list references like “last critical alert” still work.

## Controlled verbalizer boundary

Selected-finding remediation is rendered by deterministic structured remediation and returns provider-final false. The controlled verbalizer is not used for this route, and metadata marks structured rendering.

## Forbidden fallback text removal

The visible internal fallback `Bu cavabı təhlükəsiz və qısa formada saxlayıram.` was removed from the controlled verbalizer fallback path. Structured no-context remediation now asks for a finding filename or asks the user to request one selected finding.

## Files changed

- `backend/copilot/service.py`
- `backend/copilot/session_context.py`
- `backend/copilot/response_brainmap.py`
- `backend/copilot/controlled_verbalizer.py`
- `backend/copilot/remediation_policy.py`
- `backend/copilot/skill_renderers.py`
- `backend/copilot/professional_workflows.py`
- `tests/test_p4ab_structured_followup_regression.py`
- `docs/p4ab_structured_followup_regression_fix_report.md`

## Tests added/updated

Added `tests/test_p4ab_structured_followup_regression.py` with coverage for selected finding persistence, short remediation follow-ups, random high advice, explicit filename override, no-context clarification, forbidden fallback text, and P4AB metadata.

## Commands run

- `git status`
- `git branch --show-current`
- `git log --oneline -8`
- `python -m compileall backend/copilot`
- `python -m unittest tests.test_p4ab_structured_followup_regression -v`
- `python -m unittest tests.test_p4b_controlled_verbalizer_runtime tests.test_p4b_verbalizer_timeout_fallback tests.test_p4b_natural_variation_policy tests.test_p4b_brainmap_validation -v`
- `python -m unittest tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage tests.test_p4a_brainmap_provider_policy -v`
- `python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation -v`
- `python -m unittest tests.test_p2_conversation_polish_gate tests.test_p2_answer_invariants tests.test_p2_adversarial_phrase_matrix -v`
- `python -m unittest tests.test_p3_fast_situation_arbiter tests.test_p3_capability_typo_no_think tests.test_p3_script_truncation_polish -v`
- `python -m unittest tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v`
- `python -m unittest tests.test_provider_health_circuit_breaker tests.test_model_status_route tests.test_compliment_fastpath_model_down -v`
- `python -m unittest tests.test_zero_provider_performance_pass -v`
- `python -m unittest tests.test_greeting_status_simple_fast_paths tests.test_zero_provider_small_talk -v`
- `python -m unittest discover tests`

## Full test result

Final full discovery result: `Ran 887 tests in 116.953s - OK`.

Final compile result: `python -m compileall backend/copilot` completed successfully.

## Remaining limitations

The selected-remediation route intentionally defers legacy `what should I do about this?` to the existing planner-backed pronoun route for backward compatibility. The new deterministic route covers the requested short follow-up phrases and avoids controlled verbalizer/provider-final replacement.
