"""Register project-level deployment checks with Django's normal check command."""
from django.apps import AppConfig


class ConfigConfig(AppConfig):
    name = "config"

    def ready(self):
        from . import checks  # noqa: F401 — importing registers the checks.
