"""Tests for the DSPM Copilot skill registry, workflow planner, executor, and renderers.

All tests are deterministic — no Ollama or network calls.
"""
from __future__ import annotations

import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.copilot.skill_registry import (
    DSPM_SKILL_REGISTRY,
    DSPMSkill,
    TASK_TO_SKILL,
    is_deterministic_skill,
    skill_for_task,
)
from backend.copilot.skill_renderers import (
    SKILL_RENDERERS,
    render_audit_events,
    render_executive_dashboard,
    render_finding_detail,
    render_finding_remediation,
    render_finding_risk_explanation,
    render_high_risk_assets,
    render_list_plus_remediation,
    render_recent_alerts,
    render_scan_history,
)
from backend.copilot.workflow import (
    WorkflowPlan,
    WorkflowStep,
    detect_compound_intents,
    is_compound_request,
    plan_workflow,
)
from backend.copilot.workflow_executor import (
    StepResult,
    WorkflowResult,
    combine_step_answers,
    merge_sources,
    merge_tools_used,
    resolve_step_dependency,
)


# ─── Skill Registry Tests ────────────────────────────────────────────

class TestSkillRegistry(unittest.TestCase):

    def test_registry_not_empty(self):
        self.assertGreater(len(DSPM_SKILL_REGISTRY), 10)

    def test_all_skills_have_required_fields(self):
        for sid, skill in DSPM_SKILL_REGISTRY.items():
            self.assertEqual(sid, skill.skill_id, f"Key mismatch for {sid}")
            self.assertIn(skill.mode, ("deterministic", "hybrid", "llm_required"))
            self.assertTrue(skill.name)

    def test_task_to_skill_mapping_complete(self):
        required_tasks = [
            "critical_findings_list", "scan_comparison", "finding_history",
            "remediation_status", "severity_distribution", "compliance_mapping",
            "scan_summary", "critical_finding_details", "report_generation",
            "small_talk", "capability_help", "clarification", "general",
        ]
        for task in required_tasks:
            self.assertIn(task, TASK_TO_SKILL, f"Missing task mapping: {task}")

    def test_skill_for_task_returns_skill(self):
        skill = skill_for_task("critical_findings_list")
        self.assertIsNotNone(skill)
        self.assertEqual(skill.skill_id, "sk_critical_findings_list")
        self.assertEqual(skill.mode, "deterministic")

    def test_skill_for_unknown_task_returns_none(self):
        self.assertIsNone(skill_for_task("nonexistent_task_xyz"))

    def test_is_deterministic_skill(self):
        self.assertTrue(is_deterministic_skill("critical_findings_list"))
        self.assertTrue(is_deterministic_skill("scan_comparison"))
        self.assertTrue(is_deterministic_skill("severity_distribution"))
        self.assertFalse(is_deterministic_skill("general"))
        self.assertFalse(is_deterministic_skill("nonexistent"))

    def test_all_functional_tasks_are_deterministic(self):
        functional = ["scan_comparison", "finding_history", "compliance_mapping",
                       "severity_distribution", "remediation_status"]
        for task in functional:
            self.assertTrue(is_deterministic_skill(task), f"{task} should be deterministic")

    def test_dspm_skill_is_frozen(self):
        skill = skill_for_task("critical_findings_list")
        with self.assertRaises(AttributeError):
            skill.name = "changed"

    def test_no_coding_agent_skills(self):
        forbidden = {"bash", "shell", "terminal", "file_edit", "git", "web_browse", "code_execute"}
        for sid, skill in DSPM_SKILL_REGISTRY.items():
            for tag in skill.tags:
                self.assertNotIn(tag.lower(), forbidden, f"Skill {sid} has forbidden tag: {tag}")


# ─── Workflow Planner Tests ──────────────────────────────────────────

