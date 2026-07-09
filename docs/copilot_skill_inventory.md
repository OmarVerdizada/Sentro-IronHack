# DSPM Copilot — Skill Inventory

**Purpose:** Complete inventory of all DSPM capabilities as skills for the workflow upgrade.  
**Branch:** `copilot-understanding-rebuild`  
**Date:** 2026-06-27

---

## Skill Classification

Each capability is classified as:
- **deterministic**: Pure data lookup + template rendering, 0 LLM calls
- **hybrid**: Deterministic data fetch + optional LLM finalization
- **llm_required**: Needs LLM to produce user-facing answer

---

## 1. Data Retrieval Skills

| Skill ID | Name | Description | Classification | Underlying Tool(s) | Renderer |
|----------|------|-------------|----------------|---------------------|----------|
| `sk_critical_findings_list` | List Critical Findings | List critical/high severity findings from latest scan | deterministic | `get_findings_by_severity` | `_render_critical_findings` |
| `sk_severity_distribution` | Severity Distribution | Breakdown of findings by severity level | deterministic | `get_severity_distribution` → `severity_distribution()` | `_render_severity_distribution` |
| `sk_scan_comparison` | Scan Comparison | Compare latest vs previous scan (new/resolved/recurring) | deterministic | `compare_scans` → `compare_recent_scans()` | `_render_scan_comparison` |
| `sk_finding_history` | Finding History | Track a finding across multiple scans | deterministic | `get_finding_history` → `finding_history()` | `_render_finding_history` |
| `sk_remediation_status` | Remediation Status | Check if a finding has been remediated | deterministic | `get_remediation_status` → `remediation_status()` | `_render_remediation_status` |
| `sk_compliance_mapping` | Compliance Mapping | Map finding risk types to compliance frameworks | deterministic | `get_compliance_mapping` → `compliance_mapping()` | `_render_compliance_mapping` |
| `sk_executive_dashboard` | Executive Dashboard | High-level security posture summary | hybrid | `get_executive_dashboard` | LLM or template (to be added) |
| `sk_scan_history` | Scan History | List recent scans with timestamps | hybrid | `get_scan_history` | LLM or template (to be added) |
| `sk_high_risk_assets` | High Risk Assets | Top risky files/assets | hybrid | `get_high_risk_assets` | LLM or template (to be added) |
| `sk_recent_alerts` | Recent Alerts | Latest security alerts | hybrid | `get_recent_alerts` | LLM or template (to be added) |
| `sk_audit_events` | Audit Events | Search audit/activity log | hybrid | `search_audit_events` | LLM or template (to be added) |

## 2. Single-Item Analysis Skills

| Skill ID | Name | Description | Classification | Underlying Tool(s) | Renderer |
|----------|------|-------------|----------------|---------------------|----------|
| `sk_finding_detail` | Finding Detail | Detailed view of a single finding | hybrid | `get_finding_detail` | `_deterministic_item_answer` (AZ) / LLM (EN) |
| `sk_finding_risk_explanation` | Risk Explanation | Explain why a finding is risky | hybrid | `get_finding_detail` + `explain_risk_for_asset` | `RANDOM_FINDING_RISK_ANSWERS` template / LLM |
| `sk_finding_remediation` | Finding Remediation | Remediation advice for specific finding | hybrid | `get_finding_detail` + `generate_remediation_summary` | LLM |
| `sk_asset_risk` | Asset Risk Explanation | Explain risk for a named asset | llm_required | `explain_risk_for_asset` | LLM |

## 3. Report/Export Skills

| Skill ID | Name | Description | Classification | Underlying Tool(s) | Renderer |
|----------|------|-------------|----------------|---------------------|----------|
| `sk_report_generation` | Report Generation | Generate PDF/HTML report from session data | deterministic | `create_report_artifact` | `_artifact_answer` |
| `sk_artifact_lookup` | Artifact Lookup | Check if a report artifact exists in session | deterministic | session context lookup | `_artifact_answer` / `_no_artifact_answer` |

## 4. Conversational Skills

