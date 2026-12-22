#!/usr/bin/env python3
"""Client-side stdio connector for Declarack's authenticated JSON HTTP endpoint.

Python standard library only. No listener, daemon or additional hosted server.
"""

import argparse
import getpass
import ipaddress
import json
import os
import ssl
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_REQUEST = 1024 * 1024
MAX_RESPONSE = 16 * 1024 * 1024


class ConnectionError(Exception):
    pass


def config_path():
    override = os.environ.get("DECLARACK_MCP_CONFIG")
    return (
        Path(override).expanduser()
        if override
        else Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        / "declarack"
        / "mcp.json"
    )


def validate(value):
    if not isinstance(value, dict) or set(value) - {"url", "token", "ca_file"}:
        raise ConnectionError(
            "Connection file must contain url, token and optional ca_file only."
        )
    url, token = value.get("url"), value.get("token")
    if (
        not isinstance(url, str)
        or not isinstance(token, str)
        or not token
        or len(token) > 4096
        or any(c.isspace() for c in token)
    ):
        raise ConnectionError(
            "Enter a server URL and a valid MCP token from Settings → MCP."
        )
    try:
        parsed = urllib.parse.urlsplit(url)
        parsed.port
        loopback = parsed.hostname == "localhost"
        if parsed.hostname:
            try:
                loopback = loopback or ipaddress.ip_address(parsed.hostname).is_loopback
            except ValueError:
                pass
        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.path.rstrip("/") != "/mcp"
            or parsed.scheme not in ("https", "http")
            or (parsed.scheme == "http" and not loopback)
        ):
            raise ValueError()
    except ValueError:
        raise ConnectionError(
            "Use an HTTPS URL ending in /mcp, without credentials, query or fragment. HTTP is allowed only on loopback for local testing."
        ) from None
    ca = value.get("ca_file")
    if ca is not None and (
        not isinstance(ca, str) or not Path(ca).expanduser().is_file()
    ):
        raise ConnectionError("The CA certificate file does not exist.")
    return value


def load():
    path = config_path()
    try:
        if os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ConnectionError(
                "Restrict the connection file to your account: chmod 600 " + str(path)
            )
        return validate(json.loads(path.read_text()))
    except (OSError, ValueError):
        raise ConnectionError(
            "Configure your connection first: python3 <plugin>/scripts/mcp.py configure. Use Settings → MCP for the URL and token."
        ) from None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never send the bearer credential to a redirect destination.


def remote(message, connection):
    try:
        context = ssl.create_default_context(
            cafile=str(Path(connection["ca_file"]).expanduser())
            if connection.get("ca_file")
            else None
        )
        opener = urllib.request.build_opener(
            NoRedirect(), urllib.request.HTTPSHandler(context=context)
        )
        request = urllib.request.Request(
            connection["url"],
            data=json.dumps(message).encode(),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "Authorization": "Bearer " + connection["token"],
                "MCP-Protocol-Version": "2025-11-25",
            },
        )
        with opener.open(request, timeout=120) as response:
            if response.status == 202:
                return None
            if response.headers.get_content_type() != "application/json":
                raise ConnectionError(
                    "The endpoint did not return MCP JSON. Check the URL and any reverse-proxy access requirements."
                )
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ConnectionError("Declarack response exceeds the connector limit.")
        result = json.loads(raw)
        if (
            not isinstance(result, dict)
            or result.get("jsonrpc") != "2.0"
            or result.get("id") != message.get("id")
            or not ("result" in result or "error" in result)
        ):
            raise ConnectionError("The endpoint returned an invalid MCP response.")
        return result
    except urllib.error.HTTPError as error:
        if error.code == 401:
            raise ConnectionError(
                "MCP token expired, revoked or invalid. Create a new token in Declarack Settings → MCP and run configure again."
            ) from None
        if 300 <= error.code < 400:
            raise ConnectionError(
                "The endpoint redirected the request. Use its final /mcp URL; check reverse-proxy access. Credentials were not forwarded."
            ) from None
        raise ConnectionError(
            "Declarack returned HTTP "
            + str(error.code)
            + ". Check token permissions, server availability and reverse-proxy access."
        ) from None
    except (urllib.error.URLError, OSError, ValueError):
        raise ConnectionError(
            "Could not reach the MCP endpoint. Check the address, network access and certificate trust. For a private CA use configure --ca-file PATH."
        ) from None