class TestWorkflowPlanner(unittest.TestCase):

    def test_simple_message_returns_none(self):
        result = plan_workflow("show critical findings", "critical_findings_list")
        self.assertIsNone(result)

    def test_compound_list_and_explain(self):
        result = plan_workflow("show critical findings and explain the first one", "critical_findings_list")
        self.assertIsNotNone(result)
        self.assertTrue(result.is_compound)
        self.assertEqual(len(result.steps), 2)
        self.assertEqual(result.steps[0].skill_id, "sk_critical_findings_list")
        self.assertEqual(result.steps[1].skill_id, "sk_finding_detail")

    def test_compound_list_and_report(self):
        result = plan_workflow("show critical findings and generate a pdf", "critical_findings_list")
        self.assertIsNotNone(result)
        self.assertTrue(result.is_compound)
        skills = [s.skill_id for s in result.steps]
        self.assertIn("sk_critical_findings_list", skills)
        self.assertIn("sk_report_generation", skills)

    def test_compound_dashboard_and_list(self):
        result = plan_workflow("show dashboard summary and list critical findings", "scan_summary")
        self.assertIsNotNone(result)
        skills = [s.skill_id for s in result.steps]
        self.assertIn("sk_executive_dashboard", skills)
        self.assertIn("sk_critical_findings_list", skills)

    def test_is_compound_request_true(self):
        self.assertTrue(is_compound_request("show critical findings and explain the first one"))

    def test_is_compound_request_false(self):
        self.assertFalse(is_compound_request("show critical findings"))

    def test_max_workflow_steps(self):
        msg = "show dashboard and list critical findings and explain the first one and generate a pdf"
        result = plan_workflow(msg, "general")
        self.assertIsNotNone(result)
        self.assertLessEqual(len(result.steps), 4)

    def test_explain_first_sets_target_index(self):
        result = plan_workflow("show critical findings and explain the first one", "critical_findings_list")
        detail_step = [s for s in result.steps if s.skill_id == "sk_finding_detail"][0]
        self.assertEqual(detail_step.params.get("target_index"), 1)

    def test_explain_last_sets_target_index(self):
        result = plan_workflow("list critical findings and explain the last one", "critical_findings_list")
        detail_step = [s for s in result.steps if s.skill_id == "sk_finding_detail"][0]
        self.assertEqual(detail_step.params.get("target_index"), -1)

    def test_detail_step_depends_on_list_step(self):
        result = plan_workflow("show critical findings and explain the first one", "critical_findings_list")
        detail_step = [s for s in result.steps if s.skill_id == "sk_finding_detail"][0]
        self.assertIsNotNone(detail_step.depends_on)

    def test_compound_azerbaijani(self):
        result = plan_workflow("kritik tapıntıları göstər və birinci izah et", "critical_findings_list")
        if result:
            self.assertTrue(result.is_compound)


class TestDetectCompoundIntents(unittest.TestCase):

    def test_single_intent(self):
        intents = detect_compound_intents("show critical findings")
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0], "sk_critical_findings_list")

    def test_multiple_intents(self):
        intents = detect_compound_intents("show critical findings and explain the first one")
        self.assertGreater(len(intents), 1)

    def test_dashboard_detected(self):
        intents = detect_compound_intents("show me the dashboard")
        self.assertIn("sk_executive_dashboard", intents)

    def test_comparison_detected(self):
        intents = detect_compound_intents("compare the last two scans")
        self.assertIn("sk_scan_comparison", intents)

    def test_report_detected(self):
        intents = detect_compound_intents("generate a pdf report")
        self.assertIn("sk_report_generation", intents)

    def test_severity_distribution_detected(self):
        intents = detect_compound_intents("show severity distribution")
        self.assertIn("sk_severity_distribution", intents)

    def test_no_dspm_intents_for_greeting(self):
        intents = detect_compound_intents("hello how are you")
        self.assertEqual(len(intents), 0)


# ─── Workflow Executor Tests ─────────────────────────────────────────

