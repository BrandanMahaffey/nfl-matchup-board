import http.server
import os
from pathlib import Path
import subprocess
import threading
import unittest


SCRIPT = Path(__file__).parents[1] / "scripts" / "keep-warm.mjs"


class KeepWarmTests(unittest.TestCase):
    def test_keep_warm_script_has_valid_javascript_syntax(self):
        result = subprocess.run(
            ["node", "--check", str(SCRIPT)], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_keep_warm_rejects_non_http_url(self):
        result = subprocess.run(
            ["node", str(SCRIPT), "ftp://example.test/"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("http or https", result.stderr)

    def test_keep_warm_rejects_generic_html_page(self):
        env = os.environ.copy()
        playwright_check = subprocess.run(
            ["node", "-e", "require.resolve('playwright')"],
            env=env,
            capture_output=True,
            text=True,
        )
        if playwright_check.returncode != 0:
            self.skipTest("Playwright is not installed for keep-warm tests")

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = b"<html><header>Generic site</header><h1>Welcome</h1></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = subprocess.run(
                ["node", str(SCRIPT), f"http://127.0.0.1:{server.server_port}/"],
                env={**env, "KEEP_WARM_TIMEOUT_MS": "1000"},
                capture_output=True,
                text=True,
                timeout=10,
            )
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()

        combined_output = f"{result.stdout}\n{result.stderr}".lower()
        if any(
            marker in combined_output
            for marker in (
                "executable doesn't exist",
                "browsertype.launch",
                "could not find chromium",
                "missing browser",
            )
        ):
            self.skipTest("Playwright browser is unavailable")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Keep-warm visit reached", result.stdout)
        self.assertIn("did not become ready", result.stderr)
