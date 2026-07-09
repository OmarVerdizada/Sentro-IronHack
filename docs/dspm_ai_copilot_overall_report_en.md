# DSPM AI Copilot — Overall Product, Purpose, and Technical Report

**Purpose of this report:** This report summarizes the product vision, technical architecture, major problems, completed improvements, and next direction discussed throughout the conversation.

**Project type:** Local-only DSPM AI Copilot  
**Core principle:** The AI Copilot must understand the user, make correct decisions based on existing scan/finding/evidence data, present answers naturally and differently each time, and never invent facts.

---

## 1. What is the product?

This product is a local AI Copilot for **Data Security Posture Management (DSPM)**.

In simple terms, it is an intelligent assistant that explains scan results, findings, risks, severity levels, remediation steps, and security posture information to the user.

The goal is not to build a simple “chatbot.” The goal is to build a system that behaves like this:

```text
User asks a question
→ Copilot understands what the user wants
→ finds the required scan/finding/evidence
→ prioritizes risks correctly
→ remembers the selected finding
→ gives step-by-step remediation when needed
→ answers in the user’s language, naturally and with variation
```

The key product difference is:

```text
Chatbot: gives a prepared answer.
AI Copilot: understands the situation, keeps context, works with evidence, makes decisions, and helps the user act.
```

---

## 2. Main product goal

The main goal is to build a **local AI Copilot that behaves like a security analyst**.

The Copilot must be able to:

- Explain scan results
- Count Critical / High / Medium / Low findings
- Select a random finding or the riskiest finding
- Remember the selected finding
- Connect follow-ups such as “What should I do?”, “explain step by step”, and “nə etməliyəm?” to the selected finding
- Provide remediation steps
- Create professional workflows such as manager summaries, triage plans, and fix-now plans
- Correctly detect the user’s language and answer in that language
- Give different, natural, AI-like answers each time
- Use a 3-second fallback when the model is slow or unavailable
- Avoid system failure when the provider/model crashes
- Avoid exposing raw secrets, sensitive content, or hallucinated findings

---

## 3. Non-technical product explanation

This Copilot acts as an “analyst assistant” for security teams.

For example, the user writes:

```text
Tell me about one medium risk
```

The Copilot should reason like this:

```text
The user wants one concrete finding from MEDIUM severity.
Find MEDIUM findings in the scan data.
Select one finding.
Show the filename, severity, risk score, risk types, and scan ID.
Store this finding as the current selected finding.
```

Then the user writes:

```text
What should I do?
```

The Copilot must not treat this as a new independent question. It must understand it as a follow-up about the previously selected finding.

Correct behavior:

```text
Step-by-step remediation plan for the selected MEDIUM finding...
```

Wrong behavior:

```text
Which finding do you mean?
```

If a finding has already been selected, the Copilot should not ask again.

---

## 4. Why this is not just RAG

RAG is only one layer of this system.

RAG does this:

```text
Question → retrieve relevant data/evidence → generate answer
```

But our Copilot must do more:

```text
Understand the user’s intent
Keep conversation context
Remember the selected finding
Connect follow-ups correctly
Build workflows
Choose the response language
Write the answer naturally
Handle fallback behavior
Validate safety and policy
```

Therefore, the correct architecture for our system is:

```text
Input Understanding
→ Situation / Route
→ Conversation State
→ Evidence / RAG
→ Task / Workflow
→ Response Brainmap
→ Controlled Verbalizer
→ Fallback
→ Safety / Policy
→ Polish / Validation
→ Memory / Preference
→ Golden Tests
```

RAG is important, but RAG alone does not create an AI Copilot.

---

## 5. Important layers

### 5.1 Input Understanding Layer

This layer understands what the user means.

Examples:

```text
salam
hello
one medium risk
what should I do
nə etməliyəm
why do you repeat the same answer?
is the model working?
```

Each of these is a different situation.

This layer must not be solved by manually fixing word by word. The goal is universal meaning understanding.

---

### 5.2 Situation / Route Layer

This layer classifies the request into a category:

```text
SOCIAL
CAPABILITY
ASSISTANT_BEHAVIOR_META
MODEL_PROVIDER_STATUS
DSPM_FACTUAL
TASK_FRAME
SCAN_OPERATION
PROFESSIONAL_WORKFLOW
LANGUAGE_AND_OUTPUT_QUALITY
UNSUPPORTED_OR_OUT_OF_SCOPE
AMBIGUOUS_OR_UNKNOWN
```

If the route is wrong, the answer will also be wrong.

For example:

```text
What should I do?
```

If a selected finding exists, this should become:

```text
PROFESSIONAL_WORKFLOW.remediation_steps
```

If no selected finding exists, it may become a clarification request.

---

### 5.3 Conversation State Layer

