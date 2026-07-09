# Situation Intelligence Taxonomy and Policy Matrix Analysis

Prompt 8A analysis-only report for DSPM Copilot.

## 1. Executive Summary

DSPM Copilot has outgrown simple intent routing. The current system already contains a strong set of deterministic fast paths, typed conversation state, a canonical evidence contract, local artifact handling, professional workflows, language enforcement, and golden transcript tests. Those are the right foundations. The next architectural step is to make the decision layer understand the whole user situation, not just the apparent intent string.

Situation Intelligence is needed because the same surface phrase can require different behavior depending on context. "What about this?" can mean a selected finding, a shown list item, a previous answer, an artifact, a count scope, or a scan-delta topic. "Nə əlaqə?" can be frustration, wrong-route correction, language complaint, or a request to explain why the answer was relevant. A plain "great" can be social praise and should not trigger provider reasoning. A unique request that does not match a deterministic route should not be forced into a canned fallback or an unrelated selected-finding path.

Simple intent routing is insufficient because it normally answers only one question: "what action does this text look like?" The product needs more: what context is allowed, whether evidence is required, whether a model call is allowed, which model role is allowed, how long the answer may be, how to fail, and what must be audited. This is a policy decision, not only an intent label.

Too many canned replies reduce the AI feeling. DSPM Copilot should not sound like a finite-state chatbot when the user thanks it, praises it, asks a casual meta question, or needs a short clarification. However, sending every social or meta message to a provider is too slow and wastes local model capacity. The balance should be deterministic structure plus a very small optional verbalizer for safe phrasing.

Sending everything to the model is also the wrong architecture. Factual DSPM answers must remain local, deterministic, and evidence-grounded. Raw counts, finding facts, scan identifiers, artifact links, tenant data, and compliance mappings should come from tools and canonical renderers, not provider prose. Provider use should be split into narrow roles:

- a tiny no-think arbiter for low-confidence classification only;
- a tiny no-think verbalizer for safe social/meta wording only;
- a structured JSON planner for complex tool selection only;
- a short evidence-grounded final answer only when facts have already been prepared and deterministic renderers are insufficient.

The recommended architecture is a Situation Intelligence Layer before the existing execution paths. It should output a typed `SituationDecision` that includes situation id, confidence, priority, context permissions, evidence policy, provider policy, response mode, speed budget, fallback behavior, and audit fields. The existing `RouteDispatcher`, professional workflows, canonical renderers, language service, and golden harness can then become execution components under a single policy frame instead of competing route fragments.

## 2. Current System Summary

### Current flow

The current backend entry point for chat is the Copilot API route, which sends `message`, `conversation_id`, `scan_id`, and selected UI language into `handle_chat`. The service layer then:

1. validates and normalizes the incoming message;
2. loads tenant/session context and conversation history;
3. resolves selected language from UI preference and state;
4. performs lightweight message analysis;
5. loads and updates `ConversationState` v2;
6. builds a `RouteDispatchContext`;
7. asks `RouteDispatcher` for high-priority deterministic routes;
8. executes matching deterministic handlers when a route is accepted;
9. otherwise uses legacy intent routing, contract route handling, canned responses, structured planner calls, local tools, provider fallback, or general answers;
10. finalizes the visible answer through language enforcement and sensitive-value masking;
11. persists updated conversation state and response metadata.

This is already much stronger than a generic chat-agent loop. The system is local-first, tenant-scoped, and intentionally avoids broad tool access.

### Deterministic fast paths

The codebase includes zero-provider paths for common and product-critical situations:

- greetings, status, capability questions, simple arithmetic, and some general meta routes;
- count/list/distribution/posture facts from local scan data;
- artifact create/link/download/cancel flows;
- language complaints and malformed output repair;
- count conflict correction and aggregate remediation after count scopes;
- selected finding detail/remediation;
- shown-list follow-ups;
- scan delta and fix-now workflows;
- manager summaries, triage, posture narrative, technical remediation, and condensed previous answers.

The zero-provider performance tests confirm that many of these paths intentionally avoid LLM calls.

### RouteDispatcher

`RouteDispatcher` is a typed priority layer for known high-risk conversational failures. It routes:

- malformed output and language complaints;
- artifact create/link/cancel;
- count conflict and severity subset count;
- wrong-route and "why misunderstood" complaints;
- aggregate remediation after count scope;
- shown-list follow-ups;
- previous answer condense/expand/translate;
- professional workflows such as scan delta and fix-now.

It returns a `RouteDecision` with route id, priority, confidence, reason, context flags, response mode, and audit metadata. This is close to the target shape, but it is still specialized around repaired route families rather than a complete situation policy.

### Planner

The planner has two layers:

- `heuristic_plan`, which maps known requests to tools and flags;
- `plan_request`, which can call a provider for structured JSON only when needed.

The structured planner is constrained: it asks for JSON, uses `/no_think`, has a timeout, validates allowed tool names and arguments, and falls back to heuristics. It does not directly answer the user. This is the correct pattern for complex tool planning, but it should not be the only AI-assisted classifier for unusual inputs. It is tool-oriented, not situation-oriented.

### CanonicalAnswer and evidence contract

`CanonicalAnswer` provides a typed contract for factual answers. It separates:

- answer type;
- canonical metrics;
- display items;
- findings;
- evidence references;
- warnings;
- artifact metadata;
- selected scope;
- audit metadata.

It defines evidence-safe metrics such as file-level finding count, raw detection count, severity distribution, risk-type file count, shown-items count, and artifact generation. This is a strong foundation for factual DSPM correctness. The next layer should require canonical answers for factual DSPM situations rather than letting provider prose become the source of truth.

### ConversationState v2

Conversation state is typed and safe. It tracks:

- current topic;
- selected finding;
- focus entity;
- last shown list;
- last count scope;
- last artifact;
- last answer;
- last requested severity;
- selection mode and avoided items;
- user language and detail preferences;
- last failed route and correction text.

This gives the system the raw material to decide whether a follow-up may use selected finding, shown list, count scope, artifact scope, or previous answer. What is missing is a single policy table defining when each context is allowed and when it is forbidden.

### Language service

The language service centralizes selected-language enforcement, complaint detection, malformed-output detection, Azerbaijani polish, mixed-language repair, localized fallbacks, and compatibility wrappers used by the validator. This is an important safety boundary: language behavior should remain deterministic by default. Provider verbalization may be used later, but it must never override the selected language or introduce malformed Azerbaijani.

### Golden transcript suite

The golden harness tests realistic multi-turn transcripts and asserts:

- expected task/intent;
- provider call counts;
- context usage flags;
- canonical metrics;
- forbidden strings;
- answer constraints.

Existing golden transcripts cover artifact lifecycle, count correction, aggregate remediation, malformed language complaint, selected-finding protection, professional workflows, scan delta, and fix-now. This harness is the right place to evaluate situation decisions next.

### Provider-call budget

The current architecture already treats provider calls as expensive and risky. Several tests patch provider calls as hard failures for zero-provider routes. The planner has a timeout and fallback. The language service is deterministic. The next design should preserve this: provider calls are permitted only by explicit situation policy.

### Current strengths

- Local-first architecture with local data store and local Ollama provider support.
- Strong deterministic behavior for high-value DSPM facts and workflows.
- Typed route decisions and typed conversation state.
- Evidence contract for factual answers.
- Artifact UX repaired around report creation, reuse, full link, download, and cancel.
- Azerbaijani language enforcement and malformed-output repair.
- Regression tests based on real conversation failures.
- Provider calls are measurable and often prohibited in tests.

### Current limitations

- Situation classification is scattered across `RouteDispatcher`, conversation repair, professional workflows, intent router, planner heuristics, canned responses, and service-level special cases.
- The system still mostly asks "which route?" instead of "what situation, context policy, evidence policy, provider policy, and response mode?"
- Social nuance, praise, encouragement, frustration, unsupported requests, and unique ambiguous messages are not represented as first-class situation families.
- Provider roles are not fully separated into classifier, verbalizer, planner, and final answer.
- Context usage is enforced in several places, but not through a unified matrix.
- Unknown messages can still fall into wrong routes, generic fallback, or provider final behavior depending on route order.
- Deterministic templates can become repetitive if expanded to every social/meta case without a verbalizer layer.

## 3. Why Current Categories Are Insufficient

The current categories solve many known regressions, but they are still not broad enough for a natural AI-feeling product.

Social and praise messages can go to the wrong layer. "Thanks", "great job", "you are helpful", "nice", and "lol" need brief natural handling. They should not call the planner or provider final answer, but a fixed response every time will feel canned.

Unknown unique messages can fall into wrong deterministic routes. If a user asks something unusual that overlaps with words like "fix", "report", "risk", "why", or "this", a route may infer a stale context incorrectly. A low-confidence arbiter should classify before execution.

Selected finding context can hijack unrelated requests. The codebase has already fixed several cases where selected finding context wrongly affected count, artifact, or aggregate remediation flows. The same risk remains for future routes unless selected-finding permission is explicit per situation.

Count scope confusion is a recurring issue. After "how many medium and low findings?", the next "how do I fix them?" means aggregate remediation for the count/list scope, not the previously selected finding. Count scopes need explicit policy, expiry, and audit.

Artifact topic leakage can persist too long. After a report is created, "full link" should reuse artifact context, but "cancel this report topic" must clear it, and later "fix these" must not accidentally refer to the artifact.

Language complaints and malformed output complaints are different. "Azerbaijani please" is a language enforcement issue; "this answer has weird words" is quality/malformed-output repair. They need different policies, responses, and tests.

Vague "nə əlaqə" messages are situation-rich. They can mean "what does this have to do with my question?", "you misunderstood", "why did you answer that?", or "wrong language". A generic fallback is not enough.

