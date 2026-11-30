"""Unit Tests for Configuration, Error Envelope, and Logging Utilities."""

from app.core.config import get_settings
from app.core.errors import ErrorDetail, ErrorResponse, SlotUnavailableError
from app.core.logging import mask_pii


def test_settings_load_defaults():
    settings = get_settings()
    assert settings.APP_NAME == "Salon360 Platform"
    assert settings.DEFAULT_CURRENCY == "INR"
    assert settings.DEFAULT_TIMEZONE == "Asia/Kolkata"
    assert len(settings.allowed_origins_list) >= 1


def test_pii_masking():
    raw_message = "Customer john.doe@example.com phoned with +91-98765-43210 regarding booking"
    masked = mask_pii(raw_message)
    assert "john.doe@example.com" not in masked
    assert "j***@example.com" in masked
    assert "43210" in masked  # last digits preserved
    assert "+91-98765" not in masked


def test_error_envelope_structure():
    err = SlotUnavailableError(details={"staff_id": "test-staff-1"})
    response = ErrorResponse(
        error=ErrorDetail(
            code=err.code,
            message=err.message,
            details=err.details,
            request_id="req-123",
        )
    )
    dumped = response.model_dump()
    assert dumped["error"]["code"] == "SLOT_UNAVAILABLE"
    assert dumped["error"]["request_id"] == "req-123"
    assert dumped["error"]["details"]["staff_id"] == "test-staff-1"