| Skill ID | Name | Description | Classification | Underlying Tool(s) | Renderer |
|----------|------|-------------|----------------|---------------------|----------|
| `sk_small_talk` | Small Talk | Greetings, thanks, goodbye | deterministic | `get_canned_response` | Canned response |
| `sk_capability_help` | Capability Help | What can the copilot do | deterministic | `get_canned_response` | Canned response |
| `sk_language_switch` | Language Switch | Switch between EN and AZ | hybrid | None | LLM general answer |
| `sk_clarification` | Clarification | Ask user to specify context | deterministic | None | `_clarification_answer` |
| `sk_follow_up_correction` | Follow-up Correction | User corrects count/limit | deterministic | `get_findings_by_severity` | `_render_critical_findings` |
| `sk_complaint_repair` | Complaint Repair | Re-answer after user frustration | deterministic | `get_findings_by_severity` | `_render_critical_findings` |

## 5. Composite Search Skills

| Skill ID | Name | Description | Classification | Underlying Tool(s) | Renderer |
|----------|------|-------------|----------------|---------------------|----------|
| `sk_finding_search` | Finding Search | Search findings by keyword/type | hybrid | `search_findings` + `get_findings_by_severity` | LLM |
| `sk_general_dspm` | General DSPM Query | Open-ended DSPM question with evidence | llm_required | Multiple via `INTENT_TOOL_MAP` | LLM |

---

## Task Type → Skill Mapping

| Task Type (planner.py) | Skill ID | Current LLM Calls | Target LLM Calls |
|-------------------------|----------|-------------------|-------------------|
| `critical_findings_list` | `sk_critical_findings_list` | 0 | 0 |
| `critical_finding_details` | `sk_finding_detail` | 0-1 | 0 |
| `critical_finding_remediation` | `sk_finding_remediation` | 0-1 | 0-1 |
| `critical_finding_risk_explanation` | `sk_finding_risk_explanation` | 0-1 | 0 |
| `random_finding_risk` | `sk_finding_risk_explanation` | 1 | 0 |
| `scan_comparison` | `sk_scan_comparison` | 0 | 0 |
| `finding_history` | `sk_finding_history` | 0 | 0 |
| `remediation_status` | `sk_remediation_status` | 0 | 0 |
| `severity_distribution` | `sk_severity_distribution` | 0 | 0 |
| `compliance_mapping` | `sk_compliance_mapping` | 0 | 0 |
| `scan_summary` | `sk_executive_dashboard` | 1 | 0 |
| `report_generation` | `sk_report_generation` | 0 | 0 |
| `artifact_export` | `sk_report_generation` | 0 | 0 |
| `follow_up_correction` | `sk_follow_up_correction` | 0 | 0 |
| `complaint_repair` | `sk_complaint_repair` | 0 | 0 |
| `small_talk` | `sk_small_talk` | 0 | 0 |
| `capability_help` | `sk_capability_help` | 0 | 0 |
| `language_switch` | `sk_language_switch` | 1 | 1 |
| `clarification` | `sk_clarification` | 0 | 0 |
| `general` | `sk_general_dspm` | 1 | 1 |

---

## Compound Workflow Patterns

These are multi-skill workflows that the upgrade should support:

| Pattern | Skills Chained | Steps |
|---------|---------------|-------|
| List + Explain | `sk_critical_findings_list` → `sk_finding_detail(index=N)` | 2 |
| List + Report | `sk_critical_findings_list` → `sk_report_generation` | 2 |
| Compare + Detail | `sk_scan_comparison` → `sk_finding_detail(new_item)` | 2 |
| Severity + Report | `sk_severity_distribution` → `sk_report_generation` | 2 |
| Dashboard + List | `sk_executive_dashboard` → `sk_critical_findings_list` | 2 |
| List + Remediation | `sk_critical_findings_list` → `sk_finding_remediation(index=N)` | 2 |
| History + Compliance | `sk_finding_history` → `sk_compliance_mapping` | 2 |

---

## Skills Needing New Deterministic Renderers

These currently use LLM but could be fully deterministic:

1. **`sk_executive_dashboard`** — data is structured; template can render counts + summary
2. **`sk_scan_history`** — simple list of scans with dates
3. **`sk_high_risk_assets`** — list of assets with scores
4. **`sk_recent_alerts`** — list of alerts with timestamps
5. **`sk_finding_detail` (EN)** — currently deterministic for AZ but uses LLM for EN
6. **`sk_finding_risk_explanation`** — `RANDOM_FINDING_RISK_ANSWERS` template already exists; extend to all risk explanations