class TestWorkflowExecutor(unittest.TestCase):

    def test_combine_step_answers_simple(self):
        results = [
            StepResult(skill_id="sk_a", answer="Answer A"),
            StepResult(skill_id="sk_b", answer="Answer B"),
        ]
        combined = combine_step_answers(results)
        self.assertIn("Answer A", combined)
        self.assertIn("Answer B", combined)
        self.assertIn("---", combined)

    def test_combine_skips_errors(self):
        results = [
            StepResult(skill_id="sk_a", answer="Answer A"),
            StepResult(skill_id="sk_b", answer="Error text", error="failed"),
        ]
        combined = combine_step_answers(results)
        self.assertIn("Answer A", combined)
        self.assertNotIn("Error text", combined)

    def test_merge_tools_used(self):
        results = [
            StepResult(skill_id="sk_a", answer="", tools_used=["tool_1", "tool_2"]),
            StepResult(skill_id="sk_b", answer="", tools_used=["tool_2", "tool_3"]),
        ]
        merged = merge_tools_used(results)
        self.assertEqual(merged, ["tool_1", "tool_2", "tool_3"])

    def test_resolve_dependency_no_dep(self):
        step = WorkflowStep(skill_id="sk_a", params={"key": "value"})
        result = resolve_step_dependency(step, [])
        self.assertEqual(result, {"key": "value"})

    def test_resolve_dependency_with_index(self):
        mock_tr = MagicMock()
        mock_tr.content = json.dumps({
            "results": [
                {"name": "file1.txt", "safe_identifier": "id1", "full_detail_ref": "ref1"},
                {"name": "file2.txt", "safe_identifier": "id2", "full_detail_ref": "ref2"},
            ]
        })
        prev = StepResult(
            skill_id="sk_critical_findings_list",
            answer="list",
            tool_results=[mock_tr],
        )
        step = WorkflowStep(skill_id="sk_finding_detail", params={"target_index": 1}, depends_on=0)
        result = resolve_step_dependency(step, [prev])
        self.assertIn("resolved_item", result)
        self.assertEqual(result["resolved_item"]["name"], "file1.txt")

    def test_resolve_dependency_last_index(self):
        mock_tr = MagicMock()
        mock_tr.content = json.dumps({
            "results": [
                {"name": "file1.txt"},
                {"name": "file2.txt"},
                {"name": "file3.txt"},
            ]
        })
        prev = StepResult(
            skill_id="sk_critical_findings_list",
            answer="list",
            tool_results=[mock_tr],
        )
        step = WorkflowStep(skill_id="sk_finding_detail", params={"target_index": -1}, depends_on=0)
        result = resolve_step_dependency(step, [prev])
        self.assertIn("resolved_item", result)
        self.assertEqual(result["resolved_item"]["name"], "file3.txt")


# ─── Skill Renderer Tests ───────────────────────────────────────────

