"""Apprise delivery mechanism; no account or separate gateway is required."""

import json
import logging
import subprocess
import sys

import apprise

from backend.adapters.apprise.delivery import service_url
from backend.errors import ConfigError

# Provider logs may contain credential-bearing URLs or upstream responses.
logging.getLogger("apprise").disabled = True


class Delivery:
    @staticmethod
    def client(url):
        client = apprise.Apprise()
        if (
            not isinstance(url, str)
            or len(url) > 65536
            or any(c.isspace() for c in url)
            or not client.add(service_url(url))
            or len(client) != 1
        ):
            raise ConfigError("Provide one valid Apprise service URL.")
        return client

    def validate(self, url):
        try:
            self.client(url)
        except Exception:
            raise ConfigError("Provide one valid Apprise service URL.") from None

    def send(self, url, title, body, event):
        self.validate(url)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "backend.adapters.apprise.delivery"],
                input=json.dumps(
                    {"url": url, "title": title, "body": body, "event": event}
                ).encode(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=35,
                check=False,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False


def register(registry, services):
    registry.add(registry.notification_providers, "apprise", Delivery())