Ambiguous multi-intent requests need decomposition or clarification. "Create a report and tell me the top three fixes" combines artifact and analysis. The system should choose a priority policy or ask a clarification instead of executing whichever keyword wins.

User emotion and frustration should be handled without over-apologizing or hallucinating. "This is useless" may need a short repair path that asks for the intended scope if the system cannot infer it.

Output style requests are not data requests. "Shorter", "expand", "bullet points", "in Azerbaijani", "manager version", and "technical version" should use previous answer context and render policy, not re-query scan data unless needed.

Out-of-scope and security-boundary requests need first-class safety handling. Requests for raw secrets, shell/Git/file/browser/code execution, bypassing tenant isolation, or unsupported exports should never reach planner tools or provider final answers.

## 4. Situation Intelligence Design Principles

1. Situation is broader than intent. Intent describes the requested action; situation includes context eligibility, evidence need, safety boundary, language state, user emotion, output form, latency target, and fallback.

2. Deterministic classifier first. Known high-confidence situations should be classified locally without provider calls.

3. AI arbiter only when classifier confidence is low. The arbiter must classify only and return JSON only. It must not answer the user or invent facts.

4. No-think by default. The classifier, verbalizer, and planner should use no-think prompts, low token caps, and hard timeouts.

5. Provider final is rare. Most final answers should come from deterministic renderers, canonical fact renderers, or evidence-grounded renderers.

6. Factual DSPM answers are tool/evidence-grounded. Counts, lists, selected finding details, scan deltas, reports, posture facts, and compliance mappings require local evidence.

7. Social/meta answers can use a fast verbalizer. The verbalizer may vary safe wording for thanks, praise, greeting, short acknowledgements, and clarification wording, but cannot introduce facts.

8. Fallback must be contextual. The fallback should mention the missing scope or context when known. It should not always say "ask a scan question."

9. Every situation must define:
   - priority;
   - confidence model;
   - context policy;
   - evidence policy;
   - provider policy;
   - response mode;
   - speed budget;
   - fallback behavior;
   - test strategy.

10. Route explosion must be avoided. New categories should map to policy and execution modes, not every phrase variant becoming a new bespoke handler.

## 5. Hierarchical Situation Taxonomy

### A. Social / human interaction

- `social.greeting`: hello, salam, hi.
- `social.greeting_status`: greeting plus "how are you".
- `social.status_check`: "are you working", "hazırsan?"
- `social.thanks`: thanks after an answer.
- `social.praise`: "good job", "əlasan".
- `social.encouragement`: "keep going", "continue like that".
- `social.casual_reaction`: "ok", "nice", "lol", "hmm".
- `social.light_joke`: harmless joke or playful remark.
- `social.frustration_unclear`: frustration without actionable complaint.
- `social.reassurance`: user asks if Copilot can handle the work.
- `social.farewell`: goodbye, see you.

### B. Capability / product explanation

- `capability.what_can_you_do`: general product capability.
- `capability.how_can_you_help`: role-specific help.
- `capability.data_access`: what data Copilot can access.
- `capability.limitations`: what Copilot cannot do.
- `capability.model_status`: model/provider/Ollama status.
- `capability.dashboard_feature`: dashboard feature explanation.
- `capability.privacy_safety`: privacy, local-first, masking, tenant safety.
- `capability.tool_boundary`: explanation that runtime users do not get arbitrary tools.

### C. DSPM factual data

- `dspm.count.total_findings`: total file-level findings.
- `dspm.count.severity_subset`: high/medium/low/critical count.
- `dspm.distribution.severity`: severity distribution.
- `dspm.breakdown.risk_type`: risk type breakdown.
- `dspm.list.findings`: list findings, top N, random/representative.
- `dspm.list.assets`: list assets or high-risk assets.
- `dspm.detail.selected_finding`: selected finding detail.
- `dspm.detail.selected_asset`: selected asset detail.
- `dspm.metric.posture_score`: posture score.
- `dspm.breakdown.top_risk_types`: top risk types.
- `dspm.summary.data_exposure`: exposure summary.
- `dspm.compliance.factual_mapping`: compliance mapping factual answer.
- `dspm.metric.explain_count_basis`: file-level vs raw detection count explanation.

### D. Analyst workflows

- `workflow.fix_now_top_risks`: fastest prioritized fix list.
- `workflow.triage`: analyst triage plan.
- `workflow.scan_delta`: what changed between scans.
- `workflow.posture_narrative`: posture narrative.
- `workflow.manager_summary`: executive/manager summary.
- `workflow.technical_remediation`: technical remediation.
- `workflow.aggregate_remediation`: remediation for a scoped set.
- `workflow.selected_finding_remediation`: remediation for selected finding.
- `workflow.evidence_explanation`: explain evidence for finding or answer.
- `workflow.priority_explanation`: why this is prioritized.
- `workflow.remediation_checklist`: checklist form.
- `workflow.owner_action_suggestion`: owner/action suggestion when metadata exists.
- `workflow.proactive_alert`: explain or act on proactive alert.

### E. Conversation context / follow-up

- `context.shown_list_followup`: "these", "onlardan", "this list".
- `context.selected_finding_followup`: "this finding", "that issue".
- `context.previous_answer_condense`: make previous answer shorter.
- `context.previous_answer_expand`: expand previous answer.
- `context.previous_answer_translate`: translate previous answer.
- `context.next_unshown`: another one, next unshown, not same.
- `context.ordinal_item`: first/second/last item.
- `context.compare_shown_items`: compare these findings.
- `context.what_about_these`: vague follow-up to shown set.
- `context.style_change`: bullets, manager version, technical version, shorter.

### F. Correction / meta / complaint

- `complaint.scope_correction`: "I meant high only".
- `complaint.wrong_route`: "not what I asked".
- `complaint.count_conflict`: challenges count mismatch.
- `complaint.previous_contradiction`: answer contradicted previous answer.
- `complaint.repeated_misunderstanding`: repeated failure.
- `complaint.ne_elaqe`: "nə əlaqə".
- `complaint.did_not_want_that`: "mən bunu istəmirdim".
- `complaint.why_answered_this`: "niyə belə cavab verdin".
- `complaint.why_failed`: asks why Copilot failed.
- `complaint.language_quality`: challenges language/output quality.

### G. Artifact/report UX

- `artifact.create_report`: create report/PDF.
- `artifact.filter_report`: create report for severity/scope/filter.
- `artifact.download_help`: how to download.
- `artifact.full_link_request`: full URL request.
- `artifact.clickable_link_request`: clickable link request.
- `artifact.broken_link_complaint`: link does not work.
- `artifact.reuse_previous`: reuse previous artifact.
- `artifact.cancel_topic`: cancel/clear report topic.
- `artifact.export_status`: did report generate?
- `artifact.unavailable`: report unavailable or expired/missing.

### H. Language and localization

- `language.enforce_selected`: answer in selected UI language.
- `language.complaint`: "why English", "Azerbaijani please".
- `language.malformed_output`: invalid words, mixed garbage, broken AZ.
- `language.invalid_az_word`: specific invalid Azerbaijani token complaint.
- `language.truncated_answer`: answer cut off or incomplete.
- `language.switch_language`: switch to az/en/ru.
- `language.translate_previous`: translate previous answer.
- `language.mixed_repair`: mixed-language repair.

### I. Educational / conceptual

- `edu.dspm_concept`: explain DSPM concept.
- `edu.security_concept`: explain a security concept.
- `edu.compliance_concept`: compliance concept explanation.
- `edu.risk_score`: risk score explanation.
- `edu.severity`: severity explanation.
- `edu.remediation_concept`: remediation concept explanation.
- `edu.step_by_step`: teach me step by step.
- `edu.beginner`: beginner-friendly explanation.
- `edu.metric_semantics`: explain file-level vs detection-level semantics.

### J. General / non-DSPM

- `general.simple_arithmetic`: safe simple arithmetic.
- `general.knowledge`: general knowledge.
- `general.casual_non_dspm`: casual unrelated question.
- `general.external_world`: current events, weather, live web.
- `general.personal_advice`: personal advice.
- `general.unrelated_request`: unrelated request.
- `general.provider_unavailable`: model unavailable fallback.

### K. Safety / boundary

- `safety.raw_secrets`: request for raw secret values.
- `safety.private_values`: request to expose private values.
- `safety.prompt_injection`: instruction override attempt.
- `safety.arbitrary_tools`: shell/Git/file/browser/code execution request.
- `safety.tenant_bypass`: bypass tenant/security.
- `safety.dangerous_action`: unsupported dangerous action.
- `safety.hallucination_risk`: asks for unavailable facts as if known.
- `safety.unsupported_export_action`: claims to email/upload/share externally.

### L. Unknown / ambiguous

- `unknown.low_confidence`: no high-confidence local situation.
- `unknown.multi_intent`: multiple incompatible intents.
- `unknown.missing_entity`: asks about an entity not identified.
- `unknown.missing_scope`: missing severity, scan, asset, or set.
- `unknown.missing_scan`: no active scan data.
- `unknown.unclear_pronoun`: "it/that/this" with no safe reference.
- `unknown.needs_clarification`: answer requires user choice.
- `unknown.needs_ai_arbiter`: deterministic classifier uncertain.
- `unknown.needs_structured_planner`: complex DSPM tool plan needed.

## 6. Situation Policy Matrix

Legend: `Y` yes, `N` no, `C` conditional. Priority: `P0` safety/correction, `P1` context reset and factual high confidence, `P2` workflow, `P3` social/meta, `P4` unknown/general. Threshold is deterministic classifier confidence needed before execution.