def save(value):
    validate(value)
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".mcp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(json.dumps(value, indent=2) + "\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return path


def configure(args):
    if not sys.stdin.isatty():
        raise ConnectionError(
            "Run configure in your own interactive terminal so token entry stays hidden."
        )
    url = args.url or input("Declarack MCP URL (from Settings → MCP): ").strip()
    token = getpass.getpass("MCP access token (hidden; not your password): ").strip()
    value = {"url": url, "token": token}
    if args.ca_file:
        value["ca_file"] = str(Path(args.ca_file).expanduser().resolve())
    path = save(value)
    print(
        "Connection saved privately to "
        + str(path)
        + ". Restart the client or reconnect its Declarack MCP server."
    )


def serve():
    while True:
        raw = sys.stdin.buffer.readline(MAX_REQUEST + 1)
        if not raw:
            return
        if len(raw) > MAX_REQUEST:
            print(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {
                            "code": -32600,
                            "message": "MCP request exceeds 1 MiB.",
                        },
                    }
                ),
                flush=True,
            )
            return
        identifier = None
        notification = False
        try:
            message = json.loads(raw)
            if (
                not isinstance(message, dict)
                or message.get("jsonrpc") != "2.0"
                or not isinstance(message.get("method"), str)
            ):
                raise ValueError()
            identifier = message.get("id")
            notification = "id" not in message
            response = remote(message, load())
        except (ValueError, UnicodeError):
            response = {
                "jsonrpc": "2.0",
                "id": identifier,
                "error": {"code": -32700, "message": "Invalid JSON-RPC message."},
            }
        except ConnectionError as error:
            response = {
                "jsonrpc": "2.0",
                "id": identifier,
                "error": {"code": -32000, "message": str(error)},
            }
        if response is not None and not notification:
            print(json.dumps(response), flush=True)


def check():
    connection = load()

    def request(method, params):
        response = remote(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            connection,
        )
        result = response.get("result") if isinstance(response, dict) else None
        if not isinstance(result, dict) or result.get("isError"):
            raise ConnectionError(f"Permission check failed during {method}.")
        return result

    request("initialize", {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "declarack-plugin-check", "version": "0.1.0"},
    })
    catalog = request("tools/list", {}).get("tools")
    if not isinstance(catalog, list):
        raise ConnectionError("The server did not return an MCP tool list.")
    tools = {tool["name"] for tool in catalog}
    print("Declarack MCP connection passed. No server configuration was changed.")
    permissions = [
        label
        for tool, label in (
            ("configuration_read", "read"),
            ("configuration_review", "review"),
            ("configuration_save", "save"),
            ("configuration_activate", "activate"),
        )
        if tool in tools
    ]
    print("Configuration permissions:", ", ".join(permissions) or "none")
    if "workload_targets" not in tools:
        print("Workload access: none")
        return
    targets = request(
        "tools/call", {"name": "workload_targets", "arguments": {}}
    )["structuredContent"]["targets"]
    if not targets:
        print("Workload access: no available targets")
    for target in targets:
        print(f"Workload target {target['id']}:")
        for field, label in (
            ("inventory", "Inspect"),
            ("deployment", "Deploy"),
            ("service_actions", "Service actions"),
            ("configured_operations", "Configured operations"),
        ):
            values = target.get(field, [])
            if field == "deployment" and "deployment_apply" not in tools:
                values = []
            print(f"  {label}: {', '.join(values) or 'none'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    setup = commands.add_parser(
        "configure", help="Privately save your installation URL and token."
    )
    setup.add_argument(
        "--url", help="Your server URL ending in /mcp; prompted when omitted."
    )
    setup.add_argument(
        "--ca-file", help="Optional trusted private CA/certificate PEM file."
    )
    commands.add_parser(
        "check", help="Check the configured connection without saving configuration."
    )
    args = parser.parse_args()
    try:
        if args.command == "configure":
            configure(args)
        elif args.command == "check":
            check()
        else:
            serve()
    except OSError:
        print(
            "Could not access the private connection file. Check its path and permissions.",
            file=sys.stderr,
        )
        return 1
    except (ConnectionError, EOFError, KeyboardInterrupt) as error:
        print(str(error) or "Setup cancelled.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
