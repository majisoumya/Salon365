"""Password Reset OTP Challenge Service (Customer & Staff Domain-Isolated)."""

import asyncio
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import hmac
import logging
import secrets
import smtplib
import threading
import time
from typing import Dict, Optional, Tuple
import uuid

from jose import JWTError, jwt

from app.core.config import get_settings
from app.core.errors import AppException
from app.core.security import hash_token

logger = logging.getLogger(__name__)

_DUMMY_SUBJECT_ID = "00000000-0000-0000-0000-000000000000"


class PasswordResetService:
    """
    Issues and verifies short-lived, password-fingerprint-bound OTP challenges
    for password resets without requiring schema migrations.
    """

    _lock = threading.Lock()
    _attempt_counts: Dict[str, Tuple[int, float]] = {}
    _consumed_jtis: Dict[str, float] = {}

    @classmethod
    def reset_in_memory_state(cls) -> None:
        """Clears in-memory attempt and replay trackers (intended for unit tests)."""
        with cls._lock:
            cls._attempt_counts.clear()
            cls._consumed_jtis.clear()

    @classmethod
    def _prune_locked(cls, now_ts: float) -> None:
        expired_attempts = [k for k, (_, exp) in cls._attempt_counts.items() if exp <= now_ts]
        for k in expired_attempts:
            cls._attempt_counts.pop(k, None)
        expired_jtis = [k for k, exp in cls._consumed_jtis.items() if exp <= now_ts]
        for k in expired_jtis:
            cls._consumed_jtis.pop(k, None)

    @staticmethod
    def password_fingerprint(password_hash: Optional[str]) -> str:
        """Short hash prefix bound to current credential state so any reset invalidates prior tokens."""
        val = password_hash if isinstance(password_hash, str) and password_hash else "unset"
        return hash_token(val)[:16]

    @staticmethod
    def _send_smtp_email_sync(
        recipient_email: str,
        recipient_name: Optional[str],
        otp_code: str,
        ttl_minutes: int,
    ) -> bool:
        settings = get_settings()
        host = (settings.SMTP_HOST or "").strip()
        if not host:
            return False

        msg = EmailMessage()
        msg["Subject"] = f"{settings.APP_NAME} — Password Reset Code"
        msg["From"] = settings.EMAIL_FROM
        msg["To"] = recipient_email
        greeting = f"Hi {recipient_name}," if recipient_name else "Hello,"
        msg.set_content(
            f"{greeting}\n\n"
            f"Your password reset verification code is: {otp_code}\n\n"
            f"This code expires in {ttl_minutes} minute(s). If you did not request a reset, you can safely ignore this email.\n"
        )

        with smtplib.SMTP(host, settings.SMTP_PORT, timeout=8) as server:
            if settings.SMTP_USE_TLS and settings.SMTP_PORT != 1025:
                server.starttls()
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True

    @classmethod
    async def issue_challenge(
        cls,
        subject_id: Optional[str],
        org_id: Optional[str],
        token_type: str,
        current_password_hash: Optional[str],
        recipient_email: Optional[str] = None,
        recipient_name: Optional[str] = None,
    ) -> Dict[str, object]:
        """Creates a signed OTP reset challenge and dispatches code if SMTP is configured."""
        settings = get_settings()
        ttl_seconds = max(60, int(settings.OTP_TTL_SECONDS))
        now = datetime.now(timezone.utc)
        exp = now + timedelta(seconds=ttl_seconds)
        jti = str(uuid.uuid4())

        otp_code = f"{secrets.randbelow(900000) + 100000}"
        effective_sub = str(subject_id) if subject_id else _DUMMY_SUBJECT_ID
        pw_fp = cls.password_fingerprint(current_password_hash) if subject_id else "none"
        otp_hash = hash_token(f"{token_type}:{effective_sub}:{otp_code}")

        claims = {
            "sub": effective_sub,
            "org": str(org_id or ""),
            "typ": token_type,
            "jti": jti,
            "otp_hash": otp_hash,
            "pw_fp": pw_fp,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        challenge_token = jwt.encode(
            claims, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM
        )

        delivery_channel = "none"
        dev_otp: Optional[str] = None
        is_dev = settings.APP_ENV.lower() in {"development", "dev", "local", "test"}

        if subject_id:
            sent_smtp = False
            if recipient_email and (settings.SMTP_HOST or "").strip():
                try:
                    sent_smtp = await asyncio.to_thread(
                        cls._send_smtp_email_sync,
                        recipient_email,
                        recipient_name,
                        otp_code,
                        max(1, ttl_seconds // 60),
                    )
                except Exception as exc:
                    logger.warning("SMTP password reset delivery failed: %s", exc)
                    sent_smtp = False

            if sent_smtp:
                delivery_channel = "smtp"
            elif is_dev:
                delivery_channel = "dev_preview"
                dev_otp = otp_code

        return {
            "message": "If a matching account exists, a 6-digit verification code has been sent.",
            "challenge_token": challenge_token,
            "expires_in_seconds": ttl_seconds,
            "delivery_channel": delivery_channel,
            "dev_otp": dev_otp,
        }

    @classmethod
    def verify_challenge(
        cls,
        challenge_token: str,
        otp: str,
        expected_token_type: str,
    ) -> Tuple[str, str, str, int]:
        """Validates challenge token signature, OTP code, domain type, replay, and max attempts."""
        settings = get_settings()
        try:
            payload = jwt.decode(
                challenge_token,
                settings.JWT_SECRET,
                algorithms=[settings.JWT_ALGORITHM],
            )
        except JWTError:
            raise AppException(
                code="INVALID_RESET_TOKEN",
                message="Reset verification session has expired or is invalid. Please request a new code.",
                status_code=400,
            )

        if payload.get("typ") != expected_token_type:
            raise AppException(
                code="INVALID_RESET_TOKEN",
                message="Verification token is not valid for this account type.",
                status_code=400,
            )

        sub = str(payload.get("sub") or "")
        jti = str(payload.get("jti") or "")
        pw_fp = str(payload.get("pw_fp") or "")
        exp_ts = int(payload.get("exp") or int(time.time() + 300))
        now_ts = time.time()

        with cls._lock:
            cls._prune_locked(now_ts)
            if jti in cls._consumed_jtis:
                raise AppException(
                    code="RESET_TOKEN_ALREADY_USED",
                    message="This verification code has already been used. Please request a new one.",
                    status_code=400,
                )
            attempts, _ = cls._attempt_counts.get(jti, (0, float(exp_ts)))
            if attempts >= settings.OTP_MAX_ATTEMPTS:
                raise AppException(
                    code="TOO_MANY_OTP_ATTEMPTS",
                    message="Too many incorrect verification attempts. Please request a new code.",
                    status_code=429,
                )

        candidate_hash = hash_token(f"{expected_token_type}:{sub}:{otp.strip()}")
        expected_hash = str(payload.get("otp_hash") or "")
        is_dummy = sub == _DUMMY_SUBJECT_ID
        matches = (not is_dummy) and hmac.compare_digest(candidate_hash, expected_hash)

        if not matches:
            with cls._lock:
                cls._prune_locked(now_ts)
                prev_attempts, _ = cls._attempt_counts.get(jti, (0, float(exp_ts)))
                new_attempts = prev_attempts + 1
                cls._attempt_counts[jti] = (new_attempts, float(exp_ts))
                if new_attempts >= settings.OTP_MAX_ATTEMPTS:
                    raise AppException(
                        code="TOO_MANY_OTP_ATTEMPTS",
                        message="Too many incorrect verification attempts. Please request a new code.",
                        status_code=429,
                    )
            raise AppException(
                code="INVALID_OTP",
                message="Invalid verification code. Please check the 6-digit code and try again.",
                status_code=400,
            )

        return sub, pw_fp, jti, exp_ts

    @classmethod
    def assert_password_fingerprint(
        cls,
        current_password_hash: Optional[str],
        expected_fp: str,
    ) -> None:
        """Ensures the account password has not already changed since the challenge was issued."""
        actual_fp = cls.password_fingerprint(current_password_hash)
        if not hmac.compare_digest(actual_fp, expected_fp):
            raise AppException(
                code="RESET_TOKEN_ALREADY_USED",
                message="This verification session is no longer valid. Please request a new reset code.",
                status_code=400,
            )

    @classmethod
    def consume_jti(cls, jti: str, exp_ts: int) -> None:
        """Marks a challenge JTI as spent."""
        with cls._lock:
            cls._prune_locked(time.time())
            cls._consumed_jtis[jti] = float(exp_ts)