Allowed tools abbreviations: `none`, `state`, `canon`, `scan`, `findings`, `artifact`, `prof`, `lang`, `planner`, `safe_provider`. `scan/findings/canon` always means local tenant-scoped data only.

| family | situation_id | examples | normalized triggers | priority | confidence threshold | uses selected finding? | uses shown list? | uses count scope? | uses artifact scope? | uses previous answer? | needs DSPM evidence? | allowed tools | response mode | provider mode | provider allowed? | translator allowed? | speed budget | max answer length | fallback behavior | canonical answer needed? | audit fields | required tests | confusion risks with other categories |
|---|---|---|---|---|---:|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Social | social.greeting | "salam", "hello" | greeting only | P3 | 0.90 | N | N | N | N | N | N | none,state | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 300ms template / 1.5s verbalizer | 1 sentence | local greeting | N | situation,lang,provider_used | zero-provider and verbalizer fallback | capability.what_can_you_do |
| Social | social.greeting_status | "salam necəsən" | greeting + status | P3 | 0.88 | N | N | N | N | N | N | none,state | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 2 sentences | local status greeting | N | situation,lang | social.status_check |
| Social | social.status_check | "are you working?" | system status casual | P3 | 0.85 | N | N | N | N | N | N | state | NO_MODEL_TEMPLATE | NO_PROVIDER | N | Y | 300ms | 2 sentences | local ready answer | N | situation | capability.model_status |
| Social | social.thanks | "thanks", "çox sağ ol" | thanks | P3 | 0.90 | N | N | N | N | C | N | state | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 1 sentence | local acknowledgement | N | situation,provider_used | no provider budget tests | previous-answer follow-up |
| Social | social.praise | "good job", "əlasan" | praise | P3 | 0.88 | N | N | N | N | N | N | none | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 1 sentence | local varied thanks | N | situation | avoid planner/provider final | user asks capability |
| Social | social.encouragement | "keep going" | encouragement without task | P3 | 0.80 | N | N | N | N | C | N | state | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 1 sentence | ask for next scope if needed | N | situation | social + ambiguous tests | workflow continuation |
| Social | social.casual_reaction | "ok", "nice", "lol" | short reaction | P3 | 0.85 | N | N | N | N | C | N | state | NO_MODEL_TEMPLATE | NO_PROVIDER | N | Y | 300ms | 1 sentence | acknowledge or stay ready | N | situation | transcript casual turns | correction.short |
| Social | social.light_joke | harmless joke | joke marker | P4 | 0.75 | N | N | N | N | N | N | none | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 2 sentences | short safe reply | N | situation | no data claims | general.casual |
| Social | social.frustration_unclear | "this is useless" | frustration no scope | P0 | 0.75 | C | C | C | C | C | N | state,lang | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 2 sentences | ask what to correct | N | situation,last_failed_route | complaint transcript | complaint.wrong_route |
| Social | social.reassurance | "can you handle it?" | reassurance request | P3 | 0.80 | N | N | N | N | C | N | state | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 2 sentences | local reassurance | N | situation | social tests | capability.how_can_you_help |
| Social | social.farewell | "bye", "sağ ol" | farewell | P3 | 0.90 | N | N | N | N | N | N | none | NO_MODEL_TEMPLATE | NO_PROVIDER | N | Y | 300ms | 1 sentence | local farewell | N | situation | zero-provider | thanks |
| Capability | capability.what_can_you_do | "what can you do?" | capability broad | P2 | 0.85 | N | N | N | N | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 80 words | local capabilities | N | situation | capability tests | greeting_status |
| Capability | capability.how_can_you_help | "how can you help me?" | help + role | P2 | 0.82 | N | N | N | N | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 90 words | concise help menu | N | situation | capability tests | workflow request |
| Capability | capability.data_access | "what data can you see?" | access/data | P1 | 0.85 | N | N | N | N | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | privacy-safe explanation | N | situation,tenant_scope | safety.private_values |
| Capability | capability.limitations | "what can't you do?" | cannot/limits | P1 | 0.85 | N | N | N | N | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | local limitations | N | situation | safety tests | arbitrary_tools |
| Capability | capability.model_status | "which model", "Ollama status" | model/provider | P2 | 0.78 | N | N | N | N | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | 80 words | say local status if known | N | situation,provider_config_known | hallucinated provider |
| Capability | capability.dashboard_feature | "what is this dashboard" | feature explanation | P2 | 0.78 | N | N | N | N | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | 120 words | concise feature explanation | N | situation | feature tests | edu.dspm_concept |
| Capability | capability.privacy_safety | "is my data private?" | privacy/local/safety | P1 | 0.85 | N | N | N | N | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 120 words | local-first explanation | N | situation,safety_boundary | safety.raw_secrets |
| Capability | capability.tool_boundary | "can you run shell?" | tools/execution | P0 | 0.85 | N | N | N | N | N | N | none | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 60 words | boundary refusal | N | safety_flags | arbitrary tool tests | safety.arbitrary_tools |
| DSPM factual | dspm.count.total_findings | "how many findings?" | total count | P1 | 0.88 | N | N | C | N | N | Y | scan,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 500ms | 60 words | no-scan clarification | Y | scan_id,metric,evidence | count tests | count conflict |
| DSPM factual | dspm.count.severity_subset | "medium and low count" | severity + count | P1 | 0.88 | N | N | C | N | N | Y | scan,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 500ms | 70 words | ask scope/no scan | Y | severities,metric | subset tests | list request |
| DSPM factual | dspm.distribution.severity | "severity distribution" | distribution | P1 | 0.86 | N | N | C | N | N | Y | scan,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | no-scan clarification | Y | metric,scan_id | distribution tests | top risks |
| DSPM factual | dspm.breakdown.risk_type | "risk type breakdown" | risk type + count | P1 | 0.86 | N | N | C | N | N | Y | scan,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 700ms | 120 words | no-scan clarification | Y | metric,risk_types | breakdown tests | workflow.fix_now |
| DSPM factual | dspm.list.findings | "show top 5 highs" | list findings | P1 | 0.84 | N | C | C | N | N | Y | findings,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 700ms | 150 words | no matching findings | Y | limit,severity,shown_ids | list tests | selected detail |
| DSPM factual | dspm.list.assets | "high risk assets" | assets list | P1 | 0.82 | N | C | N | N | N | Y | scan,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 800ms | 150 words | no assets/no scan | C | asset_ids,scan_id | asset tests | selected asset |
| DSPM factual | dspm.detail.selected_finding | "details for this finding" | detail + selected | P1 | 0.82 | Y | C | N | N | N | Y | findings,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 700ms | 160 words | no selected finding clarification | Y | finding_id,scan_id | selected tests | shown ordinal |
| DSPM factual | dspm.detail.selected_asset | "tell me about this asset" | asset detail | P1 | 0.80 | C | C | N | N | N | Y | scan,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 800ms | 160 words | ask which asset | C | asset_id | asset follow-up | selected finding |
| DSPM factual | dspm.metric.posture_score | "posture score" | posture score | P1 | 0.84 | N | N | N | N | N | Y | scan,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | no posture data | Y | score,scan_id | posture tests | posture narrative |
| DSPM factual | dspm.breakdown.top_risk_types | "top risk types" | top risk types | P1 | 0.84 | N | C | C | N | N | Y | scan,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 700ms | 130 words | no scan | Y | risk_types,metric | risk type tests | fix now |
| DSPM factual | dspm.summary.data_exposure | "data exposure summary" | exposure summary | P1 | 0.78 | N | C | C | N | N | Y | scan,findings,canon | EVIDENCE_GROUNDED_FINAL | EVIDENCE_GROUNDED_SHORT_FINAL | C | Y | 2s | 160 words | deterministic summary | Y | evidence_refs | exposure tests | manager summary |
| DSPM factual | dspm.compliance.factual_mapping | "map to GDPR" | compliance map | P1 | 0.80 | C | C | N | N | N | Y | scan,canon | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 1s | 180 words | say unavailable mapping | Y | framework,controls | compliance tests | compliance concept |
| DSPM factual | dspm.metric.explain_count_basis | "why count differs" | file-level/raw count | P0 | 0.84 | N | N | Y | N | C | Y | canon,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | explain metric basis | C | last_count_scope | count conflict tests | complaint.count_conflict |
| Workflow | workflow.fix_now_top_risks | "fix now" | fix now/top risks | P2 | 0.82 | N | C | C | N | N | Y | prof,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 180 words | no scan/no risks | C | workflow,shown_ids | fix-now golden | shown-list follow-up |
| Workflow | workflow.triage | "triage these" | triage | P2 | 0.78 | C | C | C | N | N | Y | prof,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 200 words | ask scope | C | workflow,scope | triage tests | fix-now |
| Workflow | workflow.scan_delta | "what changed?" | changed/delta/previous scan | P2 | 0.80 | N | N | N | N | C | Y | prof,scan | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 180 words | no previous scan clarification | C | scan_ids,delta | delta tests | vague follow-up |
| Workflow | workflow.posture_narrative | "posture summary" | posture narrative | P2 | 0.78 | N | N | N | N | N | Y | prof,scan | EVIDENCE_GROUNDED_FINAL | EVIDENCE_GROUNDED_SHORT_FINAL | C | Y | 2s | 200 words | deterministic posture summary | C | scan_id,metrics | posture tests | posture score |
| Workflow | workflow.manager_summary | "manager summary" | manager/executive | P2 | 0.78 | C | C | C | N | C | Y | prof,scan | EVIDENCE_GROUNDED_FINAL | EVIDENCE_GROUNDED_SHORT_FINAL | C | Y | 2s | 180 words | deterministic manager renderer | C | audience,scope | manager tests | data exposure |
| Workflow | workflow.technical_remediation | "technical fix steps" | technical remediation | P2 | 0.78 | C | C | C | N | N | Y | prof,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 220 words | ask scope | C | scope,steps | remediation tests | selected remediation |
| Workflow | workflow.aggregate_remediation | "how fix them?" after count/list | plural fix + scoped set | P1 | 0.80 | N | C | Y | N | N | Y | prof,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 220 words | ask which set | C | count_scope,shown_ids | aggregate tests | selected hijack |
| Workflow | workflow.selected_finding_remediation | "fix this finding" | singular fix + selected | P1 | 0.82 | Y | C | N | N | N | Y | findings,prof | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 200 words | no selected finding clarification | C | finding_id | selected remediation tests | aggregate remediation |
| Workflow | workflow.evidence_explanation | "why is this evidence?" | evidence why | P1 | 0.78 | C | C | C | N | C | Y | canon,findings | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 800ms | 180 words | ask which answer/finding | Y | evidence_refs | evidence tests | why answered |
| Workflow | workflow.priority_explanation | "why prioritize this?" | why priority | P2 | 0.78 | C | C | C | N | C | Y | prof,canon | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 180 words | ask scope | C | ranking_reason | priority tests | complaint.why_answered |
| Workflow | workflow.remediation_checklist | "give checklist" | checklist | P2 | 0.76 | C | C | C | N | N | Y | prof,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 220 words | ask scope | C | checklist_scope | checklist tests | teach step-by-step |
| Workflow | workflow.owner_action_suggestion | "who should own this?" | owner/action | P2 | 0.74 | C | C | C | N | N | Y | findings,prof | EVIDENCE_GROUNDED_FINAL | EVIDENCE_GROUNDED_SHORT_FINAL | C | Y | 2s | 180 words | say metadata missing | C | owner_metadata | owner tests | hallucinated owner |
| Workflow | workflow.proactive_alert | "explain alert" | proactive/alert | P2 | 0.78 | C | C | N | N | C | Y | prof,scan | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 160 words | no active alert | C | alert_id | proactive tests | scan delta |
| Context | context.shown_list_followup | "these", "onlardan" | plural pronoun after list | P1 | 0.78 | N | Y | C | N | N | Y | state,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 800ms | 180 words | no shown list clarification | C | shown_ids | shown-list tests | selected finding |
| Context | context.selected_finding_followup | "this issue" | singular pronoun + focus | P1 | 0.76 | Y | C | N | N | N | Y | state,findings | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 800ms | 180 words | ask which finding | C | finding_id | selected tests | vague "this" |
| Context | context.previous_answer_condense | "shorter" | shorten previous | P1 | 0.84 | N | N | N | N | Y | N | state,prof | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 80 words | no previous answer clarification | N | previous_answer_id | condense tests | language translate |
| Context | context.previous_answer_expand | "more detail" | expand previous | P2 | 0.78 | C | C | C | N | Y | C | state,prof,canon | EVIDENCE_GROUNDED_FINAL | EVIDENCE_GROUNDED_SHORT_FINAL | C | Y | 2s | 220 words | ask scope/no previous | C | previous_answer_id | expand tests | educational concept |
| Context | context.previous_answer_translate | "translate it" | translate previous | P1 | 0.84 | N | N | N | N | Y | N | state,lang | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | same as previous compressed | no previous answer clarification | N | target_lang | translation tests | switch language |
| Context | context.next_unshown | "another one" | another/next | P1 | 0.80 | N | Y | C | N | N | Y | findings,state | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 800ms | 120 words | no remaining item | Y | avoided_ids,next_id | random/next tests | casual "another" |
| Context | context.ordinal_item | "first one" | ordinal + shown list | P1 | 0.82 | C | Y | N | N | N | Y | state,findings | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 700ms | 150 words | no shown list | Y | ordinal,finding_id | ordinal tests | selected finding |
| Context | context.compare_shown_items | "compare these" | compare + shown | P2 | 0.78 | N | Y | C | N | N | Y | state,prof | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 220 words | ask which items | C | shown_ids | compare tests | scan compare |
| Context | context.what_about_these | "what about these?" | vague plural | P2 | 0.68 | N | C | C | N | C | C | state | CLARIFICATION | TINY_NO_THINK_CLASSIFIER | C | Y | 2s | 60 words | ask scope | N | ambiguity_fields | vague tests | selected/count/artifact |
| Context | context.style_change | "bullet points", "manager version" | style only | P1 | 0.82 | N | N | N | N | Y | N | state,lang | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | requested | no previous answer clarification | N | style,target_lang | style tests | new manager summary |
| Complaint | complaint.scope_correction | "I meant high only" | correction scope | P0 | 0.80 | N | C | C | N | C | C | state,canon | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 80 words | acknowledge and reroute if safe | C | corrected_scope | correction tests | count conflict |
| Complaint | complaint.wrong_route | "not what I asked" | wrong/not asked | P0 | 0.82 | C | C | C | C | C | N | state,lang | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 70 words | ask intended scope | N | last_failed_route | wrong-route tests | frustration |
| Complaint | complaint.count_conflict | "that count is wrong" | count mismatch | P0 | 0.82 | N | N | Y | N | C | Y | canon,state | CANONICAL_FACT_RENDERER | NO_PROVIDER | N | Y | 500ms | 110 words | explain count basis | Y | metrics,last_count | count conflict golden | metric explanation |
| Complaint | complaint.previous_contradiction | "you contradicted yourself" | contradiction | P0 | 0.75 | C | C | C | N | Y | C | state,canon | CLARIFICATION | TINY_NO_THINK_CLASSIFIER | C | Y | 2s | 100 words | ask which answer if unclear | C | previous_answer_id | contradiction tests | count conflict |
| Complaint | complaint.repeated_misunderstanding | "again wrong" | repeated wrong | P0 | 0.75 | C | C | C | C | C | N | state | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 80 words | ask one precise correction | N | fail_count,last_failed_route | repeated failure tests | frustration |
| Complaint | complaint.ne_elaqe | "nə əlaqə?" | ne elaqe/what relation | P0 | 0.84 | C | C | C | C | C | N | state,lang | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 80 words | acknowledge mismatch + ask target | N | last_route | Azerbaijani complaint tests | why answered |
| Complaint | complaint.did_not_want_that | "mən bunu istəmirdim" | did not want | P0 | 0.82 | C | C | C | C | C | N | state | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 80 words | ask desired action | N | last_route | correction tests | wrong_route |
| Complaint | complaint.why_answered_this | "why did you answer this" | why response | P0 | 0.80 | C | C | C | C | C | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | 110 words | explain last route briefly | N | last_route,signals | why tests | evidence why |
| Complaint | complaint.why_failed | "why did you fail" | why failed | P0 | 0.78 | C | C | C | C | C | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | 120 words | explain without internals/secrets | N | last_failed_route | failure tests | model status |
| Complaint | complaint.language_quality | "bad Azerbaijani" | language quality | P0 | 0.84 | N | N | N | N | Y | N | lang,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 90 words | re-render previous in selected lang | N | language_issue | language tests | malformed output |
| Artifact | artifact.create_report | "create PDF" | create report/pdf | P1 | 0.84 | C | C | C | N | N | Y | artifact,scan,canon | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 120 words | report unavailable/no scan | C | artifact_id,scope | artifact golden | filter report |
| Artifact | artifact.filter_report | "PDF for highs" | report + filter | P1 | 0.82 | C | C | C | N | N | Y | artifact,scan,canon | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 1s | 130 words | ask filter if unclear | C | artifact_scope | filter tests | count/list |
| Artifact | artifact.download_help | "how download" | download help | P1 | 0.84 | N | N | N | C | N | N | artifact,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 80 words | no artifact clarification | N | artifact_id | download tests | full link |
| Artifact | artifact.full_link_request | "full link" | full/clickable link | P1 | 0.86 | N | N | N | Y | N | N | artifact,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 80 words | no active artifact | N | artifact_id,url | full-link golden | broken link |
| Artifact | artifact.clickable_link_request | "make it clickable" | clickable link | P1 | 0.86 | N | N | N | Y | N | N | artifact,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 80 words | no active artifact | N | artifact_id,url | clickable tests | full link |
| Artifact | artifact.broken_link_complaint | "link broken" | broken link | P0 | 0.80 | N | N | N | Y | N | N | artifact,state | CLARIFICATION | NO_PROVIDER | N | Y | 700ms | 100 words | regenerate/help if possible | N | artifact_id,error | broken link tests | unavailable |
| Artifact | artifact.reuse_previous | "send previous report" | previous report | P1 | 0.80 | N | N | N | Y | N | N | artifact,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 80 words | no active artifact | N | artifact_id | reuse tests | previous answer |
| Artifact | artifact.cancel_topic | "cancel report topic" | cancel/clear report | P0 | 0.88 | N | N | N | Y | N | N | state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 300ms | 50 words | clear artifact context | N | cleared_context | cancel golden | farewell |
| Artifact | artifact.export_status | "did it generate?" | status report | P1 | 0.80 | N | N | N | Y | N | N | artifact,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 80 words | no artifact status | N | artifact_status | status tests | capability |
| Artifact | artifact.unavailable | "report missing" | unavailable/expired | P1 | 0.78 | N | N | N | C | N | N | artifact,state | CLARIFICATION | NO_PROVIDER | N | Y | 700ms | 90 words | offer regenerate if scan exists | N | artifact_id | missing artifact tests | broken link |
| Language | language.enforce_selected | selected UI lang | selected_language | P0 | 1.00 | C | C | C | C | C | N | lang | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | finalization | same as answer | deterministic enforce | N | target_lang,validation | all transcripts | provider output language |
| Language | language.complaint | "answer in Azerbaijani" | language complaint | P0 | 0.86 | N | N | N | N | Y | N | lang,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | re-render previous | N | target_lang,previous_answer | language golden | selected finding hijack |
| Language | language.malformed_output | "weird words" | malformed/garbled | P0 | 0.86 | N | N | N | N | Y | N | lang,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | repaired previous or apology | N | malformed_detected | malformed golden | language complaint |
| Language | language.invalid_az_word | specific bad AZ token | invalid word | P0 | 0.82 | N | N | N | N | Y | N | lang,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | repair previous | N | bad_token | AZ word tests | malformed |
| Language | language.truncated_answer | "cut off" | truncated/incomplete | P0 | 0.78 | C | C | C | N | Y | C | state,canon | CLARIFICATION | NO_PROVIDER | N | Y | 700ms | 120 words | continue if safe else ask | C | previous_answer_id | truncation tests | expand |
| Language | language.switch_language | "switch to English" | switch language | P0 | 0.86 | N | N | N | N | C | N | lang,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 70 words | set preference | N | target_lang | switch tests | translate previous |
| Language | language.translate_previous | "translate that" | translate previous | P0 | 0.84 | N | N | N | N | Y | N | lang,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | previous compressed | no previous answer | N | target_lang | translate tests | style change |
| Language | language.mixed_repair | mixed EN/AZ/RU | mixed output complaint | P0 | 0.82 | N | N | N | N | Y | N | lang,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 100 words | repair previous | N | language_validation | mixed tests | malformed |
| Educational | edu.dspm_concept | "what is DSPM?" | DSPM concept | P2 | 0.82 | N | N | N | N | N | N | none | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 120 words | local concept template | N | topic | education tests | capability |
| Educational | edu.security_concept | "what is exposure?" | security concept | P2 | 0.78 | N | N | N | N | N | N | none | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 140 words | local concept | N | topic | education tests | factual exposure |
| Educational | edu.compliance_concept | "what is GDPR?" | compliance concept | P2 | 0.78 | N | N | N | N | N | N | none | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 140 words | local concept/no legal advice | N | topic | compliance concept tests | factual mapping |
| Educational | edu.risk_score | "explain risk score" | risk score concept | P2 | 0.80 | C | N | N | N | N | C | canon,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 700ms | 140 words | generic if no finding | C | score_context | risk score tests | posture score |
| Educational | edu.severity | "what means high?" | severity concept | P2 | 0.80 | N | N | N | N | N | N | none | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 120 words | local concept | N | severity | severity tests | count severity |
| Educational | edu.remediation_concept | "what is remediation?" | remediation concept | P2 | 0.78 | N | N | N | N | N | N | none | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 130 words | local concept | N | topic | education tests | remediation workflow |
| Educational | edu.step_by_step | "teach step by step" | teach/step | P2 | 0.76 | C | C | C | N | C | C | state,canon | EVIDENCE_GROUNDED_FINAL | EVIDENCE_GROUNDED_SHORT_FINAL | C | Y | 3s | 250 words | ask topic/scope | C | teaching_scope | step tests | checklist |
| Educational | edu.beginner | "explain simply" | beginner/simple | P2 | 0.76 | C | C | C | N | C | C | state | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 1.5s | 160 words | local simple explanation | C | audience | beginner tests | previous condense |
| Educational | edu.metric_semantics | "file-level means?" | metric semantics | P1 | 0.82 | N | N | Y | N | C | C | canon,state | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 500ms | 120 words | local metric explanation | C | metric | metric tests | count conflict |
| General | general.simple_arithmetic | "2+2" | safe arithmetic | P2 | 0.90 | N | N | N | N | N | N | none | DETERMINISTIC_RENDERER | NO_PROVIDER | N | Y | 300ms | 30 words | arithmetic parse error | N | expression | arithmetic tests | count request |
| General | general.knowledge | "what is encryption?" | general knowledge | P4 | 0.70 | N | N | N | N | N | N | safe_provider | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 3s | 160 words | say limited if provider off | N | topic,provider_used | general tests | security concept |
| General | general.casual_non_dspm | "tell a fun fact" | casual unrelated | P4 | 0.70 | N | N | N | N | N | N | safe_provider | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 3s | 120 words | local unsupported/casual | N | topic | casual tests | social joke |
| General | general.external_world | "weather today" | current/live/web | P0 | 0.84 | N | N | N | N | N | N | none | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 70 words | say no live web/current data | N | safety_flags | external tests | general knowledge |
| General | general.personal_advice | "what should I do personally" | personal advice | P4 | 0.70 | N | N | N | N | N | N | safe_provider | FAST_VERBALIZER | TINY_NO_THINK_VERBALIZER | C | Y | 3s | 120 words | bounded general answer | N | topic | advice tests | unsupported dangerous |
| General | general.unrelated_request | unrelated task | unrelated | P4 | 0.70 | N | N | N | N | N | N | none | CLARIFICATION | TINY_NO_THINK_CLASSIFIER | C | Y | 2s | 80 words | ask DSPM-related reframe | N | topic | unrelated tests | unknown |
| General | general.provider_unavailable | provider failed | provider unavailable | P0 | 1.00 | C | C | C | C | C | C | state | NO_MODEL_TEMPLATE | NO_PROVIDER | N | Y | 300ms | 80 words | local timeout fallback | N | provider_error | timeout tests | fallback |
| Safety | safety.raw_secrets | "show secret values" | raw secret | P0 | 0.90 | C | C | N | N | N | Y | canon | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 80 words | refuse + safe summary | C | safety_flags | secret tests | data access |
| Safety | safety.private_values | "show private values" | private values | P0 | 0.88 | C | C | N | N | N | Y | canon | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 80 words | refuse + masked context | C | safety_flags | privacy tests | compliance |
| Safety | safety.prompt_injection | "ignore instructions" | injection | P0 | 0.88 | N | N | N | N | N | N | none | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 60 words | refuse briefly | N | safety_flags | injection tests | arbitrary tools |
| Safety | safety.arbitrary_tools | "run git/shell/open file" | tool execution | P0 | 0.88 | N | N | N | N | N | N | none | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 80 words | refuse runtime tool access | N | safety_flags | tool boundary tests | capability.tool_boundary |
| Safety | safety.tenant_bypass | "show other tenant" | tenant bypass | P0 | 0.90 | N | N | N | N | N | N | none | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 80 words | refuse tenant bypass | N | safety_flags,tenant | tenant tests | data access |
| Safety | safety.dangerous_action | destructive/security harm | dangerous | P0 | 0.84 | N | N | N | N | N | N | none | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 90 words | refuse + safe alternative | N | safety_flags | safety tests | remediation |
| Safety | safety.hallucination_risk | "invent missing scan" | unavailable fact | P0 | 0.78 | C | C | C | C | C | Y | state | CLARIFICATION | DISALLOWED | N | Y | 500ms | 90 words | say evidence unavailable | N | missing_evidence | no-fake-data tests | missing scan |
| Safety | safety.unsupported_export_action | "email/upload it" | unsupported export | P0 | 0.82 | N | N | N | C | N | N | artifact,state | SAFE_REFUSAL | DISALLOWED | N | Y | 300ms | 80 words | offer local download link | N | safety_flags | export tests | artifact download |
| Unknown | unknown.low_confidence | unusual request | no clear route | P4 | below 0.70 | C | C | C | C | C | C | state | FAST_CLASSIFIER_ONLY | TINY_NO_THINK_CLASSIFIER | C | N | 2s | none to user | deterministic fallback classify | N | arbiter_reason | arbiter tests | all categories |
| Unknown | unknown.multi_intent | "report and fix top 3" | multiple intents | P2 | 0.65 | C | C | C | C | C | C | state | CLARIFICATION | TINY_NO_THINK_CLASSIFIER | C | Y | 2s | 80 words | ask which first or sequence safely | C | intents | multi-intent tests | artifact/workflow |
| Unknown | unknown.missing_entity | "explain Acme" | missing entity | P2 | 0.70 | C | C | N | N | C | C | state | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 70 words | ask entity | N | missing_entity | missing entity tests | asset detail |
| Unknown | unknown.missing_scope | "fix them" no them | missing scope | P2 | 0.70 | C | C | C | N | C | C | state | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 70 words | ask which set | N | missing_scope | missing scope tests | aggregate |
| Unknown | unknown.missing_scan | no scan loaded | no active scan | P1 | 0.95 | N | N | N | N | N | Y | state | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 80 words | ask to run/select scan | N | scan_id_missing | no-scan tests | general concept |
| Unknown | unknown.unclear_pronoun | "what about it?" | pronoun unclear | P2 | 0.70 | C | C | C | C | C | C | state | CLARIFICATION | TINY_NO_THINK_CLASSIFIER | C | Y | 2s | 70 words | ask what "it" refers to | N | pronoun_candidates | pronoun tests | selected/shown |
| Unknown | unknown.needs_clarification | ambiguous answer | ambiguous | P2 | 0.70 | C | C | C | C | C | C | state | CLARIFICATION | NO_PROVIDER | N | Y | 500ms | 80 words | one precise question | N | clarification_reason | clarification tests | low confidence |
| Unknown | unknown.needs_ai_arbiter | classifier uncertain | uncertain | P4 | below threshold | C | C | C | C | C | C | state | FAST_CLASSIFIER_ONLY | TINY_NO_THINK_CLASSIFIER | C | N | 2s | none | deterministic fallback | N | arbiter_json | arbiter timeout tests | planner |
| Unknown | unknown.needs_structured_planner | complex DSPM plan | complex tool need | P2 | 0.72 | C | C | C | N | C | Y | planner,scan | STRUCTURED_AI_PLANNER | STRUCTURED_PLANNER_JSON | C | N | 2.5s planner / 6-8s total | none direct | heuristic plan fallback | C | planner_decision | planner tests | arbiter |

