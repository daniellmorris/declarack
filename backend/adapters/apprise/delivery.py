"""One isolated delivery; the controller enforces the process deadline."""

import json
import logging
import os
import sys

import apprise


def main():
    logging.disable(logging.CRITICAL)
    try:
        value = json.load(sys.stdin)
        client = apprise.Apprise()
        if not client.add(value["url"]):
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
