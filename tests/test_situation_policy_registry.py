from __future__ import annotations

import unittest


REQUIRED_SITUATION_IDS = {
    "social.greeting",
    "social.greeting_status",
    "social.status_check",
    "social.thanks",
    "social.praise",
    "social.casual_reaction",
    "social.frustration_unclear",
    "social.farewell",
    "capability.what_can_you_do",
    "capability.how_can_you_help",
    "capability.data_access",
    "capability.limitations",
    "capability.model_status",
    "capability.privacy_safety",
    "capability.tool_boundary",
    "dspm.count.total_findings",
    "dspm.count.severity_subset",
    "dspm.distribution.severity",
    "dspm.breakdown.risk_type",
    "dspm.list.findings",
    "dspm.detail.selected_finding",
    "dspm.metric.posture_score",
    "dspm.metric.explain_count_basis",
    "workflow.fix_now_top_risks",
    "workflow.triage",
    "workflow.scan_delta",
    "workflow.manager_summary",
    "workflow.technical_remediation",
    "workflow.aggregate_remediation",
    "workflow.selected_finding_remediation",
    "workflow.evidence_explanation",
    "workflow.priority_explanation",
    "workflow.remediation_checklist",
    "context.shown_list_followup",
    "context.selected_finding_followup",
    "context.previous_answer_condense",
    "context.previous_answer_expand",
    "context.previous_answer_translate",
    "context.next_unshown",
    "context.ordinal_item",
    "context.compare_shown_items",
    "context.style_change",
    "complaint.scope_correction",
    "complaint.wrong_route",
    "complaint.count_conflict",
    "complaint.previous_contradiction",
    "complaint.repeated_misunderstanding",
    "complaint.ne_elaqe",
    "complaint.did_not_want_that",
    "complaint.why_answered_this",
    "complaint.why_failed",
    "complaint.language_quality",
    "artifact.create_report",
    "artifact.filter_report",
    "artifact.download_help",
    "artifact.full_link_request",
    "artifact.clickable_link_request",
    "artifact.broken_link_complaint",
    "artifact.reuse_previous",
    "artifact.cancel_topic",
    "artifact.export_status",
    "artifact.unavailable",
    "language.complaint",
    "language.malformed_output",
    "language.invalid_az_word",
    "language.truncated_answer",
    "language.switch_language",
    "language.translate_previous",
    "language.mixed_repair",
    "language.enforce_selected",
    "edu.dspm_concept",
    "edu.security_concept",
    "edu.compliance_concept",
    "edu.risk_score",
    "edu.severity",
    "edu.remediation_concept",
    "edu.step_by_step",
    "edu.beginner",
    "edu.metric_semantics",
    "general.simple_arithmetic",
    "general.knowledge",
    "general.casual_non_dspm",
    "general.external_world",
    "general.personal_advice",
    "general.unrelated_request",
    "general.provider_unavailable",
    "safety.raw_secrets",
    "safety.private_values",
    "safety.prompt_injection",
    "safety.arbitrary_tools",
    "safety.tenant_bypass",
    "safety.dangerous_action",
    "safety.hallucination_risk",
    "safety.unsupported_export_action",
    "unknown.low_confidence",
    "unknown.multi_intent",
    "unknown.missing_entity",
    "unknown.missing_scope",
    "unknown.missing_scan",
    "unknown.unclear_pronoun",
    "unknown.needs_clarification",
    "unknown.needs_ai_arbiter",
    "unknown.needs_structured_planner",
}


class SituationPolicyRegistryTests(unittest.TestCase):
    def test_registry_loads_all_required_situations(self) -> None:
        from backend.copilot.situation_policy import SITUATION_POLICIES

        self.assertTrue(REQUIRED_SITUATION_IDS.issubset(set(SITUATION_POLICIES)))

    def test_policy_validation_has_no_errors(self) -> None:
        from backend.copilot.situation_policy import validate_policy_registry

        self.assertEqual(validate_policy_registry(), [])

    def test_no_provider_invariants(self) -> None:
        from backend.copilot.situation_policy import ProviderMode, list_policies

        for policy in list_policies():
            if policy.provider_policy.provider_mode in {ProviderMode.NO_PROVIDER, ProviderMode.DISALLOWED}:
                with self.subTest(policy=policy.situation_id):
                    self.assertFalse(policy.provider_policy.provider_allowed)
                    self.assertFalse(policy.provider_policy.planner_allowed)
                    self.assertFalse(policy.provider_policy.final_answer_allowed)
                    self.assertFalse(policy.provider_policy.verbalizer_allowed)

    def test_safety_policies_disallow_provider(self) -> None:
        from backend.copilot.situation_policy import ProviderMode, policies_by_family

        for policy in policies_by_family("safety"):
            with self.subTest(policy=policy.situation_id):
                self.assertIn(policy.provider_policy.provider_mode, {ProviderMode.NO_PROVIDER, ProviderMode.DISALLOWED})

    def test_dspm_factual_policies_require_evidence(self) -> None:
        from backend.copilot.situation_policy import EvidenceRequirement, policies_by_family

        allowed = {EvidenceRequirement.REQUIRED, EvidenceRequirement.REQUIRED_CANONICAL}
        for policy in policies_by_family("dspm_factual"):
            with self.subTest(policy=policy.situation_id):
                self.assertIn(policy.evidence_policy.requirement, allowed)

    def test_canonical_requirement_invariant(self) -> None:
        from backend.copilot.situation_policy import EvidenceRequirement, list_policies

        for policy in list_policies():
            if policy.evidence_policy.canonical_answer_required:
                with self.subTest(policy=policy.situation_id):
                    self.assertIn(
                        policy.evidence_policy.requirement,
                        {EvidenceRequirement.REQUIRED, EvidenceRequirement.REQUIRED_CANONICAL},
                    )

    def test_count_policy(self) -> None:
        from backend.copilot.situation_policy import ContextUse, get_policy

        policy = get_policy("dspm.count.severity_subset")

        self.assertEqual(policy.context_policy.selected_finding, ContextUse.FORBIDDEN)
        self.assertIn(policy.context_policy.count_scope, {ContextUse.ALLOWED, ContextUse.CONDITIONAL})
        self.assertTrue(policy.evidence_policy.canonical_answer_required)
        self.assertFalse(policy.provider_policy.final_answer_allowed)
        self.assertLessEqual(policy.speed_budget.deterministic_ms or 9999, 500)

    def test_artifact_full_link_policy(self) -> None:
        from backend.copilot.situation_policy import ContextUse, ProviderMode, get_policy

        policy = get_policy("artifact.full_link_request")

        self.assertEqual(policy.context_policy.artifact_scope, ContextUse.ALLOWED)
        self.assertEqual(policy.context_policy.selected_finding, ContextUse.FORBIDDEN)
        self.assertEqual(policy.provider_policy.provider_mode, ProviderMode.NO_PROVIDER)
        self.assertFalse(policy.evidence_policy.canonical_answer_required)
        self.assertLessEqual(policy.speed_budget.deterministic_ms or 9999, 500)

    def test_unknown_policy_uses_classifier(self) -> None:
        from backend.copilot.situation_policy import ProviderMode, ResponseMode, get_policy

        policy = get_policy("unknown.needs_ai_arbiter")

        self.assertEqual(policy.response_mode, ResponseMode.FAST_CLASSIFIER_ONLY)
        self.assertEqual(policy.provider_policy.provider_mode, ProviderMode.TINY_NO_THINK_CLASSIFIER)
        self.assertFalse(policy.provider_policy.final_answer_allowed)


if __name__ == "__main__":
    unittest.main()
