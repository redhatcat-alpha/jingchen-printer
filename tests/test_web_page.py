# -*- coding: utf-8 -*-
"""Optional headless-browser smoke test for web/printer.html.

Skipped automatically when Playwright or a Chrome/Chromium binary is unavailable.
Run:  pip install playwright  &&  python -m unittest tests.test_web_page -v
"""
import functools
import http.server
import socketserver
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover - optional dependency
    sync_playwright = None


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args, **kwargs):
        pass


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class TestWebPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(QuietHandler, directory=str(WEB))
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(channel="chrome", headless=True)
        except Exception as exc:  # pragma: no cover
            cls.pw.stop()
            cls.httpd.shutdown()
            raise unittest.SkipTest(f"chrome not available: {exc}")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
        finally:
            cls.pw.stop()
            cls.httpd.shutdown()

    def _page(self):
        page = self.browser.new_page(viewport={"width": 1500, "height": 1300})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{self.port}/printer.html", wait_until="load")
        page.wait_for_timeout(600)
        return page, errors

    def test_page_renders_and_protocol_helpers(self):
        page, errors = self._page()
        self.assertEqual(errors, [])
        self.assertEqual(page.evaluate("typeof window.NB"), "object")
        stats = page.evaluate(
            """() => {
                const c = document.getElementById('preview');
                const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
                let black = 0;
                for (let i = 0; i < d.length; i += 4) if (d[i] < 128) black++;
                return { w: c.width, h: c.height, black };
            }"""
        )
        self.assertGreater(stats["black"], 1000)
        hexed = page.evaluate(
            """() => {
                const N = window.NB;
                return {
                    connect: Array.from(N.connectFrame()).map(b => b.toString(16).padStart(2, '0')).join(''),
                    crc: N.zlibCrc32(new TextEncoder().encode('123456789')),
                };
            }"""
        )
        self.assertEqual(hexed["connect"], "035555c10101c1aaaa")
        self.assertEqual(hexed["crc"], 3421780262)
        page.close()

    def test_add_element_and_autofit(self):
        page, errors = self._page()
        before = page.evaluate("window.NB.S.elements.length")
        page.click('[data-add="text"]')
        self.assertEqual(page.evaluate("window.NB.S.elements.length"), before + 1)
        res = page.evaluate(
            """() => {
                const N = window.NB;
                N.S.dpi = 300; N.S.headPx = 144;
                document.getElementById('dpi').value = '300';
                document.getElementById('headPx').value = '144';
                document.getElementById('labelW').value = '40'; N.S.labelW = 40;
                document.getElementById('labelH').value = '30'; N.S.labelH = 30;
                N.autoFitLabel(); N.redraw();
                const c = document.getElementById('preview');
                return { labelW: N.S.labelW, w: c.width, h: c.height };
            }"""
        )
        self.assertLessEqual(res["labelW"], 12.2)
        self.assertEqual(res["w"], 144)
        self.assertEqual(res["h"], 354)
        self.assertEqual(errors, [])
        page.close()

    def test_fonts_and_batch_helpers(self):
        page, errors = self._page()
        page.evaluate("() => { const N = window.NB; N.S.selectedId = N.S.elements[0].id; N.renderProps(); }")
        self.assertGreaterEqual(page.locator('#props select[data-field="fontFamily"]').count(), 1)
        page.locator('#props select[data-field="fontFamily"]').first.select_option(label="宋体")
        self.assertIn("SimSun", page.evaluate("window.NB.S.elements[0].fontFamily"))
        page.fill("#batchData", "商品A,6901234567892,12.50\n商品B,6901234567893,18.00")
        res = page.evaluate(
            """() => {
                const N = window.NB, recs = N.parseBatch();
                return { n: recs.length, v: N.applyVars('{{index}}|{{1}}|{{2}}', recs[1]) };
            }"""
        )
        self.assertEqual(res["n"], 2)
        self.assertEqual(res["v"], "2|商品B|6901234567893")
        self.assertTrue(page.locator("#btnBatchPrint").is_disabled())  # not connected yet
        self.assertEqual(errors, [])
        page.close()

    def test_multi_label_designer(self):
        page, errors = self._page()
        page.click("#btnAddLabel")
        self.assertEqual(page.evaluate("window.NB.S.labels.length"), 2)
        self.assertEqual(page.evaluate("window.NB.S.elements.length"), 0)
        page.click('[data-add="text"]')
        self.assertEqual(page.evaluate("window.NB.S.elements.length"), 1)
        page.locator("#labelTabs .label-tab").first.click()
        self.assertEqual(page.evaluate("window.NB.S.elements.length"), 4)
        page.click("#btnDupLabel")
        self.assertEqual(page.evaluate("window.NB.S.labels.length"), 3)
        page.click("#btnDelLabel")
        self.assertEqual(page.evaluate("window.NB.S.labels.length"), 2)
        self.assertEqual(errors, [])
        page.close()


if __name__ == "__main__":
    unittest.main()
