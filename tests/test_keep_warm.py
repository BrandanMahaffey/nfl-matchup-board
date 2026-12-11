import http.server
import os
from pathlib import Path
import subprocess
import threading
import unittest


def run_fixture(script, timeout_ms):
    env = {**os.environ, "KEEP_WARM_TIMEOUT_MS": str(timeout_ms)}
    env.setdefault("NODE_PATH", str(Path(__file__).parents[1] / ".cache" / "keepwarm" / "node_modules"))
    dependency = subprocess.run(
        ["node", "-e", "require.resolve('playwright')"],
        env=env, capture_output=True, text=True,
    )
    if dependency.returncode:
        raise unittest.SkipTest("Playwright is not installed for keep-warm tests")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = script.encode() if self.path == "/app-frame" else b"<iframe src='/app-frame'></iframe>"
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
            env=env, capture_output=True, text=True, timeout=10,
        )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
    output = f"{result.stdout}\n{result.stderr}".lower()
    if any(marker in output for marker in ("executable doesn't exist", "could not find chromium", "missing browser")):
        raise unittest.SkipTest("Playwright browser is unavailable")
    return result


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

    def test_keep_warm_does_not_accept_header_while_feeds_warm(self):
        fixture = """<div data-testid="stAppViewContainer">
<h1>NFL Matchup Board</h1><div>Season</div><div>Week</div>
<style data-nfl-cache-status="warming"></style>
</div>"""
        result = run_fixture(fixture, 2000)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("warmed all tab data", result.stdout)
        self.assertIn('cache status "warming"', result.stderr)

    def test_keep_warm_accepts_ready_cache_marker_after_transient_error(self):
        fixture = """<div data-testid="stAppViewContainer">
<h1>NFL Matchup Board</h1><div>Season</div><div>Week</div>
<style data-nfl-cache-status="error" data-nfl-cache-errors="ngs"></style>
<script>setTimeout(() => {
  const marker = document.querySelector('[data-nfl-cache-status]');
  marker.setAttribute('data-nfl-cache-status', 'ready');
  marker.removeAttribute('data-nfl-cache-errors');
}, 400);</script>
</div>"""
        result = run_fixture(fixture, 3000)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("warmed all tab data", result.stdout)

    def test_keep_warm_reports_failed_feed_keys(self):
        fixture = """<div data-testid="stAppViewContainer">
<h1>NFL Matchup Board</h1><div>Season</div><div>Week</div>
<style data-nfl-cache-status="error" data-nfl-cache-errors="ngs,nflverse"></style>
</div>"""
        result = run_fixture(fixture, 2000)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('cache status "error"', result.stderr)
        self.assertIn("feed keys: ngs, nflverse", result.stderr)

    def test_keep_warm_rejects_generic_html_page(self):
        result = run_fixture("<html><h1>Welcome</h1></html>", 2000)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("warmed all tab data", result.stdout)
        self.assertIn("did not warm", result.stderr)
