"""MODULE: trust
GOAL: Let the driver verify a hosted graph on Windows without a prepared shell.
BUSINESS CONTEXT: Windows downloads public root certificates only on demand, and Python's TLS never
    asks for them, so a valid hosted certificate is refused until somebody sets SSL_CERT_FILE.
ARCHITECTURE: Adds public authorities to a verifying TLS context; never loosens verification and
    never changes the process environment.
"""

from __future__ import annotations

from collections.abc import Mapping
import logging
import os
import ssl
import sys

logger = logging.getLogger(__name__)
_VERIFIED_SCHEMES = {"neo4j+s": "neo4j", "bolt+s": "bolt"}
_OWN_CERTIFICATES = ("SSL_CERT_FILE", "SSL_CERT_DIR")


def trusted_connection(
    uri: str, *, platform: str = sys.platform, env: Mapping[str, str] | None = None
) -> tuple[str, dict]:
    """Return the address and extra driver settings for a verified connection.

    The driver refuses a TLS context together with the ``+s`` schemes, so the plain scheme is
    returned only together with ``encrypted=True`` and a context that checks certificate and name.

    Args:
        uri: Configured database address.
        platform: Operating system identifier, as in ``sys.platform``.
        env: Environment mapping used instead of ``os.environ``.

    Returns:
        tuple[str, dict]: The unchanged address and no settings unless this is a hosted address on
        Windows without a certificate choice of the person's own.
    """
    environment = os.environ if env is None else env
    scheme, _, address = uri.partition("://")
    plain = _VERIFIED_SCHEMES.get(scheme.lower())
    if platform != "win32" or plain is None or any(environment.get(n) for n in _OWN_CERTIFICATES):
        return uri, {}
    try:
        import certifi
    except ImportError:
        logger.warning("certifi is not installed; the hosted graph's certificate may be refused")
        return uri, {}
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # checks certificate and host name by default
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_default_certs()
    context.load_verify_locations(certifi.where())
    return f"{plain}://{address}", {"encrypted": True, "ssl_context": context}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-23 12:00 [main-session]: Add certifi's public authorities on Windows only; verification stays on. (#KM-400g-3)
