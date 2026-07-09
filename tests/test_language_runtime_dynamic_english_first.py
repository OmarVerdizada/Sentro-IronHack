"""Dynamic, English-first language runtime tests.

These assert semantic language behavior (which language the runtime chooses and
that English routes do not leak Azerbaijani), not exact canned wording.
"""
from __future__ import annotations

import unittest

from backend.copilot import language_service, response_brainmap
from backend.copilot.controlled_verbalizer import build_verbalizer_prompt, render_brainmap_fallback_variant
from backend.copilot.language_runtime import LanguageDecision, decide_language


def _resp(message: str, **session) -> LanguageDecision:
    return decide_language(message, session_state=session or {})


class FreshSessionEnglishFirst(unittest.TestCase):
    def test_hello_is_english(self):
        self.assertEqual(_resp("hello").response_language, "en")

    def test_english_social_inputs_are_english(self):
        for message in ("hi", "hey", "how are you?", "what can you do?", "thanks", "you are great"):
            self.assertEqual(_resp(message).response_language, "en", message)

    def test_unknown_fresh_session_defaults_to_english(self):
        decision = _resp("???")
        self.assertEqual(decision.response_language, "en")
        self.assertEqual(decision.source, "default_english")

    def test_model_status_and_meta_english(self):
        for message in (
            "is the model working?",
            "model status",
            "why do you repeat the same answer?",
            "answer shorter",
            "that was bad English",
        ):
            self.assertEqual(_resp(message).response_language, "en", message)

    def test_english_dspm_and_remediation_english(self):
        for message in (
            "random high finding",
            "tell me about one medium risk",
            "what should I do step by step?",
            "how do I fix it?",
        ):
            self.assertEqual(_resp(message).response_language, "en", message)


class AzerbaijaniStillSupported(unittest.TestCase):
    def test_azerbaijani_social_inputs_are_azerbaijani(self):
        for message in ("salam", "necəsən", "nə edə bilirsən?", "sağ ol", "zorsan"):
            self.assertEqual(_resp(message).response_language, "az", message)


class CurrentTurnBeatsPrevious(unittest.TestCase):
    def test_azerbaijani_then_english_switches_to_english(self):
        decision = decide_language("what can you do?", session_state={"last_answer_language": "az"})
        self.assertEqual(decision.response_language, "en")
        self.assertEqual(decision.source, "current_turn")

    def test_english_then_azerbaijani_switches_to_azerbaijani(self):
        decision = decide_language("nə edə bilirsən?", session_state={"last_answer_language": "en"})
        self.assertEqual(decision.response_language, "az")
        self.assertEqual(decision.source, "current_turn")


class AmbiguousInheritsPrevious(unittest.TestCase):
    def test_ambiguous_after_english_stays_english(self):
        decision = decide_language("what?", session_state={"last_answer_language": "en"})
        self.assertEqual(decision.response_language, "en")

    def test_ambiguous_after_azerbaijani_stays_azerbaijani(self):
        decision = decide_language("???", session_state={"last_answer_language": "az"})
        self.assertEqual(decision.response_language, "az")
        self.assertTrue(decision.inherit_from_previous)

    def test_clear_current_language_beats_inherited(self):
        # "nə?" is clearly Azerbaijani and must not be treated as ambiguous.
        decision = decide_language("nə?", session_state={"last_answer_language": "en"})
        self.assertEqual(decision.response_language, "az")


class SelectorAndExplicitOverride(unittest.TestCase):
    def test_legacy_live_selector_does_not_override_clear_current_language(self):
        decision = decide_language("hello", selected_language="ru", session_state={})
        self.assertEqual(decision.response_language, "en")
        self.assertEqual(decision.source, "current_turn")

    def test_explicit_live_selector_applies_to_ambiguous_input(self):
        decision = decide_language(
            "ok",
            selected_language="ru",
            selected_language_source="explicit_user_selection",
            session_state={},
        )
        self.assertEqual(decision.response_language, "ru")
        self.assertEqual(decision.source, "ui_selector_explicit")

    def test_persisted_session_selector_only_survives_when_explicit(self):
        decision = decide_language(
            "ok",
            session_state={"selected_language": "ru", "selected_language_source": "explicit_user_selection"},
        )
        self.assertEqual(decision.response_language, "ru")
        self.assertEqual(decision.source, "session_explicit_selector")

    def test_explicit_in_message_switch_overrides_detection(self):
        decision = decide_language("please answer in english", session_state={"last_answer_language": "az"})
        self.assertEqual(decision.response_language, "en")
        self.assertTrue(decision.explicit_user_override)

    def test_azerbaijani_capability_question_is_not_a_switch(self):
        # A question about the capability should be answered in English, not forced to Azerbaijani.
        self.assertEqual(decide_language("can you speak azerbaijani?").response_language, "en")


class BrainmapLanguageMetadata(unittest.TestCase):
    def test_brainmap_language_matches_response_language(self):
        for language in ("en", "az", "ru"):
            brainmap = response_brainmap.build_response_brainmap(
                message="hello",
                language=language,
                language_source="current_turn",
                language_confidence=0.99,
            )
            meta = response_brainmap.brainmap_to_metadata(brainmap)
            self.assertEqual(meta["brainmap_language"], language)
            self.assertEqual(meta["brainmap_response_language"], language)
            self.assertEqual(meta["brainmap_language_source"], "current_turn")
            self.assertAlmostEqual(meta["brainmap_language_confidence"], 0.99, places=2)


class VerbalizerUsesDetectedLanguage(unittest.TestCase):
    def _brainmap(self, language: str):
        return response_brainmap.build_response_brainmap(
            message="hello",
            language=language,
            route_id="social_greeting",
            task_type="greeting",
            intent="small_talk",
        )

    def test_english_prompt_has_english_rules(self):
        prompt = build_verbalizer_prompt(self._brainmap("en"))
        self.assertIn("language: en", prompt.safe_prompt)
        self.assertIn("Write clean natural English.", prompt.safe_prompt)
        self.assertIn("Do not answer in Azerbaijani.", prompt.safe_prompt)

    def test_azerbaijani_prompt_has_azerbaijani_rules(self):
        prompt = build_verbalizer_prompt(self._brainmap("az"))
        self.assertIn("language: az", prompt.safe_prompt)
        self.assertIn("Write clean natural Azerbaijani.", prompt.safe_prompt)

    def test_english_social_fallback_has_no_azerbaijani_canned_fragments(self):
        brainmap = self._brainmap("en")
        result = render_brainmap_fallback_variant(brainmap, conversation_state={}, reason="timeout")
        self.assertFalse(
            language_service.english_leakage_violations(result.text),
            result.text,
        )
        # And it is not the Azerbaijani greeting.
        self.assertNotIn("Salam", result.text)


class EnglishRouteBlocksAzerbaijaniLeakage(unittest.TestCase):
    def test_enforce_language_replaces_azerbaijani_leak_in_english(self):
        leaked = "Salam, buradayam. Hansı riskə baxaq?"
        enforced = language_service.enforce_language(leaked, "en")
        self.assertFalse(language_service.english_leakage_violations(enforced), enforced)

    def test_clean_english_answer_is_preserved(self):
        clean = "According to the latest scan, there are 3 high findings."
        self.assertEqual(language_service.enforce_language(clean, "en"), clean)

    def test_azerbaijani_answer_is_not_flagged_as_leak_on_az_route(self):
        native = "Son skana görə 3 ədəd yüksək tapıntı var."
        # On the Azerbaijani route this is valid and must survive.
        self.assertIn("tapıntı", language_service.enforce_language(native, "az"))


if __name__ == "__main__":
    unittest.main()
