"""Actual mutual TLS handshake with task-generated certificates and loopback only."""

import base64
import ipaddress
import json
import ssl
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from hermione.config import settings
from hermione.ingest.streams import teller_client


async def test_real_mutual_tls_keeps_server_verification_and_presents_client_certificate(
    tmp_path, monkeypatch
):
    root_key = ec.generate_private_key(ec.SECP256R1())
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Hermione test CA")])
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)

    def builder(subject, issuer, key, ca):
        return (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=ca,
                    crl_sign=ca,
                    encipher_only=None,
                    decipher_only=None,
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()),
                critical=False,
            )
        )

    root = builder(root_name, root_name, root_key, True).sign(root_key, hashes.SHA256())
    leaf = (
        builder(leaf_name, root_name, leaf_key, False)
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(
            x509.ExtendedKeyUsage(
                [ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]
            ),
            critical=False,
        )
        .sign(root_key, hashes.SHA256())
    )
    ca_path, cert_path, key_path = (
        tmp_path / value for value in ("ca.pem", "cert.pem", "key.pem")
    )
    ca_path.write_bytes(root.public_bytes(serialization.Encoding.PEM))
    cert_path.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        leaf_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    key_path.chmod(0o600)
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(
                (self.path, bool(self.connection.getpeercert()), self.headers.get("Authorization"))
            )
            data = json.dumps([]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    context.load_verify_locations(ca_path)
    context.verify_mode = ssl.CERT_REQUIRED
    # Hermione's truststore hook is a TLS-client wrapper. Use its underlying
    # stdlib context for the test server, keeping mutual verification required.
    server.socket = getattr(context, "_ctx", context).wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("SSL_CERT_FILE", str(ca_path))
    default_context = ssl.create_default_context

    def fixture_trust(*args, **kwargs):
        result = default_context(*args, **kwargs)
        result.load_verify_locations(ca_path)
        return result

    monkeypatch.setattr(ssl, "create_default_context", fixture_trust)
    monkeypatch.setattr(settings, "teller_application_id", "app_fixture")
    monkeypatch.setattr(settings, "teller_environment", "development")
    monkeypatch.setattr(settings, "teller_cert_path", str(cert_path))
    monkeypatch.setattr(settings, "teller_key_path", str(key_path))
    monkeypatch.setattr(teller_client, "BASE", f"https://127.0.0.1:{server.server_port}")
    try:
        client = teller_client.TellerClient("fixture-token")
        assert client._tls.check_hostname
        assert client._tls.verify_mode == ssl.CERT_REQUIRED
        assert await client.get_accounts() == []
        assert seen == [
            ("/accounts", True, "Basic " + base64.b64encode(b"fixture-token:").decode())
        ]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
