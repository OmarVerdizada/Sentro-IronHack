from __future__ import annotations

import os
import tempfile
import time
import unittest

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-artifact-dl.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.artifacts import create_report_artifact  # noqa: E402
from backend.security import (  # noqa: E402
    Principal,
    create_artifact_download_token,
    create_token,
    hash_password,
    verify_artifact_download_token,
)
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402


class ArtifactSignedDownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.tenant_id = "artifact-dl-tenant"
        cls.username = "artifact-dl-user"
        try:
            create_tenant(cls.tenant_id, cls.tenant_id)
        except Exception:
            pass
        try:
            create_user(cls.username, hash_password("Password123"), "viewer", cls.tenant_id, cls.username)
        except Exception:
            pass
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}
        cls.principal = Principal(cls.username, "viewer", cls.tenant_id)
        save_scan_history(
            cls.tenant_id,
            {
                "scan_id": "artifact-dl-scan",
                "timestamp": "2026-01-01T00:00:00Z",
                "source": "unit-test",
                "summary": {"total_files": 1, "critical": 0, "high": 1, "medium": 0, "low": 0},
                "findings": [],
            },
        )
        cls.artifact = create_report_artifact(cls.principal, {}, "artifact-dl-scan")

    def test_endpoint_requires_jwt_without_token(self):
        resp = self.client.get(f"/api/v1/copilot/artifacts/{self.artifact['artifact_id']}")
        self.assertEqual(resp.status_code, 401)

    def test_jwt_still_works_without_dl_token(self):
        resp = self.client.get(
            f"/api/v1/copilot/artifacts/{self.artifact['artifact_id']}", headers=self.headers
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["content-type"], "application/pdf")

    def test_valid_dl_token_allows_direct_download(self):
        token = create_artifact_download_token(
            self.artifact["artifact_id"], self.tenant_id, self.username, "viewer"
        )
        resp = self.client.get(
            f"/api/v1/copilot/artifacts/{self.artifact['artifact_id']}?dl_token={token}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["content-type"], "application/pdf")

    def test_expired_dl_token_is_rejected(self):
        token = create_artifact_download_token(
            self.artifact["artifact_id"], self.tenant_id, self.username, "viewer", ttl_seconds=-10
        )
        resp = self.client.get(
            f"/api/v1/copilot/artifacts/{self.artifact['artifact_id']}?dl_token={token}"
        )
        self.assertEqual(resp.status_code, 401)

    def test_dl_token_for_one_artifact_cannot_download_another(self):
        other = create_report_artifact(self.principal, {}, "artifact-dl-scan")
        token = create_artifact_download_token(
            self.artifact["artifact_id"], self.tenant_id, self.username, "viewer"
        )
        resp = self.client.get(f"/api/v1/copilot/artifacts/{other['artifact_id']}?dl_token={token}")
        self.assertEqual(resp.status_code, 401)

    def test_malformed_dl_token_is_rejected(self):
        resp = self.client.get(
            f"/api/v1/copilot/artifacts/{self.artifact['artifact_id']}?dl_token=not-a-real-token"
        )
        self.assertEqual(resp.status_code, 401)

        self.assertIsNone(
            verify_artifact_download_token("not-a-real-token", self.artifact["artifact_id"])
        )
        self.assertIsNone(verify_artifact_download_token("", self.artifact["artifact_id"]))

    def test_pdf_response_includes_signed_download_link(self):
        self.assertIn("dl_token=", self.artifact["download_url"])
        self.assertIn(f"/api/v1/copilot/artifacts/{self.artifact['artifact_id']}", self.artifact["download_url"])

    def test_dl_token_grants_no_secret_or_jwt_material(self):
        token = create_artifact_download_token(
            self.artifact["artifact_id"], self.tenant_id, self.username, "viewer"
        )
        from backend.security import SECRET_KEY

        self.assertNotIn(SECRET_KEY, token)
        # dl_token is intentionally opaque and shorter-lived than a session JWT.
        real_jwt = create_token(self.username, "viewer", self.tenant_id)
        self.assertNotEqual(token, real_jwt)

    def test_dl_token_from_other_tenant_cannot_be_forged_by_reuse(self):
        # A token minted for a different artifact_id (even same tenant/user) is rejected.
        token = create_artifact_download_token("0" * 32, self.tenant_id, self.username, "viewer")
        resp = self.client.get(f"/api/v1/copilot/artifacts/{self.artifact['artifact_id']}?dl_token={token}")
        self.assertEqual(resp.status_code, 401)


if __name__ == "__main__":
    unittest.main()
