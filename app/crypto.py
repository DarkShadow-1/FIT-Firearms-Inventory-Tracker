"""Column-level encryption for serial numbers (Fernet / AES-128-CBC + HMAC)."""
import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from .config import settings

UNREADABLE = "[unreadable – wrong FIT_ENCRYPTION_KEY]"


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.encryption_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def key_fingerprint() -> str:
    """Short, non-secret fingerprint of the encryption key (to detect a changed key)."""
    return hashlib.sha256(b"fit-key-check:" + settings.encryption_key.encode("utf-8")).hexdigest()[:16]


def is_unreadable(value) -> bool:
    return isinstance(value, str) and value.strip().startswith("[unreadable")


def can_decrypt(token: str) -> bool:
    try:
        _fernet().decrypt(token.encode("ascii"))
        return True
    except (InvalidToken, ValueError):
        return False


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return UNREADABLE


class EncryptedString(TypeDecorator):
    """Stores text encrypted; reads it back decrypted."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or str(value).strip() == "":
            return None
        return encrypt(str(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return decrypt(value)