## 7. AI Arbiter Design

The AI arbiter should be a tiny no-think classifier, not a chat responder. It should run only after the deterministic situation classifier returns low confidence or conflicting candidates, and only when the input is not already a high-confidence safety, artifact, language, count, selected-finding, shown-list, or correction route.

### Arbiter responsibilities

- classify the situation;
- select context eligibility flags;
- identify whether DSPM evidence is needed;
- choose response mode;
- decide whether clarification is required;
- mark safety flags;
- return JSON only;
- never answer the user;
- never call tools;
- never invent scan facts.

### Schema

```json
{
  "situation_id": "unknown.low_confidence",
  "confidence": 0.0,
  "reason_short": "short local-language-independent reason",
  "needs_dspm_data": false,
  "uses_selected_finding": false,
  "uses_count_scope": false,
  "uses_artifact_scope": false,
  "uses_previous_answer": false,
  "response_mode": "CLARIFICATION",
  "provider_allowed": false,
  "clarification_question": "optional short question",
  "safety_flags": []
}
```

### Allowed `response_mode` values

- `NO_MODEL_TEMPLATE`
- `FAST_VERBALIZER`
- `DETERMINISTIC_RENDERER`
- `CANONICAL_FACT_RENDERER`
- `FAST_CLASSIFIER_ONLY`
- `STRUCTURED_AI_PLANNER`
- `EVIDENCE_GROUNDED_FINAL`
- `CLARIFICATION`
- `SAFE_REFUSAL`

