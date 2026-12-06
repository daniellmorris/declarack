"""One isolated delivery; the controller enforces the process deadline."""

import json
import logging
import os
import sys
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import apprise


def service_url(url):
    """Hide provider footers unless the destination explicitly configures one."""
    parts = urlsplit(url)
    if any(key == "footer" for key, _ in parse_qsl(parts.query, keep_blank_values=True)):
        return url
    query = parts.query + ("&" if parts.query else "") + "footer=no"
    return urlunsplit(parts._replace(query=query))


def main():
    logging.disable(logging.CRITICAL)
    try:
        value = json.load(sys.stdin)
        client = apprise.Apprise()
        if not client.add(service_url(value["url"])):
            return False
        return bool(
            client.notify(
                title=value["title"],
                body=value["body"],
                body_format=apprise.NotifyFormat.TEXT,
                notify_type={
                    "failing": apprise.NotifyType.FAILURE,
                    "healthy": apprise.NotifyType.SUCCESS,
                }.get(value["event"], apprise.NotifyType.INFO),
                timeout=30,
            )
        )
    except Exception:
        return False


if __name__ == "__main__":
    # Do not wait for provider threads abandoned by a timed-out Apprise call.
    os._exit(0 if main() else 1)
