"""Isolated startup validation and real HTTP/TLS transport contracts."""

import http.client
import socket
import ssl
import tempfile
import threading
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from flask import Flask, request

from backend.serving import (
    TLSSettings,
    configure_proxy,
    create_server,
    serve_application,
)


class ServingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.data = Path(self.temporary.name)
        self.app = Flask(__name__)
        self.app.add_url_rule("/", view_func=lambda: {"scheme": request.scheme})

    def generated(self, **extra):
        return create_server(self.app, self.data, {"DECLARACK_TLS": "self-signed", **extra})

    def start(self, server):
        # Bind once to a kernel-selected port, then run the public accept loop.
        server.bind_addr = ("127.0.0.1", 0)
        server.prepare()
        port = server.socket.getsockname()[1]
        thread = threading.Thread(target=server.serve)
        thread.start()
        def stop():
            server.stop()
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive())
        self.addCleanup(stop)
        return port

    def test_defaults_and_secure_cookie_setting(self):
        self.assertFalse(TLSSettings.from_environment({}).enabled)
        self.assertEqual(create_server(self.app, self.data, {}).bind_addr, ("127.0.0.1", 8080))
        server = self.generated()
        self.assertTrue(TLSSettings.from_environment({"DECLARACK_TLS": "self-signed"}).enabled)
        self.assertEqual(server.bind_addr, ("127.0.0.1", 8443))
        self.assertEqual(server.ssl_adapter.context.minimum_version, ssl.TLSVersion.TLSv1_2)
        server = create_server(self.app, self.data, {"HOST": "127.0.0.1", "PORT": "9000"})
        self.assertEqual(server.bind_addr, ("127.0.0.1", 9000))

    def test_invalid_settings_fail_before_binding(self):
        cases = [
            {"DECLARACK_TLS": "yes"},
            {"DECLARACK_TLS": "files"},
            {"DECLARACK_TLS": "files", "DECLARACK_TLS_CERT_FILE": "missing"},
            {"DECLARACK_TLS_CERT_FILE": "unused"},
            *({"PORT": value} for value in ("", "abc", "0", "65536", "-1")),
            *({"DECLARACK_TLS": "self-signed", "DECLARACK_TLS_HOSTS": value}
              for value in ("", "a,,b", "https://localhost", "host:443", "bad name", "-bad")),
        ]
        for env in cases:
            with self.subTest(env=env), self.assertRaises(ValueError):
                create_server(self.app, self.data, env)

    def test_persisted_identity_permissions_and_sans(self):
        self.generated(DECLARACK_TLS_HOSTS="localhost,127.0.0.1,::1,example.test")
        cert_path, key_path = self.data / "tls/cert.pem", self.data / "tls/key.pem"
        original = (cert_path.read_bytes(), key_path.read_bytes())
        cert = x509.load_pem_x509_certificate(original[0])
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        self.assertEqual(len(names.get_values_for_type(x509.IPAddress)), 2)
        self.assertIn("example.test", names.get_values_for_type(x509.DNSName))
        self.assertEqual(key_path.stat().st_mode & 0o777, 0o600)
        self.generated()
        self.assertEqual(original, (cert_path.read_bytes(), key_path.read_bytes()))
        with self.assertRaisesRegex(ValueError, "does not cover"):
            self.generated(DECLARACK_TLS_HOSTS="new.example.test")
        key_path.unlink()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.generated()
        self.assertEqual(cert_path.read_bytes(), original[0])

    def files_env(self):
        return {"DECLARACK_TLS": "files", "DECLARACK_TLS_CERT_FILE": str(self.data / "tls/cert.pem"),
                "DECLARACK_TLS_KEY_FILE": str(self.data / "tls/key.pem")}

    def test_missing_malformed_and_mismatched_files(self):
        with self.assertRaises(ValueError):
            create_server(self.app, self.data, self.files_env())
        self.generated()
        cert_path = self.data / "tls/cert.pem"
        original = cert_path.read_bytes()
        cert_path.write_text("invalid PEM")
        with self.assertRaises(ValueError):
            create_server(self.app, self.data, self.files_env())
        cert_path.write_bytes(original)
        with tempfile.TemporaryDirectory() as other:
            create_server(self.app, other, {"DECLARACK_TLS": "self-signed"})
            (self.data / "tls/key.pem").write_bytes((Path(other) / "tls/key.pem").read_bytes())
        with self.assertRaises(ValueError):
            create_server(self.app, self.data, self.files_env())

    def test_expired_future_and_encrypted_certificates_rejected(self):
        self.generated()
        cert_path, key_path = self.data / "tls/cert.pem", self.data / "tls/key.pem"
        original = cert_path.read_bytes()
        cert = x509.load_pem_x509_certificate(original)
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        now = datetime.now(timezone.utc)
        for start, end in ((-2, -1), (1, 2)):
            replacement = (
                x509.CertificateBuilder().subject_name(cert.subject).issuer_name(cert.issuer)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now + timedelta(days=start))
                .not_valid_after(now + timedelta(days=end)).sign(key, hashes.SHA256())
            )
            cert_path.write_bytes(replacement.public_bytes(serialization.Encoding.PEM))
            with self.assertRaisesRegex(ValueError, "expired or not yet valid"):
                create_server(self.app, self.data, self.files_env())
        cert_path.write_bytes(original)
        key_path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(b"test-password"),
        ))
        with self.assertRaises(ValueError):
            create_server(self.app, self.data, self.files_env())

    def test_tls_11_rejected(self):
        port = self.start(self.generated())
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            context.minimum_version = ssl.TLSVersion.TLSv1_1
            context.maximum_version = ssl.TLSVersion.TLSv1_1
        context.set_ciphers("DEFAULT:@SECLEVEL=0")
        with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
            with self.assertRaises(ssl.SSLError):
                context.wrap_socket(raw, server_hostname="localhost")

    def test_http_rejects_oversized_body_before_the_application_reads_it(self):
        port = self.start(create_server(self.app, self.data, {}))
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/")
        connection.putheader("Content-Length", str(1024*1024+1))
        connection.endheaders()
        response = connection.getresponse()
        self.assertEqual(response.status, 413)
        response.read()

    def test_http_transport(self):
        port = self.start(create_server(self.app, self.data, {}))
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", "/")
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.read(), b'{"scheme":"http"}\n')

    def test_https_files_transport_verified_and_plaintext_rejected(self):
        self.generated()
        port = self.start(create_server(self.app, self.data, self.files_env()))
        context = ssl.create_default_context(cafile=str(self.data / "tls/cert.pem"))
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        for host in ("localhost", "127.0.0.1"):
            connection = http.client.HTTPSConnection(host, port, timeout=3, context=context)
            try:
                connection.request("GET", "/")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), b'{"scheme":"https"}\n')
            finally:
                connection.close()
        with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
            raw.sendall(b"GET / HTTP/1.0\r\n\r\n")
            try:
                result = raw.recv(4096)
            except ConnectionResetError:
                result = b""
            self.assertNotIn(b"200 OK", result)
            self.assertNotIn(b'"scheme"', result)

    def test_https_self_signed_transport(self):
        port = self.start(self.generated())
        context = ssl.create_default_context(cafile=str(self.data / "tls/cert.pem"))
        with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
            with context.wrap_socket(raw, server_hostname="localhost") as secure:
                self.assertIn(secure.version(), ("TLSv1.2", "TLSv1.3"))
                secure.sendall(b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n")
                self.assertIn(b"200 OK", secure.recv(4096))

    def proxy_app(self, allowlist):
        configure_proxy(self.app, {"DECLARACK_TRUSTED_PROXIES": allowlist})

        @self.app.get("/proxy")
        def proxy():
            response = self.app.json.response(
                secure=request.is_secure, remote=request.remote_addr,
                host=request.host, prefix=request.script_root,
            )
            response.set_cookie("session", "test", secure=request.is_secure)
            return response

        return self.app.test_client()

    def test_proxy_trust_ip_and_cidr_ipv4_ipv6(self):
        client = self.proxy_app("192.0.2.10, 198.51.100.0/24, 2001:db8::/32, ::1")
        for peer in ("192.0.2.10", "198.51.100.77", "2001:db8::10", "::1"):
            with self.subTest(peer=peer):
                response = client.get("/proxy", environ_overrides={"REMOTE_ADDR": peer}, headers={
                    "X-Forwarded-Proto": "http, https", "X-Forwarded-For": "203.0.113.1, 203.0.113.2",
                    "X-Forwarded-Host": "evil.example", "X-Forwarded-Port": "4444",
                    "X-Forwarded-Prefix": "/evil",
                })
                self.assertEqual(response.json, {
                    "secure": True, "remote": "203.0.113.2", "host": "localhost", "prefix": "",
                })
                self.assertIn("; Secure", response.headers["Set-Cookie"])

    def test_untrusted_or_invalid_peer_cannot_spoof_scheme_or_address(self):
        client = self.proxy_app("192.0.2.10,2001:db8::/32")
        for peer in ("192.0.2.11", "2001:db9::1", "not-an-ip", "", None):
            with self.subTest(peer=peer):
                response = client.get("/proxy", environ_overrides={"REMOTE_ADDR": peer}, headers={
                    "X-Forwarded-Proto": "https", "X-Forwarded-For": "192.0.2.10",
                })
                self.assertFalse(response.json["secure"])
                self.assertEqual(response.json["remote"], peer)
                self.assertNotIn("; Secure", response.headers["Set-Cookie"])

    def test_no_allowlist_trusts_no_headers_and_preserves_native_https(self):
        client = self.proxy_app("")
        for scheme in ("http", "https"):
            response = client.get("/proxy", base_url=f"{scheme}://localhost", headers={
                "X-Forwarded-Proto": "https" if scheme == "http" else "http",
                "X-Forwarded-For": "203.0.113.2",
            })
            self.assertEqual(response.json["secure"], scheme == "https")
            self.assertEqual(response.json["remote"], "127.0.0.1")
            self.assertEqual("; Secure" in response.headers["Set-Cookie"], scheme == "https")

    def test_trusted_proxy_without_forwarding_headers_preserves_request(self):
        client = self.proxy_app("127.0.0.1")
        response = client.get("/proxy")
        self.assertFalse(response.json["secure"])
        self.assertEqual(response.json["remote"], "127.0.0.1")

    def test_proxy_configuration_is_replaceable_and_invalid_entries_fail(self):
        original = self.app.wsgi_app
        configure_proxy(self.app, {"DECLARACK_TRUSTED_PROXIES": "127.0.0.1"})
        configure_proxy(self.app, {"DECLARACK_TRUSTED_PROXIES": "::1"})
        self.assertEqual(self.app.wsgi_app.app, original)
        wrapper = self.app.wsgi_app
        for value in ("localhost", "192.0.2.1,", "bad/24", "192.0.2.1/33", "https://proxy"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "DECLARACK_TRUSTED_PROXIES"):
                configure_proxy(self.app, {"DECLARACK_TRUSTED_PROXIES": value})
            self.assertIs(self.app.wsgi_app, wrapper)
        configure_proxy(self.app, {})
        self.assertEqual(self.app.wsgi_app, original)

    def test_proxy_forwarding_over_actual_http(self):
        self.proxy_app("127.0.0.1")
        port = self.start(create_server(self.app, self.data, {}))
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", "/proxy", headers={
            "X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.2",
        })
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertIn("; Secure", response.getheader("Set-Cookie"))
        self.assertIn(b'"secure":true', response.read())

    def test_startup_callable_stops_on_interrupt(self):
        with patch("backend.serving.create_server") as factory, patch("backend.serving.configure_proxy") as proxy:
            factory.side_effect = lambda *args: (proxy.assert_called_once_with(self.app) or factory.return_value)
            factory.return_value.start.side_effect = KeyboardInterrupt
            serve_application(self.app, self.data)
            factory.assert_called_once_with(self.app, self.data)
            factory.return_value.stop.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
