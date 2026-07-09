from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-ai-layer-contract.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot import ai_layers  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402


FORBIDDEN_FALLBACK = "Bu cavabi tehlukesiz ve qisa formada saxlayiram"
FORBIDDEN_FALLBACK_AZ = "Bu cavabı təhlükəsiz və qısa formada saxlayıram"


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str) -> Principal:
    return Principal(subject=f"{tenant_id}-viewer", role="viewer", tenant_id=tenant_id)


def _setup_scan(tenant_id: str) -> None:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(f"{tenant_id}-viewer", hash_password("Password123"), "viewer", tenant_id, f"{tenant_id}-viewer")
    except Exception:
        pass
    files = [
        {
            "path": "C:/DSPM/meeting_notes_board_005.pdf",
            "name": "meeting_notes_board_005.pdf",
            "source": "local",
            "findings": [
                {"type": "confidential_keyword", "risk": "MEDIUM", "description": "confidential marker", "count": 1},
                {"type": "email", "risk": "MEDIUM", "description": "email address", "count": 1},
            ],
            "risk": {"score": 65.0, "level": "MEDIUM", "reasons": ["confidential_keyword", "email"]},
        },
        {
            "path": "C:/DSPM/meeting_notes_m&a_005.docx",
            "name": "meeting_notes_m&a_005.docx",
            "source": "local",
            "findings": [
                {"type": "credit_card", "risk": "HIGH", "description": "payment card", "count": 1},
                {"type": "email", "risk": "HIGH", "description": "email address", "count": 1},
            ],
            "risk": {"score": 80.0, "level": "HIGH", "reasons": ["credit_card", "email"]},
        },
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": "20260701113330476340",
            "timestamp": "2026-07-01T11:33:30+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 0, "high": 1, "medium": 1, "low": 0},
            "files": files,
        },
    )


class AILayerArchitectureContractTests(unittest.TestCase):
    def _chat(self, principal: Principal, conv_id: str, message: str):
        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value="Salam, buradayam. Hansı riskə baxaq?")):
            return _run(handle_chat(message, principal, conv_id, None, selected_language="az"))

    def _assert_no_internal_fallback(self, response):
        answer = response.answer or ""
        self.assertNotIn(FORBIDDEN_FALLBACK, answer)
        self.assertNotIn(FORBIDDEN_FALLBACK_AZ, answer)

    def test_layer_metadata_transitions_across_contextual_conversation(self):
        tenant_id = f"ai-layer-{uuid.uuid4().hex[:8]}"
        conv_id = f"{tenant_id}-conversation"
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)

        greeting = self._chat(principal, conv_id, "salam")
        self.assertEqual((greeting.metadata or {}).get("brainmap_used"), True, greeting.metadata)
        self.assertEqual((greeting.metadata or {}).get("active_layer"), ai_layers.AILayer.CONTROLLED_VERBALIZER.value, greeting.metadata)

        selected = self._chat(principal, conv_id, "medium bir risk haqqında məlumat ver")
        self.assertIn("meeting_notes_board_005.pdf", selected.answer or "")
        self.assertEqual((selected.metadata or {}).get("brainmap_used"), True, selected.metadata)
        self.assertIn((selected.metadata or {}).get("active_layer"), {ai_layers.AILayer.EVIDENCE_RAG.value, ai_layers.AILayer.TASK_WORKFLOW.value}, selected.metadata)
        self.assertEqual((selected.metadata or {}).get("should_use_deterministic_renderer"), True, selected.metadata)

        remediation = self._chat(principal, conv_id, "nə etməliyəm step by step başa sal")
        remediation_meta = remediation.metadata or {}
        self.assertIn("meeting_notes_board_005.pdf", remediation.answer or "")
        self.assertIn("MEDIUM", remediation.answer or "")
        self.assertEqual(remediation_meta.get("active_layer"), ai_layers.AILayer.TASK_WORKFLOW.value, remediation_meta)
        self.assertIn(ai_layers.AILayer.CONVERSATION_STATE.value, remediation_meta.get("source_layers") or [], remediation_meta)
        self.assertIn(ai_layers.AILayer.EVIDENCE_RAG.value, remediation_meta.get("source_layers") or [], remediation_meta)
        self.assertEqual(remediation_meta.get("next_layer"), ai_layers.AILayer.POLISH_VALIDATION.value, remediation_meta)
        self.assertIn("CONTROLLED_VERBALIZER_PROVIDER_FINAL", remediation_meta.get("blocked_layers") or [], remediation_meta)
        self.assertEqual(remediation_meta.get("provider_denied_reason"), "structured_evidence_route", remediation_meta)
        self.assertEqual(remediation_meta.get("verbalizer_denied_reason"), "evidence_required", remediation_meta)
        self.assertEqual(remediation_meta.get("policy_source_layer"), ai_layers.AILayer.SAFETY_POLICY.value, remediation_meta)
        self.assertEqual(remediation_meta.get("controlled_verbalizer_called"), False, remediation_meta)
        self.assertEqual(remediation_meta.get("provider_final_called"), False, remediation_meta)
        self.assertEqual(remediation_meta.get("brainmap_evidence_required"), True, remediation_meta)
        self.assertEqual(remediation_meta.get("brainmap_selected_finding_allowed"), True, remediation_meta)
        self._assert_no_internal_fallback(remediation)

        style = self._chat(principal, conv_id, "çox uzun yazırsan")
        style_meta = style.metadata or {}
        self.assertEqual(style_meta.get("brainmap_situation_family"), "ASSISTANT_BEHAVIOR_META", style_meta)
        self.assertEqual(style_meta.get("active_layer"), ai_layers.AILayer.MEMORY_PREFERENCE.value, style_meta)
        self.assertEqual(style_meta.get("state_write"), "preferred_verbosity", style_meta)
        self.assertEqual(style_meta.get("provider_denied_reason"), "assistant_meta_no_provider", style_meta)

        short_contextual = self._chat(principal, conv_id, "nə?")
        short_meta = short_contextual.metadata or {}
        self.assertEqual(short_meta.get("brainmap_used"), True, short_meta)
        self.assertIn(short_meta.get("importance"), {"contextual_high", "high"}, short_meta)
        self.assertNotEqual(short_meta.get("active_layer"), None, short_meta)
        self._assert_no_internal_fallback(short_contextual)

        model_status = self._chat(principal, conv_id, "model işləyir?")
        model_meta = model_status.metadata or {}
        self.assertEqual(model_status.task_type, "model_status")
        self.assertEqual(model_meta.get("provider_final_called"), False, model_meta)
        self.assertEqual(model_meta.get("provider_denied_reason"), "model_status_route", model_meta)
        self.assertEqual(model_meta.get("active_layer"), ai_layers.AILayer.FALLBACK.value, model_meta)

        later_remediation = self._chat(principal, conv_id, "what should I do")
        later_meta = later_remediation.metadata or {}
        self.assertIn("meeting_notes_board_005.pdf", later_remediation.answer or "")
        self.assertEqual(later_meta.get("active_layer"), ai_layers.AILayer.TASK_WORKFLOW.value, later_meta)
        self.assertEqual(later_meta.get("controlled_verbalizer_called"), False, later_meta)
        self.assertEqual(later_meta.get("provider_final_called"), False, later_meta)
        self._assert_no_internal_fallback(later_remediation)


if __name__ == "__main__":
    unittest.main()
