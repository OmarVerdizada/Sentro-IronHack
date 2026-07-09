"""P6 runtime consolidation tests.

Covers:
- typed TaskType registry completeness and legacy-parity of the
  controlled-verbalizer policy (no behavior change vs the old prefix rule);
- dispatch policy derived from typed task metadata;
- canonical state write/read consistency through state_writer, including
  rejected-route persistence and TaskFrame survival;
- routing authority: one joint Situation/Route decision equal to the layers
  it consolidates, with no conflicting duplicate decision;
- the runtime verbalizer gate still blocks protected/evidence tasks.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from backend.copilot import (
    correction_controller,
    response_brainmap,
    route_dispatcher,
    routing_authority,
    situation_classifier,
    state_writer,
    task_types,
)
from backend.copilot.conversation_state import ConversationState
from backend.copilot.planner import TaskType
from backend.copilot.service import _controlled_verbalizer_runtime_block_reason


# The pre-P6 string rule, kept verbatim as the parity oracle.
_LEGACY_PREFIXES = (
    "severity_", "count_", "critical_", "selected_", "aggregate_", "artifact_",
    "scan_", "remediation_", "risk_", "finding_", "fix_", "manager_",
    "technical_", "professional_",
)
_LEGACY_PROTECTED_SET = {
    "list", "list_plus_remediation", "teaching", "model_status",
    "provider_unavailable", "previous_answer", "why_previous_answer",
    "why_misunderstood_previous_request", "complaint_about_wrong_route",
    "cancel_current_topic", "language_switch",
}


def _legacy_block_reason(task: str) -> str | None:
    if task == "general":
        return "provider_final_required"
    if task.startswith(_LEGACY_PREFIXES) or task in _LEGACY_PROTECTED_SET:
        return "structured_renderer_required"
    return None


class TypedTaskRegistryTests(unittest.TestCase):
    def test_registry_covers_every_planner_task_type(self):
        missing = [name for name in TaskType.__args__ if name not in task_types.TASK_REGISTRY]
        self.assertEqual(missing, [])

    def test_registry_policy_matches_legacy_string_rule(self):
        """The typed policy must be behavior-identical to the old prefix/set
        rule for every registered task and every legacy prefix family —
        except the documented P7 fact-free meta exceptions, which are
        deliberately verbalizer-eligible now."""
        probes = set(task_types.TASK_REGISTRY) - task_types.FACT_FREE_META_TASKS
        # P7 additions have no legacy equivalent; check them separately below.
        probes -= {"product_overview", "product_features", "filter_howto", "navigation_help", "alert_types_breakdown"}
        probes.update(f"{prefix}dynamic_probe" for prefix in _LEGACY_PREFIXES)
        probes.update({"totally_unknown_task", "rerender_previous_answer", "triage_priorities", ""})
        for task in sorted(probes):
            with self.subTest(task=task):
                self.assertEqual(
                    task_types.verbalizer_block_reason(task),
                    _legacy_block_reason(task),
                )

    def test_fact_free_meta_tasks_are_verbalizer_eligible(self):
        for task in sorted(task_types.FACT_FREE_META_TASKS):
            with self.subTest(task=task):
                self.assertIsNone(task_types.verbalizer_block_reason(task))

    def test_alert_type_breakdown_stays_fact_frozen(self):
        self.assertEqual(
            task_types.verbalizer_block_reason("alert_types_breakdown"),
            "structured_renderer_required",
        )
        self.assertTrue(task_types.requires_evidence("alert_types_breakdown"))

    def test_unknown_task_resolution_sources(self):
        self.assertEqual(task_types.resolve_task("severity_count").source, "registry")
        self.assertEqual(task_types.resolve_task("severity_count_subset").source, "legacy_prefix")
        self.assertEqual(task_types.resolve_task("something_new").source, "default")

    def test_evidence_flag_from_typed_metadata(self):
        self.assertTrue(task_types.requires_evidence("severity_count"))
        self.assertTrue(task_types.requires_evidence("count_scope_probe"))
        self.assertFalse(task_types.requires_evidence("small_talk"))
        self.assertFalse(task_types.requires_evidence("clarification"))


class RuntimeVerbalizerGateTests(unittest.TestCase):
    """The service-level gate composed with the typed policy still blocks
    protected tasks and provider-final tasks."""

    @staticmethod
    def _brainmap(family):
        return SimpleNamespace(situation=SimpleNamespace(family=family))

    @staticmethod
    def _response(task_type, sources=None):
        return SimpleNamespace(task_type=task_type, sources=sources or [])

    def test_protected_task_blocked_by_name(self):
        reason = _controlled_verbalizer_runtime_block_reason(
            self._response("severity_count"), {}, self._brainmap(response_brainmap.BrainmapFamily.SOCIAL)
        )
        self.assertEqual(reason, "structured_renderer_required")

    def test_dynamic_prefixed_task_blocked_by_name(self):
        reason = _controlled_verbalizer_runtime_block_reason(
            self._response("severity_count_subset"), {}, self._brainmap(response_brainmap.BrainmapFamily.SOCIAL)
        )
        self.assertEqual(reason, "structured_renderer_required")

    def test_general_task_requires_provider_final(self):
        reason = _controlled_verbalizer_runtime_block_reason(
            self._response("general"), {}, self._brainmap(response_brainmap.BrainmapFamily.SOCIAL)
        )
        self.assertEqual(reason, "provider_final_required")

    def test_evidence_metadata_blocks_regardless_of_task(self):
        reason = _controlled_verbalizer_runtime_block_reason(
            self._response("small_talk"), {"evidence_count": 3}, self._brainmap(response_brainmap.BrainmapFamily.SOCIAL)
        )
        self.assertEqual(reason, "evidence_required")

    def test_social_task_stays_verbalizer_eligible(self):
        reason = _controlled_verbalizer_runtime_block_reason(
            self._response("small_talk"), {}, self._brainmap(response_brainmap.BrainmapFamily.SOCIAL)
        )
        self.assertIsNone(reason)


class CanonicalStateWriterTests(unittest.TestCase):
    def test_answer_envelope_write_and_typed_read(self):
        context: dict = {}
        state_writer.record_answer_envelope(
            context, task_type="severity_count", answer_summary="High: 2", answer_text="High: 2", language="en"
        )
        context = state_writer.sync(context)
        state = ConversationState.from_legacy_context(context)
        self.assertEqual(context["last_task_type"], "severity_count")
        self.assertEqual(state.last_answer.answer_type, "severity_count")
        self.assertEqual(context["conversation_state_v2"]["last_answer"]["answer_type"], "severity_count")

    def test_answer_type_preserved_like_legacy_or_semantics(self):
        context = {"last_answer_type": "severity_count_subset"}
        state_writer.record_answer_envelope(context, task_type="why_previous_answer")
        self.assertEqual(context["last_answer_type"], "severity_count_subset")
        self.assertEqual(context["last_task_type"], "why_previous_answer")

    def test_rejected_route_persists_through_sync_and_typed_view(self):
        session = {"last_task_type": "severity_findings_list"}
        decision = correction_controller.resolve_correction("i did not ask for that", session)
        self.assertIsNotNone(decision)
        effects = correction_controller.correction_state_effects(decision, "that is not what I asked")
        context = state_writer.record_correction_effects(dict(session), effects)
        context = state_writer.sync(context)
        state = ConversationState.from_legacy_context(context)
        self.assertEqual(state.last_failed_route, "severity_findings_list")
        self.assertEqual(context["conversation_state_v2"]["last_failed_route"], "severity_findings_list")
        self.assertTrue(state.last_user_correction)

    def test_selected_finding_and_shown_items_roundtrip(self):
        context: dict = {}
        item = {"name": "payroll.xlsx", "severity": "HIGH", "risk_score": 88, "scan_id": "scan-1"}
        state_writer.record_selected_finding(context, item)
        state_writer.record_shown_items(context, [item], scan_id="scan-1")
        context = state_writer.sync(context)
        state = ConversationState.from_legacy_context(context)
        self.assertIsNotNone(state.selected_finding)
        self.assertEqual(state.selected_finding.name, "payroll.xlsx")
        self.assertEqual(state.focus_entity.entity_type, "selected_finding")
        self.assertEqual(len(state.last_shown_items.items), 1)

    def test_clear_selected_finding(self):
        context = {"current_item": {"name": "a.txt", "severity": "LOW"}}
        state_writer.clear_selected_finding(context)
        context = state_writer.sync(context)
        self.assertIsNone(ConversationState.from_legacy_context(context).selected_finding)

    def test_legacy_raw_dict_writers_still_readable(self):
        """Old callers that mutate raw keys keep working: the typed view is
        derived from legacy keys, not from v2 alone."""
        context = {
            "current_item": {"name": "legacy.txt", "severity": "MEDIUM"},
            "last_failed_route": "old_route",
            "last_requested_severity": "medium",
        }
        state = ConversationState.from_legacy_context(context)
        self.assertEqual(state.selected_finding.name, "legacy.txt")
        self.assertEqual(state.last_failed_route, "old_route")
        self.assertEqual(state.last_requested_severity, "MEDIUM")

    def test_task_frame_survives_canonical_sync(self):
        from backend.copilot import task_frame_controller
        frame = task_frame_controller.create_count_frame(
            message="how many high alerts", severity="HIGH", scan_id="scan-1", source_route_id="test"
        ).to_dict()
        context = {"active_task_frame": frame}
        context = state_writer.sync(context)
        self.assertTrue(context.get("active_task_frame"))
        state = ConversationState.from_legacy_context(context)
        self.assertTrue(state.active_task_frame)


class RoutingAuthorityTests(unittest.TestCase):
    def _decide(self, message: str, session: dict | None = None):
        return routing_authority.decide(
            message=message,
            normalized_message="",
            target_language="en",
            session_state=session or {},
        )

    def test_outcome_matches_underlying_layers(self):
        """The consolidated decision must equal what the individual layers
        return on identical inputs — no second divergent decision."""
        message = "i did not ask for that"
        session = {"last_task_type": "severity_findings_list"}
        outcome = self._decide(message, session)
        direct = route_dispatcher.dispatch(route_dispatcher.RouteDispatchContext(
            message=message, normalized_message="", target_language="en", legacy_context=session,
        ))
        self.assertIsNotNone(outcome.dispatch_decision)
        self.assertIsNotNone(direct)
        self.assertEqual(outcome.dispatch_decision.route_id, direct.route_id)
        self.assertEqual(outcome.dispatch_decision.priority, direct.priority)
        direct_situation = situation_classifier.classify_situation(
            situation_classifier.SituationClassificationContext(
                message=message, normalized_message="", target_language="en",
                legacy_context=session, last_answer_type="severity_findings_list",
            )
        )
        if direct_situation is not None:
            self.assertIsNotNone(outcome.situation_decision)
            self.assertEqual(
                outcome.situation_decision.situation_id,
                direct_situation.situation_id,
            )

    def test_classifier_fields_merged_into_dispatch_metadata(self):
        outcome = self._decide("i did not ask for that", {"last_task_type": "severity_findings_list"})
        if outcome.dispatch_decision is not None and outcome.situation_decision is not None:
            self.assertIn("_situation_classifier_fields", outcome.dispatch_decision.metadata)

    def test_no_early_route_for_plain_dspm_question(self):
        outcome = self._decide("how many high findings do we have?")
        self.assertIsNone(outcome.dispatch_decision)
        self.assertTrue(outcome.task_frame_compatible)

    def test_correction_route_not_task_frame_compatible(self):
        outcome = self._decide("i did not ask for that", {"last_task_type": "severity_findings_list"})
        self.assertEqual(outcome.route_id, "wrong_route_complaint")
        self.assertFalse(outcome.task_frame_compatible)

    def test_language_complaint_route_wins_over_frames(self):
        outcome = self._decide("why are you answering in azerbaijani?", {"active_task_frame": {"frame_id": "tf"}})
        self.assertEqual(outcome.route_id, "language_complaint")
        self.assertFalse(outcome.task_frame_compatible)

    def test_audit_metadata_matches_dispatcher_metadata(self):
        outcome = self._decide("i did not ask for that", {"last_task_type": "severity_findings_list"})
        self.assertEqual(
            outcome.audit_metadata(),
            route_dispatcher.decision_metadata(outcome.dispatch_decision),
        )


if __name__ == "__main__":
    unittest.main()