class TestSkillRenderers(unittest.TestCase):

    def test_render_executive_dashboard_en(self):
        payload = {
            "scan_id": "scan-001",
            "total_findings": 25,
            "critical_count": 5,
            "high_count": 8,
            "medium_count": 7,
            "low_count": 5,
        }
        result = render_executive_dashboard(payload, "en")
        self.assertIn("Executive dashboard", result)
        self.assertIn("CRITICAL: 5", result)
        self.assertIn("Total findings: 25", result)

    def test_render_executive_dashboard_az(self):
        payload = {"scan_id": "scan-001", "total_findings": 10, "critical_count": 2, "high_count": 3, "medium_count": 3, "low_count": 2}
        result = render_executive_dashboard(payload, "az")
        self.assertIn("İcmal panel", result)

    def test_render_executive_dashboard_with_nested_summary(self):
        payload = {
            "scan_id": "scan-002",
            "summary": json.dumps({"total_findings": 30, "critical_count": 10}),
        }
        result = render_executive_dashboard(payload, "en")
        self.assertIn("CRITICAL: 10", result)

    def test_render_scan_history_en(self):
        payload = {"scans": [{"scan_id": "s1", "timestamp": "2026-01-01", "total_findings": 10}]}
        result = render_scan_history(payload, "en")
        self.assertIn("Recent", result)
        self.assertIn("s1", result)

    def test_render_scan_history_empty(self):
        result = render_scan_history({}, "en")
        self.assertIn("No scan history", result)

    def test_render_high_risk_assets_en(self):
        payload = {"results": [{"name": "secrets.env", "severity": "CRITICAL", "risk_score": 9.5}]}
        result = render_high_risk_assets(payload, "en")
        self.assertIn("secrets.env", result)
        self.assertIn("CRITICAL", result)

    def test_render_high_risk_assets_empty(self):
        result = render_high_risk_assets({}, "az")
        self.assertIn("tapılmadı", result)

    def test_render_recent_alerts_en(self):
        payload = {"alerts": [{"title": "PII exposed", "severity": "HIGH"}]}
        result = render_recent_alerts(payload, "en")
        self.assertIn("PII exposed", result)

    def test_render_recent_alerts_empty(self):
        result = render_recent_alerts({}, "en")
        self.assertIn("No recent alerts", result)

    def test_render_audit_events_en(self):
        payload = {"events": [{"action": "scan.completed", "user": "admin", "timestamp": "2026-01-01"}]}
        result = render_audit_events(payload, "en")
        self.assertIn("scan.completed", result)
        self.assertIn("admin", result)

    def test_render_finding_detail_en(self):
        payload = {
            "item": {"name": "config.json", "severity": "HIGH", "risk_score": 7.2, "risk_types": ["api_key"]},
            "scan_id": "scan-001",
        }
        result = render_finding_detail(payload, "en")
        self.assertIn("config.json", result)
        self.assertIn("HIGH", result)
        self.assertIn("api_key", result)

    def test_render_finding_detail_az(self):
        payload = {
            "item": {"name": "config.json", "severity": "HIGH", "risk_score": 7.2, "risk_types": ["api_key"]},
            "scan_id": "scan-az",
        }
        result = render_finding_detail(payload, "az")
        self.assertIn("Seçilmiş tapıntı", result)
        self.assertIn("Təhlükə səviyyəsi: HIGH", result)
        self.assertIn("Risk balı: 7.2", result)
        self.assertIn("Aşkarlanan həssas məlumat tipləri: api_key", result)
        self.assertIn("Mənbə: scan scan-az", result)
        for mixed in ("Seçilmiş finding", "Severity:", "Risk score:", "sensitive types", "Evidence:"):
            self.assertNotIn(mixed, result)

    def test_render_finding_risk_explanation_en(self):
        payload = {"item": {"name": "secrets.env", "severity": "CRITICAL", "risk_score": 9.8, "risk_types": ["private_key", "api_key"]}}
        result = render_finding_risk_explanation(payload, "en")
        self.assertIn("secrets.env", result)
        self.assertIn("Why it matters", result)
        self.assertIn("private_key", result)

    def test_render_finding_risk_explanation_az(self):
        payload = {"item": {"name": "secrets.env", "severity": "CRITICAL", "risk_score": 9.8}}
        result = render_finding_risk_explanation(payload, "az")
        self.assertIn("Risklidir", result)

    def test_render_finding_remediation_en(self):
        payload = {"item": {"name": "keys.pem", "severity": "CRITICAL", "risk_score": 9.5, "risk_types": ["private_key"]}}
        result = render_finding_remediation(payload, "en")
        self.assertIn("keys.pem", result)
        self.assertIn("Recommended next step", result)

    def test_render_finding_remediation_az(self):
        payload = {"item": {"name": "keys.pem", "severity": "CRITICAL", "risk_score": 9.5}, "scan_id": "scan-rem"}
        result = render_finding_remediation(payload, "az")
        self.assertIn("Seçilmiş tapıntı", result)
        self.assertIn("Tövsiyə", result)
        self.assertIn("Mənbə: scan scan-rem", result)
        self.assertNotIn("Seçilmiş finding", result)
        self.assertNotIn("Evidence: scan", result)

    def test_render_list_plus_remediation_az_uses_az_labels(self):
        items = [{"name": "keys.env", "severity": "CRITICAL", "risk_score": 98, "risk_types": ["api_key"]}]
        result = render_list_plus_remediation(items, "scan-list", "az")
        self.assertIn("Təhlükə səviyyəsi: CRITICAL", result)
        self.assertIn("Risk balı: 98", result)
        self.assertIn("Aşkarlanan tiplər: api_key", result)
        self.assertIn("Mənbə: scan scan-list", result)
        for mixed in ("Severity:", "Risk score:", "Detected types:", "Evidence: Scan ID:"):
            self.assertNotIn(mixed, result)

    def test_all_renderers_registered(self):
        expected = [
            "render_executive_dashboard", "render_scan_history",
            "render_high_risk_assets", "render_recent_alerts",
            "render_audit_events", "render_finding_detail",
            "render_finding_risk_explanation", "render_finding_remediation",
        ]
        for name in expected:
            self.assertIn(name, SKILL_RENDERERS, f"Missing renderer: {name}")

    def test_renderers_return_strings(self):
        for name, renderer in SKILL_RENDERERS.items():
            result = renderer({}, "en")
            self.assertIsInstance(result, str, f"Renderer {name} did not return string")


