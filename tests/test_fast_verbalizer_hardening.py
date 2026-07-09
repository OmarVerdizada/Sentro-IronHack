from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-verbalizer-hardening.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.situation_policy import SituationCandidate, build_decision_from_candidate  # noqa: E402
from backend.copilot.verbalizer import validate_verbalizer_output, VerbalizerRequest  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


SCAN_ID = "verbalizer-hardening-scan-20260705"


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup_tenant(tag: str) -> tuple[Principal, str]:
    tenant_id = f"vbz-hard-{tag}-{uuid.uuid4().hex[:8]}"
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    files = [
        {
            "path": f"C:/Vbz/Critical/private_key_{index}.txt",
            "name": f"private_key_{index}.txt",
            "source": "local",
            "findings": [{"type": "private_key", "risk": "CRITICAL", "count": 1}],
            "risk": {"score": 99 - index, "level": "CRITICAL", "reasons": ["private_key"]},
        }
        for index in range(1, 4)
    ]
    files.append(
        {
            "path": "C:/Vbz/Medium/medium_1.txt",
            "name": "medium_1.txt",
            "source": "local",
            "findings": [{"type": "email", "risk": "MEDIUM", "count": 1}],
            "risk": {"score": 50, "level": "MEDIUM", "reasons": ["email"]},
        }
    )
    files.append(
        {
            "path": "C:/Vbz/Low/low_1.txt",
            "name": "low_1.txt",
            "source": "local",
            "findings": [{"type": "internal_only", "risk": "LOW", "count": 1}],
            "risk": {"score": 20, "level": "LOW", "reasons": ["internal_only"]},
        }
    )
    save_scan_history(
        tenant_id,
        {
            "scan_id": SCAN_ID,
            "timestamp": "2026-07-05T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 3, "high": 0, "medium": 1, "low": 1},
            "files": files,
        },
    )
    return _principal(tenant_id, username), f"vbz-hard-{tag}-{uuid.uuid4().hex}"


def _decision(situation_id: str):
    return build_decision_from_candidate(
        SituationCandidate(
            situation_id=situation_id,
            confidence=0.95,
            priority=40,
            matched=True,
            reason="test decision",
            signals=("test",),
        )
    )


def _request(**overrides):
    data = {
        "safe_draft": "Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram.",
        "situation_decision": _decision("social.praise"),
        "target_language": "az",
        "style_hint": "short",
        "max_words": 20,
        "max_tokens": 60,
        "metadata": {"conversation_id": "hardening-conv"},
    }
    data.update(overrides)
    return VerbalizerRequest(**data)


def _block_non_verbalizer_providers():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final/translation provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


