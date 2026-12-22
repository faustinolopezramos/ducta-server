"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_server.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.

SPDX-License-Identifier: Apache-2.0

JWT sessions: issuing, verifying, refreshing and revoking tokens (revocations in memory or
Redis, ``REVOCATION_REDIS_URL``), and hashing and checking passwords with bcrypt.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import uuid4

import bcrypt as _bcrypt
import jwt  # PyJWT
from jwt import ExpiredSignatureError
from jwt import InvalidTokenError as _JWTInvalidTokenError
from loguru import logger

from ducta_server.server.exceptions import ExpiredTokenError, InvalidTokenError

#: At most one log line a minute while Redis is unreachable (every request checks it).
_READ_ERROR_LOG_INTERVAL_SECONDS = 60.0


class AuthService:
    """Handles JWT lifecycle and password operations (basic login only)."""

    _TOKEN_TYPE_ACCESS = "access"

    def __init__(
        self,
        secret_key: str,
        algorithm: str = "HS256",
        access_token_expires_hours: int = 24,
        redis_url: Optional[str] = None,
    ) -> None:
        self._secret = secret_key
        self._algorithm = algorithm
        self._access_ttl = timedelta(hours=access_token_expires_hours)
        self._revoked: dict[str, datetime] = {}
        self._revoked_lock = threading.Lock()
        # Revocations Redis did not take (it was down): written again on its next answer,
        # so a logout reaches the other workers once Redis is back.
        self._pending_redis: dict[str, datetime] = {}
        self._last_read_error = 0.0
        self._redis = self._connect_redis(redis_url)

    @staticmethod
    def _connect_redis(redis_url: Optional[str]) -> Any:
        if not redis_url:
            return None
        try:
            import redis  # type: ignore[import-untyped]

            client = redis.Redis.from_url(redis_url, socket_timeout=2, socket_connect_timeout=2)
            client.ping()
            return client
        except Exception as exc:  # noqa: BLE001 - missing package, connection/auth errors
            logger.warning(
                "Token revocation: could not use Redis at the configured URL ({exc}); "
                "falling back to per-process revocation (logout will not propagate "
                "across workers or survive restarts).",
                exc=exc,
            )
            return None

    @staticmethod
    def _revocation_key(jti: str) -> str:
        return f"ducta:revoked:{jti}"

    @staticmethod
    def _bcrypt_bytes(plain: str) -> bytes:
        """Encode a password for bcrypt."""
        return plain.encode("utf-8")[:72]

    def hash_password(self, plain: str) -> str:
        """Return a bcrypt hash of *plain*."""
        return _bcrypt.hashpw(self._bcrypt_bytes(plain), _bcrypt.gensalt()).decode("utf-8")

    def verify_password(self, plain: str, hashed: str) -> bool:
        """Return True if *plain* matches the bcrypt *hashed* password. An account that
        signs in only through SSO (``!sso:…``) has no password that matches."""
        if hashed.startswith("!"):
            return False
        return _bcrypt.checkpw(self._bcrypt_bytes(plain), hashed.encode("utf-8"))

    def create_access_token(self, user_id: str, username: str, roles: list[str]) -> str:
        """Return a signed JWT access token."""
        now = datetime.now(tz=timezone.utc)
        payload = {
            "sub": user_id,
            "username": username,
            "roles": roles,
            "type": self._TOKEN_TYPE_ACCESS,
            "jti": str(uuid4()),
            "iat": now,
            "exp": now + self._access_ttl,
        }
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    @property
    def access_token_lifetime_seconds(self) -> int:
        return int(self._access_ttl.total_seconds())

    def decode_access_token(self, token: str) -> dict:
        """Decode and validate an access token."""
        try:
            payload = jwt.decode(token, self._secret, algorithms=[self._algorithm])
        except ExpiredSignatureError as exc:
            raise ExpiredTokenError("Token has expired") from exc
        except _JWTInvalidTokenError as exc:
            raise InvalidTokenError("Token is invalid or has been tampered with") from exc

        if payload.get("type") != self._TOKEN_TYPE_ACCESS:
            raise InvalidTokenError(
                f"Expected token type '{self._TOKEN_TYPE_ACCESS}', got '{payload.get('type')}'"
            )
        if self.is_revoked(payload.get("jti", "")):
            raise InvalidTokenError("Token has been revoked (logged out)")
        return payload

    def revoke_token(self, jti: str, expires_at: datetime) -> None:
        """Revoke a token by its ``jti`` — checked by every subsequent `decode_access_token`."""
        if not jti:
            return
        with self._revoked_lock:
            self._prune_expired_revocations_locked()
            self._revoked[jti] = expires_at
            if self._redis is not None:
                self._pending_redis[jti] = expires_at
        self._flush_pending_redis()

    def _flush_pending_redis(self) -> None:
        """Write to Redis the revocations it has not taken yet; keep them on a failure."""
        if self._redis is None:
            return
        with self._revoked_lock:
            pending = list(self._pending_redis.items())
        now = datetime.now(tz=timezone.utc)
        for jti, expires_at in pending:
            ttl = int((expires_at - now).total_seconds())
            try:
                if ttl > 0:
                    self._redis.setex(self._revocation_key(jti), ttl, "1")
            except Exception as exc:  # noqa: BLE001 - Redis down: retried on its next answer
                logger.warning(
                    "Token revocation: Redis write failed ({exc}); {n} logout(s) not yet "
                    "visible to other workers, retried when Redis answers",
                    exc=exc,
                    n=len(pending),
                )
                return
            with self._revoked_lock:
                self._pending_redis.pop(jti, None)

    def is_revoked(self, jti: str) -> bool:
        if not jti:
            return False
        with self._revoked_lock:
            if jti in self._revoked:
                return True
        if self._redis is not None:
            try:
                revoked = bool(self._redis.exists(self._revocation_key(jti)))
            except Exception as exc:  # noqa: BLE001 - Redis down: local list is all we have
                now = time.monotonic()
                if now - self._last_read_error >= _READ_ERROR_LOG_INTERVAL_SECONDS:
                    self._last_read_error = now
                    logger.error(
                        "Token revocation: Redis read failed ({exc}); only this worker's "
                        "logouts are honoured until it answers",
                        exc=exc,
                    )
                return False
            if self._pending_redis:
                self._flush_pending_redis()
            return revoked
        return False

    def _prune_expired_revocations_locked(self) -> None:
        now = datetime.now(tz=timezone.utc)
        expired = [jti for jti, exp in self._revoked.items() if exp <= now]
        for jti in expired:
            del self._revoked[jti]


_auth_service: Optional[AuthService] = None
_auth_service_lock = threading.Lock()


def get_auth_service() -> AuthService:
    """Return the module-level AuthService singleton (thread-safe)."""
    global _auth_service
    if _auth_service is None:
        with _auth_service_lock:
            if _auth_service is None:
                from ducta_server.server.config import get_settings

                s = get_settings()
                _auth_service = AuthService(
                    secret_key=s.jwt_secret_key,
                    algorithm=s.jwt_algorithm,
                    access_token_expires_hours=s.jwt_expiration_hours,
                    redis_url=s.revocation_redis_url or s.rate_limit_redis_url,
                )
    return _auth_service
