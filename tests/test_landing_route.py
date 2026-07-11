import unittest

from fastapi.testclient import TestClient

from backend.app import LANDING_DIST, app


class LandingRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_root_serves_built_sentro_landing(self):
        self.assertTrue((LANDING_DIST / "index.html").is_file())

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("SENTRO", response.text)
        self.assertIn("Data Security Posture Management", response.text)

    def test_dashboard_remains_separate_from_landing(self):
        response = self.client.get("/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertIn("SENTRO Copilot", response.text)
        self.assertIn("inventory-workspace", response.text)


if __name__ == "__main__":
    unittest.main()
