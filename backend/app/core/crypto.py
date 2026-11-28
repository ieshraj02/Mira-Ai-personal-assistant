"""Symmetric encryption for third-party credentials stored in the integrations table."""

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings


class SecretBox:
    def __init__(self, settings: Settings) -> None:
        self._fernet = Fernet(settings.secret_encryption_key.get_secret_value().encode())

    def encrypt(self, data: dict[str, Any]) -> bytes:
        return self._fernet.encrypt(json.dumps(data).encode())

    def decrypt(self, token: bytes) -> dict[str, Any]:
        try:
            return json.loads(self._fernet.decrypt(token))
        except InvalidToken as exc:
            raise ValueError("credentials could not be decrypted (wrong key or corrupted)") from exc