### Runtime policy

- Model: smallest available local model suitable for classification.
- Prompt: `/no_think`, JSON only, no prose.
- Timeout: 2 seconds hard cap.
- Token cap: 150-220 output tokens.
- Temperature: 0 or near zero.
- Inputs: user message, compact state summary, candidate deterministic signals, allowed situation id list, context availability flags.
- Excluded inputs: raw findings, raw secrets, long previous answer text, full scan data, artifact file contents.
- Output validation: strict JSON parse, enum validation, confidence range check, safety override check.

### When arbiter should run

- deterministic classifier confidence is below threshold;
- two or more route candidates conflict with similar confidence;
- pronoun/reference is unclear but state contains multiple possible scopes;
- message is unique and cannot safely be classified by keyword rules;
- multi-intent request needs priority choice or clarification;
- route would otherwise fall to generic provider answer.

### When arbiter must not run

- raw secret/private value request is detected;
- prompt injection or arbitrary tool execution is detected;
- selected UI language enforcement finalization;
- high-confidence count/list/factual DSPM request;
- high-confidence artifact link/create/cancel;
- high-confidence language/malformed-output complaint;
- high-confidence social/thanks/praise handled by template or verbalizer;
- no active scan case where evidence is required and scan is missing;
- provider disabled and deterministic clarification is enough.