This is one of the most critical layers.

It must store:

- the last shown finding
- the current selected finding
- the active task frame
- shown items
- the user’s style preference
- the last answer language
- recent response fingerprints
- context for short follow-ups

One of the main problems we experienced was this: the system showed a finding, but then did not use that finding correctly when the user asked “What should I do?”

---

### 5.4 Evidence / RAG Layer

This layer brings real evidence into the answer: scan data, findings, severity, metrics, and risk types.

Its rules are:

```text
If evidence does not exist, do not invent it.
If a finding does not exist, do not create a fake finding.
If the user asks for a count, answer with a count metric.
If the user asks for detail, answer with a concrete finding.
```

---

### 5.5 Task / Workflow Layer

This layer handles work-oriented requests:

```text
What should I do?
Explain step by step
fix now
manager summary
technical remediation
riskiest item
triage plan
```

This is one of the main layers that separates the Copilot from a chatbot.

---

### 5.6 Response Brainmap Layer

Brainmap is one of the key architecture decisions.

The answer should not start as a fixed sentence. First, the system must create the “brain” of the answer.

The Brainmap defines:

```text
What is the purpose of this answer?
What must it say?
What must it not say?
Does it require evidence?
Is provider final allowed?
Which language should the answer use?
After how many seconds should fallback activate?
Can the selected finding be used?
Should the answer be short, detailed, or normal?
```

This is not a prepared answer. It is a response map.

---

### 5.7 Controlled Verbalizer Layer

This layer turns the Brainmap into a natural answer.

Core principle:

```text
The Brainmap is stable.
The final wording may vary.
Facts do not change.
Words can change.
```

For example, the Brainmap says:

```text
The user is unhappy about repeated answers.
Acknowledge the repetition.
Do not talk about a selected finding.
Answer briefly and naturally.
```

The verbalizer can express that in different ways:

```text
You’re right, that answer should not have repeated. I need to fix the variation/state logic there.
```

Or another time:

```text
Good catch — the greeting should not come back with the same wording every time. That means the variation state did not apply correctly.
```

---

### 5.8 Fallback Layer

Prepared answers are not the main path.

Prepared answers are only the B-plan:

```text
The model thinks for more than 3 seconds
→ fallback variant is returned

Provider crashes
→ fallback variant is returned

Verbalizer returns malformed output
→ fallback variant is returned
```

Even the fallback should not always be the same sentence. It should use Brainmap-based slots and variants.

---

### 5.9 Safety / Policy Layer

This layer prevents:

- exposing raw secrets
- inventing non-existent findings
- claiming unsupported tool capabilities
- telling the user that shell/browser/file tools are available
- answering with a selected finding when no selected finding is allowed
- exposing internal fallback text
- broadening provider final unnecessarily

---

### 5.10 Polish / Validation Layer

This layer validates the final answer:

- Is the language correct?
- Is the answer incomplete?
- Does it contain forbidden text?
- Did Azerbaijani leak into an English answer?
- Did an English input receive an English answer?
- Are facts preserved in evidence routes?
- Did a selected-finding fallback appear in a meta question?

---

### 5.11 Memory / Preference Layer

This layer stores the user’s preferences.

For example:

```text
your answer is too long
answer shorter
qısa cavab ver
write in more detail
```

These should not only receive a reply. They must update state:

```text
preferred_verbosity=short
```

Then future answers should become shorter.

---

### 5.12 Eval / Golden Test Layer

This layer turns real chat problems into tests.

Our approach:

```text
Do not test exact sentences.
Test meaning, policy, language, evidence, and state.
```

Tests should verify:

- the answer is not identical every time
- the answer is in the correct language
- the selected finding is preserved
- provider final is not called incorrectly
- internal fallback text is not visible
- remediation is connected to the correct finding
- English input does not receive an Azerbaijani answer

---

## 6. Summary of the main work completed

Throughout the conversation, the product was improved in the following directions.

### 6.1 Basic routing and zero-provider

Simple inputs such as greetings, status checks, capability questions, and arithmetic should not need the model.

Problem:

```text
Simple inputs sometimes went to the model and returned slow or low-quality answers.
```

Solution direction:

```text
Fast deterministic routes
zero-provider small talk
provider health circuit breaker
```

---

### 6.2 Scan/finding/count consistency

Problem:

```text
The user asks for MEDIUM, but the system answers with CRITICAL.
Counts differ across different routes.
A randomly selected item is lost in the next follow-up.
```

Solution direction:

```text
Canonical answer
evidence contract
count/scope consistency
selected finding state
task frame
```

---

### 6.3 Assistant behavior meta

Problem:

Questions such as:

```text
why do you repeat the same answer?
what do you mean?
your answer is too long
```

were being interpreted as DSPM finding questions.

Solution direction:

