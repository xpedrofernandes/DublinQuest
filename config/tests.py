# Verify readiness responses, allowed hosts and the rendered exploration page.
import os
import runpy
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.db import OperationalError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse


@override_settings(ALLOWED_HOSTS=["testserver"])
class HealthTests(SimpleTestCase):
    @patch("config.views.connection")
    def test_ready_when_postgis_responds(self, connection):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        connection.cursor.return_value.__enter__.return_value.execute.assert_called_once_with(
            "SELECT PostGIS_Version()"
        )

    @patch("config.views.connection")
    def test_database_failure_is_unavailable_without_internal_details(self, connection):
        connection.cursor.side_effect = OperationalError("private connection details")
        with self.assertLogs("config.views", level="ERROR"):
            response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})

    def test_mutation_is_not_allowed(self):
        self.assertEqual(self.client.post(reverse("health")).status_code, 405)

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["localhost"])
    def test_unknown_host_is_rejected(self):
        self.assertEqual(self.client.get(reverse("health")).status_code, 400)


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class ExplorePageTests(SimpleTestCase):
    def test_page_has_accessible_builder_map_and_local_assets(self):
        response = self.client.get(reverse("explore"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertTemplateUsed(response, "explore.html")
        for text in ['lang="en"', 'id="map"', 'id="adventure-form"',
                     'id="saved-section"', 'id="nearby"', 'id="intersections"',
                     'id="park-search-form"', 'aria-live="polite"',
                     '/static/vendor/leaflet/leaflet.js', '/static/js/explore.js',
                     'OpenStreetMap contributors', 'Dublin City Council']:
            self.assertContains(response, text)

    def test_explore_does_not_accept_mutations(self):
        self.assertEqual(self.client.post(reverse("explore")).status_code, 405)


class CheckInConfigurationTests(SimpleTestCase):
    @override_settings(CHECK_IN_RADIUS_M=50, CHECK_IN_MAX_ACCURACY_M=25)
    def test_valid_thresholds(self):
        from .checks import check_in_configuration
        self.assertEqual(check_in_configuration(None), [])

    def test_invalid_thresholds_are_reported(self):
        from .checks import check_in_configuration
        for radius, accuracy in [(0,25),(50,0),(20,25),(float('nan'),25),(50,float('inf'))]:
            with self.subTest(radius=radius,accuracy=accuracy), override_settings(
                    CHECK_IN_RADIUS_M=radius,CHECK_IN_MAX_ACCURACY_M=accuracy):
                self.assertEqual(check_in_configuration(None)[0].id,'config.E007')


class EnvironmentSettingsTests(SimpleTestCase):
    """Load settings afresh so tests exercise environment parsing, not just overrides."""

    def load_settings(self, **extra):
        environment = {"SECRET_KEY": "test-only-settings-key", "DATABASE_NAME": "example",
                       "DATABASE_USER": "example", "DATABASE_PASSWORD": "test-only"}
        with patch.dict(os.environ, {**environment, **extra}, clear=True):
            return runpy.run_path(str(Path(__file__).with_name("settings.py")))

    def test_local_defaults_preserve_http_and_discrete_database_settings(self):
        config = self.load_settings()
        self.assertFalse(config["SESSION_COOKIE_SECURE"])
        self.assertFalse(config["SECURE_SSL_REDIRECT"])
        self.assertIsNone(config["SECURE_PROXY_SSL_HEADER"])
        self.assertEqual(config["CSRF_TRUSTED_ORIGINS"], [])
        self.assertEqual(config["DATABASES"]["default"]["HOST"], "db")
        self.assertEqual(config["DATABASES"]["default"]["OPTIONS"]["sslmode"], "prefer")

    def test_cloud_enables_tls_cookies_redirect_and_explicit_proxy_trust(self):
        config = self.load_settings(HTTPS_ENABLED="True", TRUST_PROXY_SSL_HEADER="True",
            ALLOWED_HOSTS=" quest.example.com, quest.onrender.com ",
            CSRF_TRUSTED_ORIGINS=" https://quest.example.com, https://quest.onrender.com ",
            DATABASE_HOST="private-db", DATABASE_PORT="5432")
        self.assertTrue(config["SESSION_COOKIE_SECURE"])
        self.assertTrue(config["CSRF_COOKIE_SECURE"])
        self.assertTrue(config["SECURE_SSL_REDIRECT"])
        self.assertEqual(config["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https"))
        self.assertEqual(config["ALLOWED_HOSTS"], ["quest.example.com", "quest.onrender.com"])
        self.assertEqual(config["CSRF_TRUSTED_ORIGINS"], ["https://quest.example.com", "https://quest.onrender.com"])
        self.assertEqual(config["DATABASES"]["default"]["HOST"], "private-db")
        self.assertEqual(config["DATABASES"]["default"]["OPTIONS"], {"sslmode": "require", "connect_timeout": 5})
        self.assertGreater(config["SECURE_HSTS_SECONDS"], 0)
        self.assertFalse(config["SECURE_HSTS_INCLUDE_SUBDOMAINS"])
        self.assertFalse(config["SECURE_HSTS_PRELOAD"])
        self.assertEqual(config["SILENCED_SYSTEM_CHECKS"], ["security.W005", "security.W021"])

    def test_https_does_not_implicitly_trust_forwarded_headers(self):
        self.assertIsNone(self.load_settings(HTTPS_ENABLED="True")["SECURE_PROXY_SSL_HEADER"])

    def test_certificate_verification_can_be_configured_for_other_providers(self):
        config = self.load_settings(DATABASE_SSLMODE="verify-full", DATABASE_SSLROOTCERT="/run/secrets/ca.crt")
        self.assertEqual(config["DATABASES"]["default"]["OPTIONS"]["sslmode"], "verify-full")
        self.assertEqual(config["DATABASES"]["default"]["OPTIONS"]["sslrootcert"], "/run/secrets/ca.crt")


@override_settings(HTTPS_ENABLED=True, DEBUG=False, ALLOWED_HOSTS=["quest.example.com"],
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    CSRF_TRUSTED_ORIGINS=["https://quest.example.com"])
class DeploymentCheckTests(SimpleTestCase):
    def setUp(self):
        # Patch only options: replacing DATABASES can interfere with Django's connections.
        self.options = patch.dict(settings.DATABASES["default"]["OPTIONS"], {"sslmode": "require"})
        self.options.start()
        self.addCleanup(self.options.stop)

    def error_ids(self):
        from .checks import cloud_configuration
        return {error.id for error in cloud_configuration(None)}

    def test_cloud_configuration_passes(self):
        self.assertEqual(self.error_ids(), set())

    def test_insecure_cloud_configuration_is_reported(self):
        with override_settings(DEBUG=True, ALLOWED_HOSTS=["*"], SECURE_PROXY_SSL_HEADER=None,
                CSRF_TRUSTED_ORIGINS=["http://*.example.com/path"]), \
                patch.dict(settings.DATABASES["default"]["OPTIONS"], {"sslmode": "prefer"}):
            self.assertEqual(self.error_ids(), {"config.E001", "config.E002", "config.E003", "config.E004", "config.E005"})

    def test_local_configuration_does_not_require_cloud_settings(self):
        with override_settings(HTTPS_ENABLED=False):
            self.assertEqual(self.error_ids(), set())

    def test_missing_certificate_is_reported(self):
        with patch.dict(settings.DATABASES["default"]["OPTIONS"], {
                "sslmode": "verify-full", "sslrootcert": "/nonexistent/dublinquest-ca.crt"}):
            self.assertEqual(self.error_ids(), {"config.E006"})


@override_settings(ALLOWED_HOSTS=["quest.example.com"], SECURE_SSL_REDIRECT=True,
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    USE_X_FORWARDED_HOST=False, SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True,
    CSRF_TRUSTED_ORIGINS=["https://quest.example.com"], SECURE_HSTS_SECONDS=3600,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class CloudRequestTests(TestCase):
    """Exercise the real middleware and guest CSRF flow behind simulated TLS termination."""

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="quest.example.com")

    def test_http_redirects_and_proxy_https_renders_with_security_headers(self):
        response = self.client.get("/")
        self.assertRedirects(response, "https://quest.example.com/", fetch_redirect_response=False, status_code=301)
        response = self.client.get("/", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Strict-Transport-Security"], "max-age=3600")
        self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")

    @override_settings(SECURE_PROXY_SSL_HEADER=None)
    def test_untrusted_forwarded_proto_cannot_claim_https(self):
        response = self.client.get("/", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 301)

    def test_unknown_host_rejected_and_forwarded_host_not_used(self):
        self.assertEqual(self.client.get("/", HTTP_HOST="evil.example", HTTP_X_FORWARDED_PROTO="https").status_code, 400)
        self.assertEqual(self.client.get("/", HTTP_X_FORWARDED_HOST="evil.example", HTTP_X_FORWARDED_PROTO="https").status_code, 200)

    @patch("config.views.connection")
    def test_internal_health_probe_executes_database_check_without_redirect(self, connection):
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        connection.cursor.return_value.__enter__.return_value.execute.assert_called_once_with("SELECT PostGIS_Version()")

    def test_guest_cookies_and_https_origin_csrf_checks(self):
        response = self.client.get("/api/session/", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200)
        for name in (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME):
            self.assertTrue(response.cookies[name]["secure"])
        token = response.json()["csrfToken"]
        arguments = {"content_type": "application/json", "HTTP_X_FORWARDED_PROTO": "https"}
        self.assertEqual(self.client.post("/api/adventures/", "{}", **arguments).status_code, 403)
        arguments["HTTP_X_CSRFTOKEN"] = token
        arguments["HTTP_ORIGIN"] = "https://evil.example"
        self.assertEqual(self.client.post("/api/adventures/", "{}", **arguments).status_code, 403)
        arguments["HTTP_ORIGIN"] = "https://quest.example.com"
        # Valid CSRF reaches the existing payload validator (empty input is 400).
        self.assertEqual(self.client.post("/api/adventures/", "{}", **arguments).status_code, 400)
