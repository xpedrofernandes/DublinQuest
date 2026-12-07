"""Check install metadata and public PWA responses without a database or network."""
import json
import re
import struct
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from .pwa import PUBLIC_FILES


@override_settings(ALLOWED_HOSTS=["testserver"],
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class PwaTests(SimpleTestCase):
    def test_manifest_has_standalone_identity_and_real_png_icons(self):
        response = self.client.get(reverse("pwa-manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/manifest+json")
        data = response.json()
        self.assertEqual((data["id"], data["start_url"], data["scope"]), ("/", "/", "/"))
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["short_name"], "DublinQuest")
        self.assertEqual(data["theme_color"], "#123f32")
        self.assertEqual({icon["sizes"] for icon in data["icons"]}, {"192x192", "512x512"})
        self.assertTrue(any(icon["purpose"] == "maskable" for icon in data["icons"]))
        for icon in data["icons"]:
            raw = (settings.BASE_DIR / icon["src"].lstrip("/")).read_bytes()
            self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", raw[16:24])
            self.assertEqual(f"{width}x{height}", icon["sizes"])

    def test_page_links_manifest_icons_and_registration_without_shared_html_cache(self):
        response = self.client.get(reverse("explore"))
        for text in ['rel="manifest"', '/manifest.webmanifest', 'apple-touch-icon',
                     '/static/js/pwa.js', 'id="pwa-install"', 'id="pwa-update"', 'viewport-fit=cover']:
            self.assertContains(response, text)
        self.assertIn("private", response.headers["Cache-Control"])
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_worker_is_root_scoped_javascript_and_not_http_cached(self):
        response = self.client.get(reverse("pwa-worker"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/javascript")
        self.assertEqual(response.headers["Service-Worker-Allowed"], "/")
        self.assertIn("no-cache", response.headers["Cache-Control"])
        self.assertNotContains(response, "{{")
        self.assertFalse(response.cookies)
        self.assertNotIn("Cookie", response.headers.get("Vary", ""))

    def test_precache_is_a_fixed_list_of_public_files_and_the_offline_page(self):
        body = self.client.get(reverse("pwa-worker")).content.decode()
        assets = json.loads(re.search(r"const PUBLIC_ASSETS = (.*);", body)[1])
        self.assertEqual(assets, ["/static/" + path for path in PUBLIC_FILES] + ["/offline/"])
        self.assertNotIn("/", assets)
        self.assertTrue(all(path.startswith("/static/") or path == "/offline/" for path in assets))

    def test_asset_changes_produce_a_new_cache_version(self):
        first = self.client.get(reverse("pwa-worker")).content
        self.assertEqual(first, self.client.get(reverse("pwa-worker")).content)
        with patch("config.pwa.PUBLIC_FILES", PUBLIC_FILES + ("icons/new-release.png",)):
            self.assertNotEqual(first, self.client.get(reverse("pwa-worker")).content)

    def test_offline_page_is_identical_for_different_cookies_and_explains_limits(self):
        first = self.client.get(reverse("pwa-offline"))
        second = self.client.get(reverse("pwa-offline"), HTTP_COOKIE="sessionid=different-guest; csrftoken=not-a-real-token")
        self.assertEqual(first.content, second.content)
        self.assertContains(first, "Your saved adventures remain on the server")
        self.assertContains(first, "offline changes aren't queued")
        self.assertNotContains(first, "csrfmiddlewaretoken")
        self.assertFalse(first.cookies)
        self.assertIn("public", first.headers["Cache-Control"])
        self.assertNotIn("Cookie", first.headers.get("Vary", ""))

    def test_pwa_endpoints_accept_get_and_head_but_not_mutations(self):
        for name in ("pwa-manifest", "pwa-worker", "pwa-offline"):
            with self.subTest(name=name):
                self.assertEqual(self.client.head(reverse(name)).status_code, 200)
                self.assertEqual(self.client.post(reverse(name)).status_code, 405)