```text
ASSISTANT_BEHAVIOR_META family
style feedback
previous answer clarification
answer quality complaint
```

---

### 6.4 Brainmap architecture

Problem:

```text
The system either gave a prepared answer or sent the turn too freely to the provider.
```

Solution direction:

```text
ResponseBrainmap
must_say
must_not_say
provider policy
fallback policy
style policy
evidence policy
```

---

### 6.5 Controlled natural verbalizer

Problem:

```text
The Copilot felt like a bot because it repeated the same answers.
```

Goal:

```text
Prepared answer is not the main path.
AI answer is the main path.
Prepared answer is only the 3-second fallback.
```

---

### 6.6 Structured follow-up regression fix

Problem:

```text
Tell me about one medium risk
→ a finding was shown

What should I do?
→ internal fallback was returned
```

This was a serious regression.

Correct behavior:

```text
What should I do?
→ remediation for the selected finding
```

Solution direction:

```text
selected finding persistence
structured remediation follow-up
explicit filename override
verbalizer must not swallow structured routes
```

---

### 6.7 Language runtime

The last major problem:

```text
User: hello
AI: Azerbaijani answer
```

This shows that the system became too indexed toward Azerbaijani.

New goal:

```text
Clear English input → English answer
Clear Azerbaijani input → Azerbaijani answer
Unknown fresh session → English fallback
Current-turn language beats previous language
Short ambiguous input only inherits previous language when truly ambiguous
```

The goal is no longer to manually fix Azerbaijani. The goal is to build a universal language runtime.

---

## 7. Main non-technical questions and answers

### Question: Why is this product needed?

Security scan results are often long, messy, and hard to read. The Copilot makes them understandable for analysts, prioritizes them, and gives next steps.

---

### Question: Is this just a chatbot?

No. A chatbot only replies. A Copilot keeps context, selects risks, works with evidence, builds remediation plans, and manages workflows.

---

### Question: How much freedom does the AI have?

The AI cannot freely invent facts. It mainly verbalizes based on the Brainmap. Facts, evidence, routes, and safety are controlled by the backend.

---

### Question: Will there be prepared answers?

Prepared answers should not be the main path. They should only be the B-plan fallback for cases such as:

```text
model is slow
model is unavailable
verbalizer returns invalid output
```

Normally, answers should be natural and varied.

---

### Question: Which language should the product use?

The current target is an English-stable system. Azerbaijani should also work, but it must not behave as the default.

Correct rule:

```text
The answer should use the language of the current user message.
```

---

### Question: Is RAG enough?

No. RAG retrieves evidence. To be a Copilot, the system also needs state, workflow, brainmap, verbalizer, fallback, and safety layers.

---

## 8. Main technical questions and answers

### Question: What is the most important technical layer?

There is no single layer. The most critical combination is:

```text
Situation Routing + Conversation State + Response Brainmap + Controlled Verbalizer + Safety
```

---

### Question: Why is selected finding important?

Because users often speak like this:

```text
Give me a random high finding
What should I do?
```

The second question does not contain the finding name. The system must know the previously selected finding.

---

### Question: When should provider final be used?

Provider final should not be the default path. It should only be used when policy allows it and when it is safe and necessary.

For meta/style/model-status/factual-count situations, provider final should not run.

---

### Question: Is controlled verbalizer the same as provider final?

No.

Provider final:

```text
AI freely writes an answer.
```

Controlled verbalizer:

```text
AI only turns the Brainmap into natural language.
```

These two must be tracked separately in metadata.

---

### Question: What does the Brainmap protect?

The Brainmap protects:

- the meaning of the answer
- evidence requirements
- provider policy
- language decision
- fallback timing
- forbidden text
- style and length policy
- selected finding permission

---

### Question: How should tests work?

Exact-text tests should be limited because answers are expected to vary.

Correct tests:

```text
answer language == expected
provider_final_called == false
selected finding preserved
answer not identical to previous
forbidden text not visible
contains expected filename/severity/metric
```

---

## 9. Areas where we had the most problems

### 9.1 Manual Azerbaijani bias

To support Azerbaijani well, the system received many manual rules. This later created a side effect:

```text
hello → Azerbaijani answer
```

This is wrong. Language selection must be handled by current-turn language decision.

---

### 9.2 Generic fallback leakage

Some internal fallback text became visible to the user:

```text
Bu cavabı təhlükəsiz və qısa formada saxlayıram.
```

Such text must never be user-facing.

---

### 9.3 Structured route swallowed by verbalizer

In some cases, the system returned a fallback answer instead of selected-finding remediation. This was a route-order and verbalizer-boundary problem.

---

### 9.4 Meta/style questions misunderstood

Questions such as:

```text
what do you mean?
your answer is too long
why do you repeat the same answer?
```