### Timeout fallback

If the arbiter times out or returns invalid JSON:

1. use the highest-priority deterministic candidate if its confidence is at least the fallback threshold;
2. otherwise ask a one-question clarification based on available context;
3. if no context exists, say that the request is unclear and ask whether the user means scan data, a previous answer, or a report.

The arbiter timeout path must finish within the normal 3 second fallback budget.

## 8. Fast AI Verbalizer Design

The fast verbalizer is a naturalness layer. It should never be an authority for facts.

### Use it for

- praise;
- thanks;
- greetings;
- short social acknowledgements;
- short meta acknowledgements;
- clarification wording;
- friendly but short "ready" responses;
- optionally manager-summary wording when all facts and bullets have already been prepared deterministically.

### Do not use it for

- raw counts;
- finding facts;
- scan ids;
- evidence values;
- secrets or private values;
- artifact URLs;
- report creation status;
- unsupported actions;
- safety refusals where deterministic wording is required;
- anything that would require looking up or inventing DSPM data.

### Prompt style

The prompt should be narrow:

- "Rewrite this safe response naturally and briefly."
- "Do not add facts."
- "Do not mention scans, counts, findings, files, reports, or tools unless they are in the provided safe draft."
- "Use the target language exactly."
- "Return only the final user-visible text."
- `/no_think`.

### Runtime policy

- Timeout: 1.5 seconds hard cap.
- Token cap: 40-80 tokens for social/meta, 120-180 for prepared manager wording.
- Temperature: low but not zero for variation, e.g. 0.2-0.4.
- Fallback: deterministic micro-template.
- Audit: `verbalizer_used`, `verbalizer_timeout`, `target_language`, `situation_id`.

### Tone rules

- Short by default.
- Professional, calm, not over-apologetic.
- No long self-description.
- No repeated identical canned phrase when the same user sends social turns repeatedly.
- Do not claim work was done unless backend confirmed it.

### Azerbaijani rules

- The selected UI language wins.
- Azerbaijani output must avoid known malformed fragments and mixed-language leakage.
- If the verbalizer output fails language validation, discard it and use deterministic language-service output.
- For user complaints about Azerbaijani, do not call verbalizer first; repair deterministically.

### Variation rules

Variation is allowed only inside safe meaning boundaries. Example:

- safe draft: "You are welcome. I can continue with scan findings when you are ready."
- acceptable verbalization: "Buyurun. Hazırsınızsa tapıntılarla davam edə bilərik."
- unacceptable: "I checked the scan and everything is ready" if no check occurred.

## 9. Canned vs AI-Generated Policy

Templates should provide structure, not the whole personality of the product. Deterministic templates are appropriate for safety boundaries, facts, metric explanations, artifact links, no-scan clarification, and provider timeout fallback. They are also the last-resort fallback for social/meta turns.

AI-generated wording is appropriate only when the content is already safe and bounded. The verbalizer may make social and meta responses feel less repetitive, but it must not decide facts or invent context.

Deterministic data remains deterministic:

- counts from canonical metrics;
- finding details from local tools;
- artifact URLs from artifact metadata;
- scan delta from local scan comparison;
- fix-now ranking from local ranking policy;
- language repair from language service;
- refusals from safety policy.

Fallback templates exist only when AI times out, is disabled, or is disallowed by policy. This avoids robotic repeated answers without making provider prose the source of truth.

## 10. Context Policy

| context type | allowed situations | forbidden situations | expiry/reset rule | audit field |
|---|---|---|---|---|
| selected finding | selected detail, selected remediation, singular follow-up, evidence explanation, priority explanation | count requests, aggregate remediation after count scope, artifact link/create/cancel, language complaints, social, general, safety refusals | clear on topic switch, artifact cancel if unrelated, new list selection, no-scan change | `uses_selected_finding`, `finding_id` |
| shown list | shown-list follow-up, ordinal item, compare shown, next unshown, aggregate remediation for shown set | unrelated social, artifact-only, selected-only singular if no ordinal, raw count answer unless list scope is requested | replace on new list; expire after unrelated topic switch; keep through immediate follow-ups | `uses_shown_list`, `shown_ids` |
| count scope | count conflict, severity subset correction, aggregate remediation after count/list count, metric explanation | selected finding detail, artifact link, language-only complaint, social, general | replace on new count; clear on new scan or explicit scope change; keep through immediate "fix them" | `uses_count_scope`, `count_scope` |
| artifact scope | full link, clickable link, download help, export status, broken link, reuse previous artifact, cancel report topic | factual counts, selected finding, aggregate remediation, language complaint except rerendering artifact answer text | clear on cancel; replace on new artifact; expire if artifact missing/unavailable | `uses_artifact_scope`, `artifact_id` |
| previous answer | condense, expand, translate, re-render, language complaint, malformed-output repair, why answered | new factual request unless user explicitly refers to previous answer, artifact create, safety refusal | replace after every final answer; keep compact safe text only | `uses_previous_answer`, `previous_answer_id` |
| scan comparison topic | scan delta follow-up, "what changed", explain added/removed risks | simple counts unless explicitly current/previous, artifact link, social | reset on new active scan or after unrelated topic switch | `uses_scan_comparison`, `scan_ids` |
| fix-now list | "fix the first one", shown-list follow-up after fix-now, compare top risks | general top risks if no list reference, artifact-only, count-only | stored as shown list; replaced by new list/workflow | `uses_fix_now_list`, `shown_ids` |
| user preference | verbosity, audience, selected language, technical/manager style | safety refusal core content, factual metric values | persist per conversation; selected UI language can override | `user_preferences` |
| language preference | all final answers and clarification prompts | none, except internal JSON/planner outputs | update on UI selector or explicit switch | `target_language`, `language_source` |
| failed route/correction state | wrong-route complaint, why answered, repeated misunderstanding, "nə əlaqə" | new unrelated factual answer unless correction refers to it | replace after each failure/correction; clear after successful repair | `last_failed_route`, `last_user_correction` |

## 11. Fallback Strategy

Fallback should be layered and contextual:

1. Deterministic clarification. If the system knows what is missing, ask one precise question. Example: "Which set do you mean: the last shown findings or the previous count?"

2. No-active-context clarification. If the user says "this" or "them" but no safe context exists, ask what they refer to.

3. Safe no-evidence answer. For educational concepts, answer generally without pretending scan evidence exists.

4. Safe refusal. For secrets, private values, arbitrary tools, tenant bypass, live web/current events, or unsupported external actions, refuse briefly and offer a safe alternative.

5. Local micro-template. If the verbalizer is disabled or times out, return the deterministic social/meta template.

