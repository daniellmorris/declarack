"""Declarack's single-listener WSGI host.

``serve_application(app, data_directory)`` blocks until shutdown. TLS settings
can be inspected before startup with ``TLSSettings.from_environment()``; its
``enabled`` property identifies native TLS. After ``configure_proxy``, auth
can also use ``request.is_secure`` for cookies behind trusted HTTPS proxies.
Self-signed identity lives in <data_directory>/tls (normally /data/tls).
Certificates are loaded at startup, so replacement requires a restart. There is
no ACME, automatic renewal, redirect listener, or encrypted-key password prompt.
"""

import fcntl
import ipaddress
import os
import re
import signal
import ssl
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping

from cheroot.ssl.builtin import BuiltinSSLAdapter
from cheroot.wsgi import Server
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from werkzeug.middleware.proxy_fix import ProxyFix


class _TrustedProxy:
    """Apply exactly one forwarded hop only after checking the socket peer."""

    def __init__(self, app, networks):
        self.app = app
        self.networks = networks
        self.forwarded = ProxyFix(app, x_for=1, x_proto=1, x_host=0, x_port=0, x_prefix=0)

    def __call__(self, environ, start_response):
        try:
            peer = ipaddress.ip_address(environ.get("REMOTE_ADDR", ""))
        except ValueError:
            return self.app(environ, start_response)
        if any(peer in network for network in self.networks):
            return self.forwarded(environ, start_response)
        return self.app(environ, start_response)


def configure_proxy(app, environ: Mapping[str, str] | None = None):
    """Configure explicitly trusted immediate proxies; default to trusting none.

    DECLARACK_TRUSTED_PROXIES accepts comma-separated IPs and CIDRs (IPv4/IPv6).
    Invalid entries fail startup. Trusted proxies must overwrite or append their
    observed client address and scheme: ProxyFix consumes the rightmost value.
    Host, port and URL prefix are never taken from forwarded headers. Auth may
    use request.is_secure for Secure cookies and request.remote_addr for clients.
    Calling this again replaces this module's wrapper rather than stacking hops.
    """
    env = os.environ if environ is None else environ
    raw = env.get("DECLARACK_TRUSTED_PROXIES", "").strip()
    networks = []
    if raw:
        for entry in raw.split(","):
            try:
                networks.append(ipaddress.ip_network(entry.strip(), strict=False))
            except ValueError as error:
                raise ValueError("DECLARACK_TRUSTED_PROXIES must contain comma-separated IPs or CIDRs") from error
    original = app.wsgi_app
    if isinstance(original, _TrustedProxy):
        original = original.app
    app.wsgi_app = _TrustedProxy(original, tuple(networks)) if networks else original


@dataclass(frozen=True)
class TLSSettings:
    mode: str = "off"
    certificate: Path | None = None
    private_key: Path | None = None
    hosts: tuple[str, ...] = ("localhost", "127.0.0.1")

    @property
    def enabled(self):
        return self.mode != "off"

    @classmethod
    def from_environment(cls, environ: Mapping[str, str] | None = None):
        env = os.environ if environ is None else environ
        mode = env.get("DECLARACK_TLS", "off").strip().lower()
        if mode not in {"off", "files", "self-signed"}:
            raise ValueError("DECLARACK_TLS must be off, files, or self-signed")
        cert = env.get("DECLARACK_TLS_CERT_FILE", "").strip()
        key = env.get("DECLARACK_TLS_KEY_FILE", "").strip()
        if mode == "files" and not (cert and key):
            raise ValueError("TLS files mode requires DECLARACK_TLS_CERT_FILE and DECLARACK_TLS_KEY_FILE")
        if mode != "files" and (cert or key):
            raise ValueError("TLS certificate/key file settings require DECLARACK_TLS=files")
        hosts = ("localhost", "127.0.0.1")
        if mode == "self-signed":
            hosts = tuple(dict.fromkeys(env.get("DECLARACK_TLS_HOSTS", "localhost,127.0.0.1").split(",")))
            hosts = tuple(host.strip() for host in hosts)
            for host in hosts:
                _subject_name(host)
        return cls(mode, Path(cert) if cert else None, Path(key) if key else None, hosts)


