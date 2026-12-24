"""KM-400g-3: the hosted graph is reached on Windows without preparing certificates.

Verification must stay on. The effective TLS context is taken from the real driver, and a real
local TLS server with a self-signed certificate must still be refused.
"""

import shutil
import socket
import ssl
import subprocess
import threading

import pytest

from knowledge.adapters.connection.trust import trusted_connection

HOSTED = "neo4j+s://abc12345.databases.neo4j.io"


def _windows(uri=HOSTED, env=None):
    return trusted_connection(uri, platform="win32", env=env or {})


def test_windows_hosted_connection_verifies_with_added_public_authorities(monkeypatch):
    # covers: KM-400g-3
    # angle: criterion
    neo4j = pytest.importorskip("neo4j")
    certifi = pytest.importorskip("certifi")
    import knowledge.adapters.neo4j_backend as adapter

    monkeypatch.setattr(adapter, "trusted_connection", _windows)
    seen = {}
    real = neo4j.GraphDatabase.driver

    def spy(uri, **config):
        seen.update(config, uri=uri)
        return real(uri, **config)

    monkeypatch.setattr(neo4j.GraphDatabase, "driver", spy)
    backend = adapter.Neo4jBackend(HOSTED, "reader", "pw")
    try:
        assert backend.driver.encrypted is True
    finally:
        backend.driver.close()
    context = seen["ssl_context"]
    assert seen["encrypted"] is True
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname is True
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    public = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    public.load_verify_locations(certifi.where())
    system = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    system.load_default_certs()
    trusted = set(context.get_ca_certs(binary_form=True))
    assert set(public.get_ca_certs(binary_form=True)) <= trusted
    assert set(system.get_ca_certs(binary_form=True)) <= trusted, "the machine's own authorities were dropped"


def test_plain_scheme_never_travels_without_its_context():
    # covers: KM-400g-3
    # angle: discrimination
    pytest.importorskip("certifi")
    for scheme in ("neo4j", "bolt"):
        uri, config = _windows(f"{scheme}+s://graph.example.test:7687")
        assert uri == f"{scheme}://graph.example.test:7687"
        assert config["encrypted"] is True and config["ssl_context"].verify_mode is ssl.CERT_REQUIRED


@pytest.mark.skipif(shutil.which("openssl") is None, reason="needs the openssl command to make a certificate")
def test_untrusted_server_is_still_refused(tmp_path):
    # covers: KM-400g-3
    # angle: failure
    pytest.importorskip("certifi")
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-keyout", str(key),
         "-out", str(cert), "-subj", "//CN=localhost" if ssl.OPENSSL_VERSION and shutil.which("cygpath") else "/CN=localhost",
         "-addext", "subjectAltName=DNS:localhost"],
        check=True, capture_output=True,
    )
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert, key)
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(20)

    def serve():
        for _ in range(2):
            connection, _ = listener.accept()
            try:
                server_context.wrap_socket(connection, server_side=True).close()
            except OSError:
                connection.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()

    def connect(context):
        with socket.create_connection(listener.getsockname(), timeout=20) as raw:
            context.wrap_socket(raw, server_hostname="localhost").close()

    _, config = _windows()
    with pytest.raises(ssl.SSLCertVerificationError):
        connect(config["ssl_context"])
    control = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    control.load_verify_locations(cert)
    connect(control)  # the server itself works: only trust made the difference
    thread.join(20)
    listener.close()


@pytest.mark.parametrize(
    ("uri", "platform", "env"),
    [
        (HOSTED, "linux", {}),
        (HOSTED, "darwin", {}),
        ("bolt://localhost:7687", "win32", {}),
        ("neo4j://127.0.0.1:7687", "win32", {}),
        (HOSTED, "win32", {"SSL_CERT_FILE": "C:/company/ca.pem"}),
        (HOSTED, "win32", {"SSL_CERT_DIR": "C:/company"}),
    ],
)
def test_other_systems_local_graphs_and_own_certificate_files_are_untouched(uri, platform, env):
    # covers: KM-400g-3
    # angle: boundary
    assert trusted_connection(uri, platform=platform, env=env) == (uri, {})
