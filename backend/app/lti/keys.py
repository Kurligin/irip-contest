import hashlib
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import PyJWK, PyJWKSet
from jwt.algorithms import RSAAlgorithm

from app.config import get_settings


@lru_cache
def tool_key() -> rsa.RSAPrivateKey:
    """Tool signing key; generated and saved (mode 600) on first use."""
    path = Path(get_settings().lti_private_key_path)
    if not path.name:
        raise RuntimeError("LTI_PRIVATE_KEY_PATH is not set")
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise RuntimeError(f"{path} is not an RSA private key")
        return key
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(pem)
    return key


def tool_kid() -> str:
    der = (
        tool_key()
        .public_key()
        .public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    return hashlib.sha256(der).hexdigest()[:16]


def tool_jwks() -> dict[str, list[dict[str, Any]]]:
    jwk = RSAAlgorithm.to_jwk(tool_key().public_key(), as_dict=True)
    jwk.update(kid=tool_kid(), alg="RS256", use="sig")
    return {"keys": [jwk]}


_platform_jwks: PyJWKSet | None = None


def reset_platform_jwks() -> None:
    global _platform_jwks
    _platform_jwks = None


def platform_key(kid: str) -> PyJWK:
    """Platform public key by kid; JWKS is cached, refetched on an unknown kid."""
    global _platform_jwks
    for refresh in (False, True):
        if _platform_jwks is None or refresh:
            response = httpx.get(get_settings().lti_jwks_url, timeout=10)
            response.raise_for_status()
            _platform_jwks = PyJWKSet.from_dict(response.json())
        for key in _platform_jwks.keys:
            if key.key_id == kid:
                return key
    raise KeyError(kid)
