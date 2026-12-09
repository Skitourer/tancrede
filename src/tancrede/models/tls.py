"""TLS for gateways: the operating system's trust store, plus an optional CA file.

Company gateways often use certificates from an internal authority, installed in
the system store (Windows, macOS, Linux) but absent from certifi's public list.
Certificate verification is never disabled.
"""

from __future__ import annotations

import ssl
from pathlib import Path

import httpx
import truststore

from tancrede.domain.errors import ConfigError, ModelUnavailable

CERTIFICATE_MARKERS = ("CERTIFICATE_VERIFY_FAILED", "certificate verify failed")


def ssl_context(ca_bundle: Path | None = None) -> ssl.SSLContext:
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if ca_bundle is not None:
        if not ca_bundle.is_file():
            raise ConfigError("ca_bundle_missing", path=ca_bundle)
        try:
            context.load_verify_locations(cafile=ca_bundle)
        except ssl.SSLError:
            raise ConfigError("ca_bundle_invalid", path=ca_bundle) from None
    return context


def _is_certificate_error(exc: BaseException) -> bool:
    current: BaseException | None = exc
    while current is not None:
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if any(marker in str(current) for marker in CERTIFICATE_MARKERS):
            return True
        current = current.__cause__ or current.__context__
    return False


def connection_error(name: str, exc: httpx.HTTPError) -> ModelUnavailable:
    """`ModelUnavailable` naming the cause, without any request content."""
    if _is_certificate_error(exc):
        return ModelUnavailable("gateway_certificate", name=name)
    return ModelUnavailable("gateway_connection", name=name, error=type(exc).__name__)