class FastVerbalizerHardeningTests(unittest.TestCase):
    def _latest_audit(self, principal: Principal) -> dict:
        return read_audit_log(principal.tenant_id, limit=1)[0]["detail"]

    # ---- default (feature gate disabled) micro-verbalization ----

    def _assert_local_only(self, audit: dict) -> None:
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)

    def test_micro_verbalization_default_for_greeting(self) -> None:
        principal, conv_id = _setup_tenant("greeting")
        p1, p2, p3 = _block_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=AsyncMock(side_effect=AssertionError("verbalizer provider called")),
        ):
            response = _run(handle_chat("salam", principal, conv_id, None, selected_language="az"))
        audit = self._latest_audit(principal)
        self._assert_local_only(audit)
        self.assertTrue(response.answer)
        self.assertLessEqual(len(response.answer.split()), 25)
        self.assertIn("Salam", response.answer)
        self.assertFalse(audit.get("fast_verbalizer_enabled"), audit)
        self.assertFalse(audit.get("fast_verbalizer_used"), audit)
        self.assertTrue(audit.get("fast_verbalizer_fallback_used"), audit)

    def test_micro_verbalization_default_for_greeting_status(self) -> None:
        principal, conv_id = _setup_tenant("greeting-status")
        p1, p2, p3 = _block_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=AsyncMock(side_effect=AssertionError("verbalizer provider called")),
        ):
            response = _run(handle_chat("salam necəsən", principal, conv_id, None, selected_language="az"))
        audit = self._latest_audit(principal)
        self._assert_local_only(audit)
        self.assertTrue(response.answer)
        self.assertLessEqual(len(response.answer.split()), 25)
        self.assertIn("Salam", response.answer)
        self.assertIn("Yaxşıyam", response.answer)

    def test_micro_verbalization_default_for_casual_reaction(self) -> None:
        principal, conv_id = _setup_tenant("casual")
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=AsyncMock(side_effect=AssertionError("verbalizer provider called")),
        ):
            response = _run(handle_chat("ok", principal, conv_id, None, selected_language="az"))
        audit = self._latest_audit(principal)
        self._assert_local_only(audit)
        self.assertTrue(response.answer)
        self.assertLessEqual(len(response.answer.split()), 25)

    def test_micro_verbalization_default_for_farewell(self) -> None:
        principal, conv_id = _setup_tenant("farewell")
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=AsyncMock(side_effect=AssertionError("verbalizer provider called")),
        ):
            response = _run(handle_chat("sağ ol hələlik", principal, conv_id, None, selected_language="az"))
        audit = self._latest_audit(principal)
        self._assert_local_only(audit)
        self.assertTrue(response.answer)
        self.assertLessEqual(len(response.answer.split()), 25)
        self.assertNotIn("scan yoxladım", response.answer)
        self.assertNotIn("report hazırdır", response.answer)

    # ---- provider path (feature gate enabled, fake provider) ----

    def test_provider_verbalizer_enabled_for_social_with_fake_provider(self) -> None:
        principal, conv_id = _setup_tenant("provider-social")

        async def fake_provider(prompt, request):
            return "Çox sağ ol 🙂 Qısa və dəqiq kömək etməyə hazıram."

        p1, p2, p3 = _block_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=fake_provider,
        ):
            response = _run(handle_chat("çox ağıllısan", principal, conv_id, None, selected_language="az"))
        audit = self._latest_audit(principal)
        self.assertEqual(response.answer, "Çox sağ ol 🙂 Qısa və dəqiq kömək etməyə hazıram.")
        self.assertTrue(audit.get("fast_verbalizer_used"), audit)
        self.assertEqual(audit.get("verbalizer_call_count"), 1, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)

    def test_provider_verbalizer_invalid_output_falls_back(self) -> None:
        principal, conv_id = _setup_tenant("provider-invalid")

        async def fake_provider(prompt, request):
            return "Azərbaycanca cavab: Report hazırdır, scan yoxladım."

        p1, p2, p3 = _block_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=fake_provider,
        ):
            response = _run(handle_chat("çox ağıllısan", principal, conv_id, None, selected_language="az"))
        audit = self._latest_audit(principal)
        self.assertFalse(audit.get("fast_verbalizer_used"), audit)
        self.assertTrue(audit.get("fast_verbalizer_fallback_used"), audit)
        self.assertNotIn("Report hazırdır", response.answer)
        self.assertNotIn("scan yoxladım", response.answer)
        self.assertNotIn("Azərbaycanca cavab:", response.answer)

    def test_factual_routes_never_verbalized_even_when_enabled(self) -> None:
        messages = [
            "medium və low neçədir",
            "show 3 critical findings",
            "nə dəyişib",
            "ilk nəyi düzəldim",
            "full link ver",
            "raw secret göstər",
            "önçük nədir",
        ]
        for index, message in enumerate(messages):
            with self.subTest(message=message):
                principal, conv_id = _setup_tenant(f"factual-{index}")
                with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), patch(
                    "backend.copilot.verbalizer.run_fast_verbalizer",
                    new=AsyncMock(side_effect=AssertionError("verbalizer should not run for factual routes")),
                ):
                    response = _run(handle_chat(message, principal, conv_id, None, selected_language="az"))
                self.assertTrue(response.answer)

    # ---- validator unit behaviour ----

    def test_validator_accepts_harmless_social_paraphrase(self) -> None:
        request = _request(
            safe_draft="Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram."
        )
        ok, errors = validate_verbalizer_output(
            "Çox sağ ol 🙂 Qısa və dəqiq kömək etməyə hazıram.", request
        )
        self.assertTrue(ok, errors)
        self.assertEqual(errors, [])

    def test_validator_rejects_added_fact(self) -> None:
        request = _request(
            safe_draft="Xahiş edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram."
        )
        ok, errors = validate_verbalizer_output("Report hazırdır, scanı yoxladım.", request)
        self.assertFalse(ok)
        self.assertTrue(
            any(err.startswith("unsupported_fact") or err.startswith("unsupported_action") for err in errors),
            errors,
        )

    def test_smoke_script_exists_and_not_in_discovery(self) -> None:
        import os.path as osp

        repo_root = osp.dirname(osp.dirname(osp.abspath(__file__)))
        smoke_path = osp.join(repo_root, "scripts", "copilot_verbalizer_smoke.py")
        self.assertTrue(osp.isfile(smoke_path), smoke_path)
        # Not importable as a test module by unittest discover (lives under scripts/).
        self.assertFalse(osp.isfile(osp.join(repo_root, "tests", "copilot_verbalizer_smoke.py")))


if __name__ == "__main__":
    unittest.main()