def _subject_name(host):
    try:
        return x509.IPAddress(ipaddress.ip_address(host))
    except ValueError:
        try:
            name = host.encode("idna").decode("ascii")
        except UnicodeError as error:
            raise ValueError(f"Invalid TLS SAN host: {host!r}") from error
        labels = name.rstrip(".").split(".")
        if len(name) > 253 or any(
            not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
            for label in labels
        ):
            raise ValueError(f"Invalid TLS SAN host: {host!r}; supply DNS names or IP addresses")
        return x509.DNSName(name)


def _write_private_file(path, content):
    # A same-directory rename avoids exposing partially written PEM files.
    fd, temporary = tempfile.mkstemp(prefix=".tls-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _self_signed_files(data_directory, hosts):
    directory = Path(data_directory) / "tls"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    certificate, private_key = directory / "cert.pem", directory / "key.pem"
    # Serialize first startup across processes sharing the same data directory.
    fd = os.open(directory / ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if certificate.exists() != private_key.exists():
            raise ValueError(f"Incomplete persisted TLS pair in {directory}; restore or remove both files")
        if not certificate.exists():
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            now = datetime.now(timezone.utc)
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Declarack")])
            cert = (
                x509.CertificateBuilder()
                .subject_name(subject).issuer_name(subject).public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=5))
                .not_valid_after(now + timedelta(days=365))
                .add_extension(x509.SubjectAlternativeName([_subject_name(host) for host in hosts]), critical=False)
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                .sign(key, hashes.SHA256())
            )
            _write_private_file(private_key, key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ))
            _write_private_file(certificate, cert.public_bytes(serialization.Encoding.PEM))
        private_key.chmod(0o600)
        try:
            cert = x509.load_pem_x509_certificate(certificate.read_bytes())
            names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            if any(_subject_name(host) not in names for host in hosts):
                raise ValueError("Persisted TLS certificate does not cover DECLARACK_TLS_HOSTS; replace both TLS files")
        except (OSError, x509.ExtensionNotFound) as error:
            raise ValueError(f"Invalid persisted TLS certificate: {certificate}") from error
    return certificate, private_key


def _tls_adapter(certificate, private_key):
    try:
        cert = x509.load_pem_x509_certificate(Path(certificate).read_bytes())
        now = datetime.now(timezone.utc)
        if not cert.not_valid_before_utc <= now < cert.not_valid_after_utc:
            raise ValueError("TLS certificate is expired or not yet valid")
        # Reject missing, malformed, mismatched and encrypted keys before binding.
        # A password callback returning empty bytes prevents interactive prompts.
        adapter = BuiltinSSLAdapter(str(certificate), str(private_key), private_key_password=lambda: b"")
        adapter.context.minimum_version = ssl.TLSVersion.TLSv1_2
        return adapter
    except (OSError, ValueError) as error:
        raise ValueError(f"Invalid TLS certificate/key configuration: {error}") from error


def create_server(app, data_directory, environ: Mapping[str, str] | None = None):
    """Validate startup settings and return an unstarted Cheroot WSGI server."""
    env = os.environ if environ is None else environ
    tls = TLSSettings.from_environment(env)
    try:
        port = int(env.get("PORT", "8443" if tls.enabled else "8080"))
    except ValueError as error:
        raise ValueError("PORT must be an integer between 1 and 65535") from error
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be an integer between 1 and 65535")
    adapter = None
    if tls.enabled:
        paths = _self_signed_files(data_directory, tls.hosts) if tls.mode == "self-signed" else (tls.certificate, tls.private_key)
        adapter = _tls_adapter(*paths)
    server = Server((env.get("HOST", "127.0.0.1"), port), app, numthreads=8)
    server.max_request_body_size = 1024 * 1024
    server.ssl_adapter = adapter
    return server


def serve_application(app, data_directory):
    """Serve one HTTP or HTTPS listener; stop worker threads on process shutdown."""
    configure_proxy(app)
    server = create_server(app, data_directory)
    previous = None
    on_main_thread = threading.current_thread() is threading.main_thread()
    if on_main_thread:
        def terminate(signum, frame):
            raise SystemExit(0)
        previous = signal.signal(signal.SIGTERM, terminate)
    try:
        server.start()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        if on_main_thread:
            signal.signal(signal.SIGTERM, previous)