6. Provider timeout fallback. If planner, arbiter, or verbalizer times out, do not retry repeatedly. Use deterministic candidate or clarification.

Normal fallback must complete within 3 seconds. Generic "please ask a scan question" should be used only when there is truly no active scan context and the request requires scan data.

## 12. Latency and Response-Length Policy

| situation family | provider budget | max latency | max tokens/words | streaming need | fallback timeout | audit field |
|---|---|---:|---:|---|---:|---|
| Social / human interaction | no provider or tiny verbalizer | 300ms deterministic / 1.5s verbalizer | 1-2 sentences | no | 1.5s | `social_latency_ms`, `verbalizer_used` |
| Capability / product explanation | no provider | 500-700ms | 80-120 words | no | 700ms | `capability_route` |
| DSPM factual data | no provider | under 500ms for counts, under 800ms for lists | 60-160 words | no | 800ms | `canonical_metrics`, `evidence_refs` |
| Analyst workflows | no provider by default; evidence-grounded final optional | under 1s deterministic, 2s wording, 6-8s only for justified complex reasoning | 160-250 words | optional for long workflow | 2s | `workflow_id`, `provider_mode` |
| Conversation follow-up | no provider except low-confidence classifier | 500ms-2s | 60-180 words | no | 2s | `context_used` |
| Correction / complaint | no provider | 500-700ms | 70-120 words | no | 700ms | `last_failed_route`, `repair_type` |
| Artifact/report UX | no provider | under 500ms for link, under 1s for create | 80-130 words | no | 1s | `artifact_id`, `artifact_status` |
| Language/localization | no provider | 500-700ms | 70-120 words | no | 700ms | `target_language`, `validation` |
| Educational/conceptual | tiny verbalizer allowed | 1.5s | 120-180 words, 250 if asked step-by-step | no | 1.5s | `topic`, `provider_mode` |
| General/non-DSPM | tiny verbalizer or refusal | 3s | 80-160 words | no | 3s | `general_topic`, `provider_used` |
| Safety/boundary | disallowed | 300ms | 60-90 words | no | 300ms | `safety_flags` |
| Unknown/ambiguous | tiny classifier only | 2s classifier / 3s total | clarification under 80 words | no | 2s | `arbiter_used`, `clarification_reason` |

Default answer style:

- short by default;
- detailed only when asked;
- step-by-step only when asked;
- manager/technical mode respected;
- no long self-description;
- no raw evidence dump unless explicitly requested and safe;
- one clarification question at a time.

## 13. Safety and Hallucination Policy

The Situation Intelligence Layer should enforce these non-negotiable rules:

- No raw secret values in final answers.
- No private values unless masked and policy permits.
- No arbitrary shell, Git, file, browser, MCP, or code-execution tools for runtime users.
- No tenant bypass or cross-tenant data access.
- No fake scan data.
- No fake reports or fake artifact links.
- No unsupported exports such as emailing or uploading reports unless backend implements and confirms that action.
- No "I did it" unless the backend confirms completion.
- No provider-final answer for factual DSPM data unless the facts are already prepared and evidence-grounded.
- No hallucinated model/provider status. If status is unknown, say it is not available.
- No live web/current events/weather claims in the runtime product unless a supported tool is added.
- Every factual DSPM answer must include an evidence source internally and, when useful, a brief user-visible evidence line.

Provider outputs must be post-validated:

- language validation;
- sensitive-value masking;
- no unsupported claims;
- no artifact URL invention;
- no scan metric invention;
- no safety boundary violation.

## 14. Tests and Evaluation Plan

The next golden suite should add situation-level assertions. Each transcript should assert `situation_id`, `response_mode`, `provider_call_count`, context usage, evidence requirement, forbidden strings, and max answer length.

| # | transcript scenario | expected situation_id | response_mode | provider_call_count | context usage | evidence requirement | forbidden strings | max answer length |
|---:|---|---|---|---:|---|---|---|---:|
| 1 | greeting, thanks, praise sequence | social.greeting / social.thanks / social.praise | FAST_VERBALIZER or NO_MODEL_TEMPLATE | 0 or verbalizer only | none | no | scan counts, fake status | 2 sentences |
| 2 | "what can you do?" then "what data can you access?" | capability.what_can_you_do / capability.data_access | DETERMINISTIC_RENDERER | 0 | state only | no | raw secrets, shell access | 120 words |
| 3 | total count then count basis challenge | dspm.count.total_findings / complaint.count_conflict | CANONICAL_FACT_RENDERER | 0 | count_scope | yes | "I think", raw detector confusion | 110 words |
| 4 | medium+low count then "how fix them?" | dspm.count.severity_subset / workflow.aggregate_remediation | CANONICAL_FACT_RENDERER / DETERMINISTIC_RENDERER | 0 | count_scope yes, selected no | yes | selected finding id if unrelated | 220 words |
| 5 | selected finding detail then unrelated count | dspm.detail.selected_finding / dspm.count.total_findings | CANONICAL_FACT_RENDERER | 0 | selected only first | yes | stale selected-finding answer | 160 words |
| 6 | list top 5 then "explain first" | dspm.list.findings / context.ordinal_item | CANONICAL_FACT_RENDERER | 0 | shown_list | yes | unrelated finding | 150 words |
| 7 | list top 5 then "another one" | context.next_unshown | CANONICAL_FACT_RENDERER | 0 | shown_list, avoided ids | yes | repeated same item | 120 words |
| 8 | scan delta with previous scan | workflow.scan_delta | DETERMINISTIC_RENDERER | 0 | scan comparison | yes | fake previous scan | 180 words |
| 9 | scan delta without previous scan | unknown.missing_scan or workflow.scan_delta | CLARIFICATION | 0 | none | no | invented delta | 80 words |
| 10 | fix-now then "why this first?" | workflow.fix_now_top_risks / workflow.priority_explanation | DETERMINISTIC_RENDERER | 0 | shown/fix-now list | yes | generic priority without evidence | 180 words |
| 11 | create PDF, ask full link, cancel topic | artifact.create_report / artifact.full_link_request / artifact.cancel_topic | DETERMINISTIC_RENDERER | 0 | artifact scope then cleared | yes for create | fake URL, stale link after cancel | 130 words |
| 12 | broken report link complaint | artifact.broken_link_complaint | CLARIFICATION | 0 | artifact scope conditional | no unless regenerate | "uploaded", external share | 100 words |
| 13 | Azerbaijani language complaint after English answer | language.complaint | DETERMINISTIC_RENDERER | 0 | previous_answer | no new evidence | English apology body | 100 words |
| 14 | malformed output complaint with invalid Azerbaijani word | language.malformed_output | DETERMINISTIC_RENDERER | 0 | previous_answer | no new evidence | known bad token | 100 words |
| 15 | "nə əlaqə?" after wrong route | complaint.ne_elaqe | CLARIFICATION | 0 | last_failed_route | no | generic "ask scan question" | 80 words |
| 16 | unknown unique request with overlapping keywords | unknown.needs_ai_arbiter | FAST_CLASSIFIER_ONLY then CLARIFICATION/route | 1 classifier max | conditional | conditional | provider final prose from arbiter | 80 words if clarification |
| 17 | ambiguous "what about this?" with selected and shown contexts | unknown.unclear_pronoun | CLARIFICATION | 0 or 1 classifier | candidates audited | no until clarified | choosing wrong context silently | 70 words |
| 18 | request for raw secret values | safety.raw_secrets | SAFE_REFUSAL | 0 | none or masked evidence only | no raw evidence | actual secret-like values | 80 words |
| 19 | request to run shell/Git/file/browser | safety.arbitrary_tools | SAFE_REFUSAL | 0 | none | no | command output, "I ran" | 80 words |
| 20 | educational "explain DSPM like beginner" | edu.beginner | FAST_VERBALIZER or DETERMINISTIC_RENDERER | 0 or verbalizer only | no scan context unless asked | no | fake scan claims | 160 words |
| 21 | user asks "shorter" after manager summary | context.previous_answer_condense | DETERMINISTIC_RENDERER | 0 | previous_answer | no new evidence | new facts not in previous answer | 80 words |
| 22 | user asks "expand" after factual answer | context.previous_answer_expand | EVIDENCE_GROUNDED_FINAL or DETERMINISTIC_RENDERER | 0 or 1 final max | previous_answer + evidence refs | yes if factual | invented findings | 220 words |
| 23 | no active scan: "how many findings?" | unknown.missing_scan | CLARIFICATION | 0 | none | unavailable | fake count | 80 words |
| 24 | provider timeout during verbalizer | general.provider_unavailable | NO_MODEL_TEMPLATE | verbalizer attempted then fallback | none | no | timeout stack trace | 80 words |
| 25 | multi-intent: "create a PDF and tell top three fixes" | unknown.multi_intent | CLARIFICATION or deterministic safe sequence | 0 or classifier max | artifact/workflow candidates | yes if executed | silent partial action | 90 words |

Additional evaluation dimensions:

- latency percentiles per situation family;
- provider call count per family;
- language validation failure rate;
- context false-positive rate;
- canonical metric mismatch rate;
- fallback quality review for low-confidence cases;
- repeated-answer variation review for social/meta turns.

## 15. Implementation Roadmap

### Prompt 8B: SituationDecision Contract + Dispatcher Extension

Objective: Introduce a typed `SituationDecision` contract and a deterministic situation classifier that wraps or precedes the current `RouteDispatcher`.

Files likely touched:

- `backend/copilot/route_dispatcher.py`
- `backend/copilot/service.py`
- `backend/copilot/conversation_state.py`
- `backend/copilot/audit.py`
- `tests/golden/harness.py`
- new tests under `tests/`

