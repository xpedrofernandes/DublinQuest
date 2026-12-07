# Configure the container environment, spatial backend, middleware and application security.
"""Environment-based settings for the containerised DublinQuest application."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Required secrets fail fast when missing; optional routing can remain unconfigured.
SECRET_KEY = os.environ["SECRET_KEY"]
ORS_API_KEY = os.environ.get("ORS_API_KEY", "")
DEBUG = os.environ.get("DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = [host.strip() for host in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if host.strip()]
HTTPS_ENABLED = os.environ.get("HTTPS_ENABLED", "False").lower() == "true"
# Opt in only when the hosting proxy replaces this header and direct ingress is blocked.
TRUST_PROXY_SSL_HEADER = os.environ.get("TRUST_PROXY_SSL_HEADER", "False").lower() == "true"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if TRUST_PROXY_SSL_HEADER else None
USE_X_FORWARDED_HOST = False
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if origin.strip()]

INSTALLED_APPS = [
    "config.apps.ConfigConfig",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    "rest_framework",
    "rest_framework_gis",
    "django_filters",
    "drf_spectacular",
    "places",
    "adventures",
]
# Sessions must be loaded before authentication and guest ownership checks.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {"default": {
    "ENGINE": "django.contrib.gis.db.backends.postgis",
    "NAME": os.environ["DATABASE_NAME"],
    "USER": os.environ["DATABASE_USER"],
    "PASSWORD": os.environ["DATABASE_PASSWORD"],
    "HOST": os.environ.get("DATABASE_HOST", "db"),
    "PORT": os.environ.get("DATABASE_PORT", "5432"),
    "CONN_MAX_AGE": 60,
    "CONN_HEALTH_CHECKS": True,
    # Render's private endpoint supports TLS with sslmode=require. Local Compose
    # retains libpq's existing prefer behaviour; no local TLS setup is required.
    "OPTIONS": {
        "sslmode": os.environ.get("DATABASE_SSLMODE", "require" if HTTPS_ENABLED else "prefer"),
        "connect_timeout": 5,
    },
}}
if os.environ.get("DATABASE_SSLROOTCERT"):
    DATABASES["default"]["OPTIONS"]["sslrootcert"] = os.environ["DATABASE_SSLROOTCERT"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-ie"
TIME_ZONE = "Europe/Dublin"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
# WhiteNoise serves versioned, collected static assets from the Gunicorn container.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# GPS fixes are transient. Distance plus reported uncertainty must fit this radius.
CHECK_IN_RADIUS_M = float(os.environ.get("CHECK_IN_RADIUS_M", "50"))
CHECK_IN_MAX_ACCURACY_M = float(os.environ.get("CHECK_IN_MAX_ACCURACY_M", "25"))
# Persist guest identity across requests and container restarts using Postgres sessions.
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
# OSM tiles need a Referer. Cross-origin requests share only our origin, not
# page paths/query strings; HTTPS-to-HTTP requests still send no referrer.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
# Local HTTP remains the default. Cloud HTTPS protects sessions and redirects users.
SESSION_COOKIE_SECURE = HTTPS_ENABLED
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_SSL_REDIRECT = HTTPS_ENABLED
# Internal probes must execute the database check rather than return a redirect.
SECURE_REDIRECT_EXEMPT = [r"^health/$"]
SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "3600" if HTTPS_ENABLED else "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
# HSTS is deliberately limited to this host, without a browser preload commitment.
# Keep every other deployment warning active, including weak secrets/cookie settings.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"] if HTTPS_ENABLED else []
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticatedOrReadOnly"],
    "EXCEPTION_HANDLER": "places.api_errors.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "DublinQuest API", "VERSION": "0.1.0",
    "ENUM_NAME_OVERRIDES": {"PlaceCategoryEnum": [
        ("street_art", "Street art"), ("public_art", "Public art and memorials"),
        ("heritage", "Heritage and landmarks"), ("park", "Parks"),
    ]},
}

# Balanced short-visit assumptions; centralised, not claims about visitor behaviour.
TIME_PLANNING_VISIT_SECONDS = {"street_art": 180, "public_art": 240, "heritage": 480, "park": 900}
TIME_PLANNING_BUFFER_S = 120
