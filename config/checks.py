"""Validate deployment and check-in settings without database access."""
import math
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Tags, register


@register()
def check_in_configuration(app_configs, **kwargs):
    values = (settings.CHECK_IN_RADIUS_M, settings.CHECK_IN_MAX_ACCURACY_M)
    if not all(math.isfinite(value) and value > 0 for value in values) or values[1] > values[0]:
        return [Error("Check-in radius and maximum accuracy must be finite positive metres; maximum accuracy cannot exceed the radius.", id="config.E007")]
    return []


@register(Tags.security, deploy=True)
def cloud_configuration(app_configs, **kwargs):
    # Local Compose deliberately uses HTTP; Django still reports its usual warnings.
    if not settings.HTTPS_ENABLED:
        return []
    errors = []
    if settings.DEBUG:
        errors.append(Error("Disable DEBUG for public deployment.", id="config.E001"))
    hosts = settings.ALLOWED_HOSTS
    if (not hosts or any("*" in host or host.startswith(".") for host in hosts)
            or not any(host not in ("localhost", "127.0.0.1", "web") for host in hosts)):
        errors.append(Error("Set explicit public ALLOWED_HOSTS without wildcards.", id="config.E002"))
    if settings.SECURE_PROXY_SSL_HEADER != ("HTTP_X_FORWARDED_PROTO", "https"):
        errors.append(Error("Configure HTTPS recognition behind the trusted hosting proxy.",
                            hint="Enable TRUST_PROXY_SSL_HEADER only after verifying proxy header replacement and ingress restrictions.",
                            id="config.E003"))
    # Keep trusted origins exact; same-origin requests need no CORS configuration.
    for origin in settings.CSRF_TRUSTED_ORIGINS:
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or "*" in origin
                or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
            errors.append(Error("CSRF_TRUSTED_ORIGINS must contain exact HTTPS origins without paths or credentials.", id="config.E004"))
            break
    options = settings.DATABASES["default"].get("OPTIONS", {})
    if options.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        errors.append(Error("Require database TLS for cloud deployment using DATABASE_SSLMODE.", id="config.E005"))
    root_cert = options.get("sslrootcert")
    if root_cert and not Path(root_cert).is_file():
        errors.append(Error("DATABASE_SSLROOTCERT must point to a readable certificate file in the container.", id="config.E006"))
    return errors