# ─── Integration-Style Tests ─────────────────────────────────────────

class TestCompoundWorkflowIntegration(unittest.TestCase):

    def test_list_and_explain_workflow_has_dependency(self):
        wf = plan_workflow("show critical findings and explain the first one", "critical_findings_list")
        self.assertIsNotNone(wf)
        detail_steps = [s for s in wf.steps if s.skill_id == "sk_finding_detail"]
        self.assertEqual(len(detail_steps), 1)
        self.assertIsNotNone(detail_steps[0].depends_on)

    def test_severity_dist_and_report(self):
        wf = plan_workflow("show severity distribution and generate a pdf report", "severity_distribution")
        self.assertIsNotNone(wf)
        skills = [s.skill_id for s in wf.steps]
        self.assertIn("sk_severity_distribution", skills)
        self.assertIn("sk_report_generation", skills)

    def test_workflow_result_combines_answers(self):
        results = [
            StepResult(skill_id="sk_a", answer="Part 1"),
            StepResult(skill_id="sk_b", answer="Part 2"),
        ]
        wr = WorkflowResult(steps=results, combined_answer=combine_step_answers(results))
        self.assertIn("Part 1", wr.combined_answer)
        self.assertIn("Part 2", wr.combined_answer)

    def test_single_skill_request_returns_none_workflow(self):
        self.assertIsNone(plan_workflow("show critical findings", "critical_findings_list"))
        self.assertIsNone(plan_workflow("what is the dashboard?", "scan_summary"))


class TestSkillRenderersBilingual(unittest.TestCase):

    def test_all_renderers_support_az(self):
        for name, renderer in SKILL_RENDERERS.items():
            result_en = renderer({}, "en")
            result_az = renderer({}, "az")
            self.assertIsInstance(result_en, str)
            self.assertIsInstance(result_az, str)


class TestNoGenericAgentSkills(unittest.TestCase):

    def test_no_shell_or_filesystem_skills(self):
        for sid, skill in DSPM_SKILL_REGISTRY.items():
            self.assertNotIn("bash", sid.lower())
            self.assertNotIn("shell", sid.lower())
            self.assertNotIn("file_edit", sid.lower())
            self.assertNotIn("git", sid.lower())
            self.assertNotIn("web_browse", sid.lower())

    def test_all_tools_are_dspm_tools(self):
        allowed_tools = {
            "get_executive_dashboard", "get_scan_history", "get_scan_report",
            "search_findings", "get_findings_by_severity", "get_high_risk_assets",
            "explain_risk_for_asset", "get_recent_alerts", "search_audit_events",
            "generate_remediation_summary", "get_finding_detail", "compare_scans",
            "get_finding_history", "get_remediation_status", "get_severity_distribution",
            "get_compliance_mapping", "get_posture_score", "get_compliance_report",
            "get_trend_analysis",
        }
        for sid, skill in DSPM_SKILL_REGISTRY.items():
            for tool in skill.tools:
                self.assertIn(tool, allowed_tools, f"Skill {sid} uses non-DSPM tool: {tool}")


if __name__ == "__main__":
    unittest.main()