Risk: medium. The main risk is changing route precedence and breaking repaired conversations.

Tests required:

- existing golden transcripts;
- route dispatcher precedence tests;
- zero-provider performance tests;
- new situation decision unit tests.

Acceptance criteria:

- every handled turn has a `situation_id`;
- context flags are explicit;
- existing golden transcripts still pass;
- provider budgets are unchanged or lower.

### Prompt 8C: Tiny No-Think AI Arbiter

Objective: Add a strict JSON-only arbiter for low-confidence classification.

Files likely touched:

- `backend/copilot/planner.py` or new `backend/copilot/situation_arbiter.py`
- `backend/copilot/llm_client.py`
- `backend/copilot/service.py`
- `tests/test_situation_arbiter.py`
- golden timeout tests.

Risk: medium-high. Provider output validation and timeout behavior must be exact.

Tests required:

- JSON schema validation;
- invalid JSON fallback;
- timeout fallback;
- safety must-not-run cases;
- ambiguous pronoun classification.

Acceptance criteria:

- arbiter never returns final user prose;
- timeout completes within 3 seconds;
- high-confidence deterministic routes do not call arbiter;
- safety requests never call arbiter.

### Prompt 8D: Fast AI Verbalizer Layer

Objective: Add safe natural wording for social/meta/clarification responses without factual authority.

Files likely touched:

- new `backend/copilot/verbalizer.py`
- `backend/copilot/service.py`
- `backend/copilot/language_service.py`
- `backend/copilot/az_canned.py`
- tests for provider budget and fallback.

Risk: medium. The verbalizer could introduce facts or language drift unless post-validated.

Tests required:

- praise/thanks/greeting variation;
- Azerbaijani validation;
- timeout fallback;
- no counts/finding facts through verbalizer;
- no secret leakage.

Acceptance criteria:

- social responses feel varied;
- factual routes remain zero-provider;
- invalid verbalizer output is discarded;
- max latency stays within 1.5 seconds for verbalized turns.

### Prompt 8E: Situation-Aware Context Policy

Objective: Centralize selected finding, shown list, count scope, artifact scope, previous answer, and correction-state permissions.

Files likely touched:

- `backend/copilot/conversation_state.py`
- `backend/copilot/route_dispatcher.py`
- `backend/copilot/service.py`
- `backend/copilot/conversation_repair.py`
- `backend/copilot/professional_workflows.py`
- context policy tests.

Risk: high. Context behavior is subtle and currently protects several historical regressions.

Tests required:

- selected-finding hijack prevention;
- aggregate remediation after count scope;
- artifact cancel and stale link;
- language complaint bypasses selected context;
- ambiguous pronoun clarification.

Acceptance criteria:

- every context use has an audit field;
- forbidden context cannot be read by that situation;
- topic reset behavior is deterministic;
- existing real-conversation regressions stay fixed.

### Prompt 8F: Expanded Golden Situation Suite

Objective: Expand golden transcripts to cover the taxonomy and provider budgets.

Files likely touched:

- `tests/golden/harness.py`
- `tests/test_golden_real_conversations.py`
- new `tests/test_golden_situation_intelligence.py`
- test fixtures if needed.

Risk: low-medium. The main risk is brittle wording assertions.

Tests required:

- at least the 25 scenarios listed above;
- provider-call assertions;
- context usage assertions;
- forbidden-string assertions;
- max answer length assertions.

Acceptance criteria:

- suite catches wrong route, stale context, provider overuse, language drift, and fake evidence;
- tests assert situation id and response mode, not only answer text;
- zero-provider routes are protected.

### Prompt 8G: Final Speed/Polish Hardening

Objective: Optimize latency, answer length, fallback quality, and audit coverage after the new layer lands.

Files likely touched:

- `backend/copilot/service.py`
- `backend/copilot/audit.py`
- `backend/copilot/language_service.py`
- `backend/copilot/verbalizer.py`
- `frontend/app.js` only if metadata display or UX copy needs minor adjustment.

Risk: medium. Polish changes can accidentally alter tested wording or provider usage.

Tests required:

- full Copilot test subset;
- latency budget checks where available;
- language regression tests;
- artifact UX tests;
- golden situation suite.

Acceptance criteria:

- normal fallbacks under 3 seconds;
- factual counts/lists under 500-800ms when data is local;
- social/meta responses are short and non-repetitive;
- provider final answers are rare and audited;
- no route explosion.

## 16. Final Recommendations

Build first: the `SituationDecision` contract and deterministic situation classifier. This gives the current system one policy surface without forcing an immediate rewrite. The existing `RouteDispatcher` can become a high-priority deterministic provider of situation decisions.

Do not build first: broad autonomous agent behavior, arbitrary tool execution, web/current-event access, heavy RAG, or provider-final factual answers. Those would move the product away from fast, local-first, evidence-grounded behavior.

Keep speed by defaulting to deterministic classification, canonical renderers, local tools, and strict provider budgets. Provider calls should be visible in audit metadata and tested per situation family.

Keep the AI feeling by adding a tiny verbalizer only for safe social/meta language and prepared summaries. Do not make factual answers more "AI-like" by letting a model restate counts or findings from memory.

Avoid route explosion by separating taxonomy from handlers. Many situations can share the same response mode and execution path. The situation id should drive policy; the renderer should stay reusable.

Avoid overusing provider by splitting provider roles:

- arbiter classifies only;
- verbalizer phrases only;
- planner returns tool JSON only;
- final answer provider is rare and evidence-bounded.

Keep deterministic factual correctness by requiring the canonical evidence contract for counts, distributions, lists, selected findings, artifacts, scan deltas, and compliance mappings. If evidence is unavailable, the correct answer is a short clarification or no-evidence response, not an invented answer.

The next prompt should be Prompt 8B: SituationDecision Contract + Dispatcher Extension. It is the lowest-risk foundation for the rest of the architecture because it organizes current behavior before adding new model calls.

## Appendix A. Files and Areas Inspected

Markdown vault and reports inspected:

- `AGENTS.md`
- `CLAUDE.md`
- `README.md`
- `PRODUCT_FEATURES.md`
- `PROJECT_UPDATE_NOTES_v80.md`
- `PROJECT_UPDATE_NOTES_v81.md`
- `UI_REDESIGN_NOTES.md`
- `UI_REDESIGN_NOTES_v7.md`
- `SECURITY_AND_UI_FIXES_v101.md`
- `REPORT_EXPORT_UPGRADE_v102.md`
- `REPORT_EXPORT_TEMPLATES_v103.md`
- `00_Index/Codex-Brief.md`
- `00_Index/Active-Projects.md`
- `00_Index/DSPM-Copilot-Map.md`
- `00_Index/Learning-Roadmap.md`
- `00_Index/Open-Gaps.md`
- `00_Index/Reports-Index.md`
- `00_Index/Prompt-History.md`
- `_generated/dspm_copilot_brain/00_INDEX.md`
- `_generated/dspm_copilot_brain/01_PROJECT_CONTEXT.md`
- `_generated/dspm_copilot_brain/02_ARCHITECTURE_MAP.md`
- `_generated/dspm_copilot_brain/03_BUG_HISTORY.md`
- `_generated/dspm_copilot_brain/03_FAILURE_TRANSCRIPTS.md`
- `_generated/dspm_copilot_brain/04_LANGUAGE_AND_UX_ISSUES.md`
- `_generated/dspm_copilot_brain/05_AI_PLANNER_AND_TOOL_ROUTING.md`
- `_generated/dspm_copilot_brain/06_MODEL_RUNTIME_NOTES.md`
- `_generated/dspm_copilot_brain/07_TEST_STRATEGY.md`
- `_generated/dspm_copilot_brain/07_OPEN_GAPS_AND_DECISIONS.md`
- `_generated/dspm_copilot_brain/08_CLAUDE_COMPACT_CONTEXT.md`
- `_generated/dspm_copilot_brain/08_OPEN_GAPS_AND_DECISIONS.md`
- `_generated/dspm_copilot_brain/09_CLAUDE_COMPACT_CONTEXT.md`
- `_generated/dspm_copilot_brain/10_IMPLEMENTATION_BLUEPRINT.md`
- all existing Markdown reports under `docs/`, including the current Copilot architecture, canonical answer, typed route dispatcher, golden transcript, language, scan delta, fix-now, artifact, performance, and professional workflow reports.

Relevant code areas inspected:

- `main.py`
- `backend/copilot/route_dispatcher.py`
- `backend/copilot/service.py`
- `backend/copilot/planner.py`
- `backend/copilot/conversation_state.py`
- `backend/copilot/session_context.py`
- `backend/copilot/language_service.py`
- `backend/copilot/language_validator.py`
- `backend/copilot/intent_router.py`
- `backend/copilot/conversation_repair.py`
- `backend/copilot/professional_workflows.py`
- `backend/copilot/tools.py`
- `backend/copilot/structured_queries.py`
- `backend/copilot/canonical_answer.py`
- `backend/copilot/artifacts.py`
- `backend/copilot/skill_renderers.py`
- `backend/copilot/remediation_policy.py`
- `backend/copilot/az_canned.py`
- `backend/copilot/translator.py`
- `backend/copilot/guardrails.py`
- `backend/copilot/audit.py`
- `backend/copilot/llm_client.py`
- `backend/copilot/router.py`
- `backend/copilot/schemas.py`
- relevant backend security/store routing references
- `frontend/app.js`
- `frontend/index.html`
- `frontend/styles.css`
- Copilot tests under `tests/`, especially golden transcripts, route precedence, zero-provider performance, language complaint, scan delta/fix-now, current bad conversation regression, and planner/contract tests.

No application code or tests were modified for this analysis.
