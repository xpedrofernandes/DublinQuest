"""Exercise real Chrome service workers in a disposable profile against local Docker.

Only OSM tiles and walking responses are mocked. API/session writes reach PostGIS;
the test removes its own temporary quest and never calls the routing provider.
Run with the optional Playwright environment documented in FRONTEND_TESTING.md.
"""
import base64
import json
import os
import re
import tempfile
import http.client
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from ui import planning, follow, walking_ready

BASE = os.environ.get("DQ_TEST_URL", "http://localhost:8000").rstrip("/")
CHROME = os.environ.get("DQ_CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


@contextmanager
def release_origin():
    """Proxy local Docker and vary only the worker version for a real update test.

    Chrome's worker-update fetch is not intercepted by Playwright routes. This
    loopback-only fixture avoids changing production files to simulate a release.
    """
    upstream = urlsplit(BASE)
    assert upstream.scheme == "http" and upstream.hostname in ("localhost", "127.0.0.1"), "Use a local Docker test target"
    release = {"updated": False}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never write test cookies/headers to a log.

        def forward(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            headers = dict(self.headers)
            headers["Accept-Encoding"] = "identity"
            connection = http.client.HTTPConnection(upstream.hostname, upstream.port or 80, timeout=15)
            try:
                connection.request(self.command, self.path, body, headers)
                response = connection.getresponse()
                content = response.read()
                if self.path == "/service-worker.js" and release["updated"]:
                    content = re.sub(rb"CACHE_PREFIX \+ '[a-f0-9]+'", b"CACHE_PREFIX + 'browser-update-test'", content)
                self.send_response(response.status)
                for key, value in response.getheaders():
                    if key.lower() not in ("content-length", "transfer-encoding", "connection"):
                        self.send_header(key, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(content)
            finally:
                connection.close()

        do_GET = do_POST = do_PATCH = do_DELETE = do_HEAD = forward

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://localhost:{server.server_port}", release
    finally:
        server.shutdown(); server.server_close(); thread.join()


def main():
    with release_origin() as (base, release), tempfile.TemporaryDirectory(prefix="dq-pwa-profile-") as profile, sync_playwright() as p:
        # A persistent test profile permits Chrome's installability checks without
        # touching the user's browser profile. Reduced motion stabilizes scroll tests.
        context = p.chromium.launch_persistent_context(profile, executable_path=CHROME,
            headless=True, viewport={"width": 390, "height": 844}, is_mobile=True,
            has_touch=True, reduced_motion="reduce")
        tile = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=")
        context.route("https://tile.openstreetmap.org/**", lambda r: r.fulfill(content_type="image/png", body=tile))
        page = context.pages[0]
        errors, api_responses, walking_calls = [], [], []
        created = None
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: api_responses.append((r.url, r.from_service_worker)) if "/api/" in r.url else None)

        def walking(route):
            walking_calls.append(route.request.url)
            quest = context.request.get(route.request.url.replace("walking-route/", "")).json()
            route.fulfill(json={"status": "available", "route": quest["path"],
                "way_points": list(range(len(quest["path"]["coordinates"]))),
                "distance_m": 1608, "duration_s": 1158, "warnings": [], "waypoints": [],
                "notice": "Test route; entrances not verified."})

        page.route("**/walking-route/", walking)

        def idle():
            page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")

        def cache_urls():
            return page.evaluate("""async () => {
                const result = [];
                for (const name of await caches.keys()) {
                    for (const request of await (await caches.open(name)).keys()) result.push(request.url);
                }
                return result;
            }""")

        try:
            page.goto(base)
            idle()
            page.evaluate("navigator.serviceWorker.ready")
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            registration = page.evaluate("""async () => {
                const r = await navigator.serviceWorker.getRegistration();
                return {scope:r.scope, script:r.active.scriptURL, cache:r.updateViaCache};
            }""")
            assert registration == {"scope": base + "/", "script": base + "/service-worker.js", "cache": "none"}
            manifest = context.request.get(base + "/manifest.webmanifest").json()
            assert manifest["display"] == "standalone" and len(manifest["icons"]) == 3
            worker = context.request.get(base + "/service-worker.js").text()
            assets = json.loads(re.search(r"const PUBLIC_ASSETS = (.*);", worker)[1])
            assert set(cache_urls()) == {base + path for path in assets}

            cdp = context.new_cdp_session(page)
            app_manifest = cdp.send("Page.getAppManifest")
            assert not app_manifest["errors"], app_manifest
            installability = cdp.send("Page.getInstallabilityErrors")
            assert not installability["installabilityErrors"], installability
            print("PASS: real Chrome worker registration, complete public precache and no installability errors", flush=True)
            cdp.send("Emulation.setEmulatedMedia", {"features": [
                {"name":"display-mode", "value":"standalone"},
                {"name":"prefers-reduced-motion", "value":"reduce"}]})
            if page.evaluate("matchMedia('(display-mode: standalone)').matches"):
                assert page.locator("#pwa-install").is_hidden()
                print("PASS: emulated standalone display hides installation control", flush=True)
            else:
                print("MANUAL: this Chrome build cannot emulate standalone display mode", flush=True)
            cdp.send("Emulation.setEmulatedMedia", {"features": [{"name":"prefers-reduced-motion", "value":"reduce"}]})

            page.get_by_role("button", name="Trinity College Dublin", exact=True).click()
            planning(page, 3)
            page.locator("#adventure-title").fill("PWA browser test — temporary")
            with page.expect_response(lambda r: r.url.endswith("/api/adventures/") and r.request.method == "POST") as response:
                page.locator("#generate").click(); idle()
            quest = response.value.json(); created = quest["id"]
            walking_ready(page)
            assert len(quest["stops"]) == 5
            if page.locator('#adventure-section').is_hidden(): follow(page)
            page.locator("#quick-visit").click(); idle()
            assert "1 of 5" in page.locator("#progress-label").inner_text()
            assert len(walking_calls) == 1

            # Requests bypass the worker even when their responses contain private
            # session/CSRF information. A missing CSRF token still returns 403.
            privacy = page.evaluate("""async id => {
                const session = await fetch('/api/session/');
                const login = await fetch('/admin/login/');
                const denied = await fetch(`/api/adventures/${id}/`, {method:'DELETE'});
                return {session:session.status, cache:session.headers.get('Cache-Control'), login:login.status, denied:denied.status};
            }""", created)
            assert privacy["session"] == 200 and "no-store" in privacy["cache"]
            assert privacy["login"] == 200 and privacy["denied"] == 403
            other = p.request.new_context()
            assert other.get(f"{base}/api/adventures/{created}/").status == 404
            other.dispose()
            assert api_responses and not any(from_worker for _, from_worker in api_responses), api_responses
            assert set(cache_urls()) == {base + path for path in assets}
            print("PASS: generation, routing, visited progress, ownership and CSRF with worker control; no private cache entries", flush=True)

            # Existing page: failed offline mutations must not report saved progress.
            context.set_offline(True)
            page.wait_for_selector("#pwa-connection:not([hidden])")
            if page.locator('#adventure-section').is_hidden(): follow(page)
            page.locator("#quick-visit").click(); idle()
            assert "1 of 5" in page.locator("#progress-label").inner_text()
            assert "Unable to reach" in page.locator("#feedback").inner_text()
            page.reload()
            page.wait_for_selector("#offline-title")
            page.screenshot(path="/tmp/dq-pwa-offline.png", full_page=True)
            assert "Your next discovery can wait" in page.title() or "offline" in page.title()
            assert page.locator("#map").count() == 0
            assert "offline changes aren't queued" in page.locator("main").inner_text()
            for url in (path for path in assets if path.startswith("/static/")):
                assert page.evaluate("async url => (await fetch(url)).ok", url), url
            context.set_offline(False)
            page.get_by_role("link", name="Try again").click(); idle()
            page.locator('[data-activity="saved"]').click()
            page.locator("#saved-list article").filter(has_text=quest["title"]).get_by_role("button", name="Open adventure").click(); idle()
            walking_ready(page)
            assert "1 of 5" in page.locator("#progress-label").inner_text()
            print("PASS: offline navigation fallback/assets, failed mutation rollback and online saved-progress recovery", flush=True)

            # Test a new worker response without modifying application files/server.
            page.evaluate("async () => { await caches.open('dublinquest-public-stale-test'); await caches.open('unrelated-test-cache'); }")
            old_caches = page.evaluate("caches.keys()")
            release["updated"] = True
            await_update = """async () => { const r = await navigator.serviceWorker.getRegistration(); await r.update(); }"""
            page.evaluate(await_update)
            page.wait_for_selector("#pwa-update-notice:not([hidden])")
            second = context.new_page()
            second.goto(base)
            second.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            second.wait_for_selector("#pwa-update-notice:not([hidden])")
            second.get_by_role('button', name='Trinity College Dublin', exact=True).click()
            planning(second, 3)
            second.locator('#adventure-title').fill('Keep these unsaved choices')
            # The old worker remains in charge until explicit acceptance.
            assert page.evaluate("async () => Boolean((await navigator.serviceWorker.getRegistration()).waiting)")
            assert all(name in page.evaluate("caches.keys()") for name in old_caches)
            pending = []
            page.route("**/stops/*/", lambda r: pending.append(r))
            if page.locator('#adventure-section').is_hidden(): follow(page)
            page.locator("#quick-visit").click()
            page.wait_for_function("document.querySelector('main').hasAttribute('aria-busy')")
            page.locator("#pwa-update").click()
            assert "Finish the current action" in page.locator("#pwa-update-status").inner_text()
            assert pending
            pending.pop().continue_(); idle()
            page.unroute("**/stops/*/")
            assert "2 of 5" in page.locator("#progress-label").inner_text()
            page.locator("#quick-undo").click(); idle()
            assert "1 of 5" in page.locator("#progress-label").inner_text()
            page.once("dialog", lambda d: d.dismiss())
            page.locator("#pwa-update").click()
            assert page.locator("#stop-list > li").count() == 5
            page.once("dialog", lambda d: d.accept())
            with page.expect_navigation():
                page.locator("#pwa-update").click()
            idle()
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            second.wait_for_function("document.querySelector('#pwa-update-notice').hidden")
            assert second.locator('#pwa-update').is_enabled()
            assert second.locator('#adventure-title').input_value() == 'Keep these unsaved choices'
            assert not second.evaluate("async () => Boolean((await navigator.serviceWorker.getRegistration()).waiting)")
            second.close()
            page.wait_for_function("async () => (await caches.keys()).length === 2")
            assert set(page.evaluate("caches.keys()")) == {"dublinquest-public-browser-update-test", "unrelated-test-cache"}
            page.locator('[data-activity="saved"]').click()
            page.locator("#saved-list article").filter(has_text=quest["title"]).get_by_role("button", name="Open adventure").click(); idle()
            assert "1 of 5" in page.locator("#progress-label").inner_text()
            print("PASS: waiting worker, declined/accepted update, two-tab notice cleanup without losing choices, obsolete-cache cleanup and saved quest after reload", flush=True)

            for width, height in ((1440,1050),(820,1180),(390,844),(320,740),(844,390)):
                page.set_viewport_size({"width":width,"height":height})
                page.wait_for_timeout(200)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width,height)
                if page.locator("#mobile-map").is_visible(): page.locator("#mobile-map").click()
                assert page.locator("#map").bounding_box()["height"] >= (120 if height < 600 else 240), (width,height,page.locator("#map").bounding_box())
                assert page.evaluate("document.documentElement.scrollHeight <= innerHeight+1")
                follow(page)
                if width in (1440,820):
                    page.screenshot(path=f"/tmp/dq-pwa-{width}.png", full_page=True)
            page.set_viewport_size({"width":390,"height":844})
            page.screenshot(path="/tmp/dq-pwa-mobile.png", full_page=True)
            assert not errors, errors
            print("PASS: desktop/tablet/mobile/landscape layouts; no JavaScript exceptions", flush=True)
        finally:
            context.set_offline(False)
            if created:
                token = context.request.get(base + "/api/session/").json()["csrfToken"]
                assert context.request.delete(f"{base}/api/adventures/{created}/", headers={"X-CSRFToken":token}).status == 204
            context.close()


if __name__ == "__main__":
    main()