must not fall into finding/count fallback.

---

### 9.5 Repetition

The Copilot must not repeat the same answer every time. It should feel alive and AI-like.

---

## 10. Desired current product behavior

### Scenario 1: English social

```text
User: hello
AI: Hi, I’m here. What risk should we look at?
```

---

### Scenario 2: Azerbaijani social

```text
User: salam
AI: Salam, buradayam. Hansı riskə baxaq?
```

---

### Scenario 3: Selected finding + remediation

```text
User: random high finding
AI: Shows one HIGH finding.

User: what should I do step by step?
AI: Gives remediation for that selected HIGH finding in English.
```

---

### Scenario 4: Azerbaijani selected finding + remediation

```text
User: random bir high tapıntı ver
AI: Shows one HIGH finding in Azerbaijani.

User: nə etməliyəm?
AI: Gives step-by-step remediation for that selected finding in Azerbaijani.
```

---

### Scenario 5: Style preference

```text
User: your answer is too long
AI: Acknowledges briefly and stores short preference.

Next answers:
AI: Shorter.
```

---

### Scenario 6: Model status

```text
User: is the model working?
AI: Answers from the stored provider health snapshot, without calling provider final.
```

---

## 11. Main product design principles

### 11.1 Local-only

No cloud API. No external model API. Runtime users are not given shell/browser/file tools.

---

### 11.2 Evidence-first

Finding/count/detail answers must be based on scan evidence.

---

### 11.3 No hallucination

The Copilot must not invent non-existent findings, counts, or remediation facts.

---

### 11.4 Brainmap-first

Before the final answer, there must be a response map.

---

### 11.5 Dynamic language

The response language must be selected from the current user message.

---

### 11.6 Controlled natural output

The AI should write naturally and with variation, but it must not go outside the Brainmap.

---

### 11.7 Fallback as B-plan

Prepared answers are not the main answer. They are only used during timeout/error situations.

---

### 11.8 Structured routes protected

Structured routes such as DSPM factual, remediation, scan, and artifact must not be swallowed by the verbalizer.

---

## 12. Current main next targets

### 12.1 Dynamic Language Runtime

This is the most important next stage.

Target:

```text
hello → English
salam → Azerbaijani
what should I do → English
nə etməliyəm → Azerbaijani
??? → English default in a fresh session
```

---

### 12.2 English-first stability

The product must now work smoothly in English.

Manual Azerbaijani fallbacks must move to the background.

---

### 12.3 Assistant Meta + Style Memory

These questions must work correctly:

```text
why do you repeat yourself?
your answer is too long
what do you mean?
answer shorter
that was bad English
```

---

### 12.4 Controlled Verbalizer default strategy

The verbalizer should become real product behavior:

```text
Primary path: Brainmap → verbalizer
B-plan: 3-second fallback
```

---

### 12.5 Golden multilingual tests

Real conversations must become tests:

```text
English social
Azerbaijani social
English selected finding remediation
Azerbaijani selected finding remediation
Language switching
Style feedback
Model status
Meta complaint
```

---

## 13. Risks

### Risk 1: Too many manual language rules

If we keep expanding phrase lists manually for every language, the system will become brittle again.

Correct approach:

```text
LanguageDecision + semantic signals + fallback policy
```

---

### Risk 2: AI verbalizer may invent facts

That is why the verbalizer must only turn the Brainmap into words. It must not decide facts.

---

### Risk 3: Fallback can make the user experience feel robotic

Fallback must not be the main path. The main path should be the controlled natural verbalizer.

---

### Risk 4: Structured routes can break

Routes such as remediation/count/detail must be protected.

---

### Risk 5: Exact-text tests kill variation

Tests should be based on semantics and invariants.

---

## 14. One-sentence product vision

```text
Local-only DSPM AI Copilot that understands the user’s language and intent, grounds answers in scan evidence, remembers selected findings, gives actionable remediation, and responds naturally with controlled AI — while staying safe, fast, and non-hallucinatory.
```

In Azerbaijani:

```text
Bu product scan və finding-ləri anlayan, istifadəçinin dilində danışan, seçilmiş riskləri yadda saxlayan, evidence əsasında remediation verən, canlı AI kimi cavablayan, amma təhlükəsiz və lokal işləyən DSPM Copilot-dur.
```

---

## 15. Conclusion

The goal of this project has never been to build a simple question-answer bot.

The target is a local DSPM AI Copilot that:

```text
thinks like a security analyst,
works with scan data,
keeps context,
chooses the correct language,
answers like a live AI,
and has fallback and safety systems.
```

The current most important turning point is the **language runtime and English-first stability** stage.

A lot of work has already been done for Azerbaijani. Now the system must move away from manual Azerbaijani dominance, work through universal multilingual logic, and behave reliably in English.
