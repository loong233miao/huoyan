import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


class FrontendRoutesTest(unittest.TestCase):
    def test_intro_and_page_metadata_describe_financial_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with TestClient(create_app(root / "reports.db", catalog_path=root / "catalog.db")) as client:
                response = client.get("/?intro=1")
                self.assertEqual(response.status_code, 200)
                self.assertIn("<title>火眼 HUOYAN — 财报经营诊断与核查</title>", response.text)
                self.assertIn('name="description" content="火眼：上传上市公司财报', response.text)
                self.assertIn("上市公司财报 · 经营研读", response.text)
                self.assertIn("财报研读工具", response.text)
                self.assertIn("财报写了什么，<br>数字说了什么。", response.text)
                self.assertIn("上传一份上市公司财报，火眼逐项复算收入、利润与现金，把每一条判断钉在原文页码上。", response.text)

    def test_browser_routes_fallback_but_resources_do_not(self):
        with tempfile.TemporaryDirectory() as directory:
            with TestClient(create_app(Path(directory) / "reports.db")) as client:
                for path in ["/", "/library", "/compare", "/tracking", "/statistics", "/reports/demo", "/rules", "/status"]:
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200, path)
                    self.assertIn('<body class="research-mode">', response.text, path)
                    self.assertIn('<main id="main-content"', response.text)
                    self.assertEqual(response.headers['cache-control'], 'no-cache')
                for path in ["/api/not-a-route", "/api", "/static/missing.js", "/missing.css"]:
                    self.assertEqual(client.get(path).status_code, 404, path)


if __name__ == "__main__":
    unittest.main()
