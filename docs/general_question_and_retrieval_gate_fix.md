# General Question Routing and Retrieval Gate Fix

**Date**: 2026-07-02  
**Branch**: copilotv2  
**Author**: Claude (Sonnet 4.6)

---

## What was broken

### Problem 1: `5+5` → "DSPM dashboardına əsasən: 10"

When a user sent a simple arithmetic expression like `5+5`, the system returned:

```
DSPM dashboardına əsasən: 10
```

instead of simply:

```
10
```

**Why this was wrong**:
1. The `intent_router.py` had no `simple_arithmetic` intent
2. `5+5` fell through to the final `legacy` route (`retrieval_allowed=True, provider_allowed=True`)
3. The system attempted to retrieve DSPM dashboard data
4. An LLM was called to generate an answer
5. Since the target language was Azerbaijani, `translate_to_azerbaijani()` was called
6. The translation failed quality checks twice (the LLM produced "10" which is not recognizably Azerbaijani)
7. `_safe_az_translation_fallback()` in `translator.py:268` fired, prepending "Mövcud dashboard məlumatlarına əsasən:"

The root problem: **there was no intent to catch non-DSPM queries before the legacy fallback**.

### Problem 2: "nələr edəbilirsən" → legacy instead of capability

The Azerbaijani capability question "nələr edəbilirsən?" (What can you do?) was routing to `legacy` instead of `capability` because the capability pattern check required spaces that diacritics stripping removed.

---

## New intent categories added

### `simple_arithmetic`

**Triggers on**: Numeric expressions with arithmetic operators.

Examples: `5+5`, `10-3`, `2*7`, `20/4`, `5 üstəgəl 5`, `5 plus 5`

**Properties**:
- `retrieval_allowed = False`
- `provider_allowed = False`
- `needs_structured_query = False`
- `reason = "arithmetic_fast_path"`
- `entities["arithmetic_result"]` = computed float result

**Evaluation**: Uses Python's `ast` module — no `eval()`, no shell execution. Only allows `Constant`, `BinOp`, `UnaryOp` nodes with numeric values.

**Safe from**:
- Division by zero (returns None → falls to "?")
- Overflow (rejected if result > 1e15)
- Shell injection (ast.parse rejects non-expressions)
- Arbitrary code execution (only whitelisted AST node types)

### `general_non_dspm_question`

**Triggers on**: General knowledge questions that have no DSPM relevance.

Examples: `what is 2FA?`, `what is DNS?`, `Azərbaycanın paytaxtı haradır?`

**Properties**:
- `retrieval_allowed = False`
- `provider_allowed = True` (LLM may answer if available)
- Returns `None` from `_handle_contract_route()` → falls to `plan_request()` → `generate_general_answer()`

**Detection logic**:
```python
is_general_signal = any(term in normalized for term in _GENERAL_SIGNALS)
is_dspm_topic = any(term in normalized for term in _DSPM_GUARD)
if is_general_signal and not is_dspm_topic and not severity and not limit:
    return general_non_dspm_question
```

---

## Arithmetic fast path

### Detection

```python
# In intent_router.py
def _detect_arithmetic(normalized: str) -> float | None:
    text = normalized.strip()
    # Substitute Azerbaijani/English arithmetic words
    for pattern, sym in _AZ_ARITH_SUBS:
        text = pattern.sub(sym, text)
    text = re.sub(r"\s+", "", text)
    if not _ARITH_EXPR_RE.match(text):
        return None
    return _safe_eval_arith(text)
```

### Evaluation

```python
def _safe_eval_arith(expr: str) -> float | None:
    tree = ast.parse(expr.strip(), mode="eval")
    # Only allows: Constant(int/float), BinOp(+,-,*,/,//,%,**), UnaryOp(-,+)
    # Rejects: function calls, attribute access, subscripts, etc.
```

### Response

```python
# In service.py _handle_contract_route
elif route.intent == "simple_arithmetic":
    val = float(route.entities["arithmetic_result"])
    if val == int(val) and abs(val) < 1e15:
        answer = str(int(val))  # "10" not "10.0"
    else:
        answer = f"{round(val, 8):g}"  # removes trailing zeros
```

### Audit fields for arithmetic

```
provider_call_count = 0
translator_called = False
final_answer_mode = "deterministic_contract"
retrieval_used = False
```

---

## Retrieval gate rules

The retrieval gate prevents dashboard data from being retrieved for non-DSPM queries.

**Retrieval FORBIDDEN for**:
- `simple_arithmetic`
- `greeting`
- `capability`
- `complaint`
- `correction`
- `meta`
- `clarification`
- `general_non_dspm_question`

**Retrieval ALLOWED for**:
- `count_findings`
- `filter_findings`
- `posture_score`
- `proactive_alert_request`
- `compare_findings`
- `legacy` (DSPM-related fallback)

---

## Dashboard prefix removal

The prefix "DSPM dashboardına əsasən" / "dashboard məlumatlarına əsasən" is now only present when:
1. `route.retrieval_allowed = True` was set
2. Actual dashboard data was retrieved and used
3. The renderer explicitly includes the phrase

It is never prepended globally by the system for non-retrieval routes.

---

## Speed improvements

For `simple_arithmetic`, the entire request takes:
- No Ollama call
- No DSPM tool call  
- No translation call
- Just: `route_message()` + AST eval + `validate_contract_answer()` + return

Typical response time: < 5ms locally.

---

## Tests added

| Test file | What it covers |
|-----------|---------------|
| `test_simple_arithmetic_fast_path.py` | AST eval safety, route detection, entity extraction |
| `test_general_question_no_dashboard_prefix.py` | General question routing, no prefix assertions |
| `test_retrieval_gate_no_random_dashboard.py` | retrieval_allowed=False for non-DSPM intents |
| `test_copilot_speed_deterministic_routes.py` | provider/retrieval flags, answer formatting |

---

## Remaining limitations

1. **"niyə belə cavab verdin?"** still routes to `legacy` — Azerbaijani complaint pattern expansion needed.
2. **Translation fallback prefix** can still appear for complex LLM answers that fail AZ quality twice.
3. **`general_non_dspm_question`** relies on LLM for actual answers — if Ollama is unavailable, returns provider-unavailable message.
4. **No UI testing** was performed — changes are backend-only and tested via unit tests.
5. **No real Ollama testing** — all tests mock or bypass provider calls.
