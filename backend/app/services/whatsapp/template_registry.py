"""Approved WhatsApp Template Registry & Parameter Validation (Section 16.4)."""

from typing import Any, Dict, List
from pydantic import BaseModel

from app.core.errors import AppException


class TemplateDefinition(BaseModel):
    key: str
    provider_name: str
    category: str  # Utility | Marketing | Authentication
    language_code: str = "en"
    required_params: List[str]
    description: str


TEMPLATE_REGISTRY: Dict[str, TemplateDefinition] = {
    "booking_confirmation": TemplateDefinition(
        key="booking_confirmation",
        provider_name="salon360_booking_confirmation",
        category="Utility",
        required_params=["customer_name", "service_name", "appointment_time", "branch_name"],
        description="Confirmed appointment summary with branch location and booking reference.",
    ),
    "payment_link": TemplateDefinition(
        key="payment_link",
        provider_name="salon360_payment_link",
        category="Utility",
        required_params=["customer_name", "amount", "payment_url"],
        description="Advance deposit payment link for pending_payment bookings.",
    ),
    "payment_verified": TemplateDefinition(
        key="payment_verified",
        provider_name="salon360_payment_verified",
        category="Utility",
        required_params=["customer_name", "amount", "service_name", "appointment_time"],
        description="Advance payment verified receipt and booking confirmation notice.",
    ),
    "payment_failed": TemplateDefinition(
        key="payment_failed",
        provider_name="salon360_payment_failed",
        category="Utility",
        required_params=["customer_name", "service_name", "failure_note"],
        description="Payment attempt failure notification with retry/desk guidance.",
    ),
    "booking_rescheduled": TemplateDefinition(
        key="booking_rescheduled",
        provider_name="salon360_booking_rescheduled",
        category="Utility",
        required_params=["customer_name", "service_name", "new_appointment_time", "branch_name"],
        description="Updated appointment confirmation after rescheduling.",
    ),
    "staff_escalation_alert": TemplateDefinition(
        key="staff_escalation_alert",
        provider_name="salon360_staff_escalation",
        category="Utility",
        required_params=["branch_name", "customer_phone", "reason", "summary"],
        description="Urgent WhatsApp escalation alert sent to configured branch staff phones.",
    ),
    "appointment_reminder_24h": TemplateDefinition(
        key="appointment_reminder_24h",
        provider_name="salon360_reminder_24h",
        category="Utility",
        required_params=["customer_name", "service_name", "appointment_time", "branch_name"],
        description="24-hour upcoming appointment reminder.",
    ),
    "appointment_reminder_2h": TemplateDefinition(
        key="appointment_reminder_2h",
        provider_name="salon360_reminder_2h",
        category="Utility",
        required_params=["customer_name", "service_name", "appointment_time"],
        description="2-hour upcoming appointment reminder.",
    ),
    "booking_cancelled": TemplateDefinition(
        key="booking_cancelled",
        provider_name="salon360_booking_cancelled",
        category="Utility",
        required_params=["customer_name", "appointment_time", "outcome_summary"],
        description="Cancellation outcome summary (wallet carry-forward, refund, or forfeit).",
    ),
    "wallet_expiry_reminder": TemplateDefinition(
        key="wallet_expiry_reminder",
        provider_name="salon360_wallet_expiry",
        category="Utility",
        required_params=["customer_name", "amount", "expiry_date"],
        description="Reminder that wallet credit balance expires soon.",
    ),
    "post_visit_followup": TemplateDefinition(
        key="post_visit_followup",
        provider_name="salon360_post_visit_followup",
        category="Utility",
        required_params=["customer_name", "branch_name"],
        description="Post-visit care instructions and feedback prompt.",
    ),
    "repeat_service_reminder": TemplateDefinition(
        key="repeat_service_reminder",
        provider_name="salon360_repeat_reminder",
        category="Marketing",
        required_params=["customer_name", "service_name"],
        description="Friendly nudge when a recurring treatment interval is due.",
    ),
    "inactive_winback": TemplateDefinition(
        key="inactive_winback",
        provider_name="salon360_winback_offer",
        category="Marketing",
        required_params=["customer_name", "offer_text"],
        description="Targeted win-back campaign for lapsed opted-in clients.",
    ),
    "birthday_offer": TemplateDefinition(
        key="birthday_offer",
        provider_name="salon360_birthday_offer",
        category="Marketing",
        required_params=["customer_name", "offer_text"],
        description="Birthday greeting with salon privilege offer.",
    ),
    "festive_offer": TemplateDefinition(
        key="festive_offer",
        provider_name="salon360_festive_offer",
        category="Marketing",
        required_params=["customer_name", "offer_text"],
        description="Seasonal festive campaign for opted-in clients.",
    ),
    "otp_login": TemplateDefinition(
        key="otp_login",
        provider_name="salon360_otp_login",
        category="Authentication",
        required_params=["otp_code"],
        description="One-time authentication code.",
    ),
    "daily_summary_owner": TemplateDefinition(
        key="daily_summary_owner",
        provider_name="salon360_owner_daily_summary",
        category="Utility",
        required_params=["date_label", "bookings_count", "revenue_total"],
        description="Scheduled morning/evening owner business summary outside 24h window.",
    ),
}


def list_registered_templates() -> List[TemplateDefinition]:
    return list(TEMPLATE_REGISTRY.values())


def get_template_definition(template_key: str) -> TemplateDefinition:
    tpl = TEMPLATE_REGISTRY.get(template_key)
    if not tpl:
        raise AppException(
            code="UNKNOWN_TEMPLATE",
            message=f"WhatsApp template key '{template_key}' is not registered.",
            status_code=400,
        )
    return tpl


def validate_and_build_components(
    template_key: str,
    variables: Dict[str, Any],
) -> tuple[TemplateDefinition, List[Dict[str, Any]]]:
    """
    Validates required template variables and builds Meta Cloud API body components
    in exact parameter order so missing variables fail fast before API dispatch.
    """
    tpl = get_template_definition(template_key)
    missing = [
        p for p in tpl.required_params if variables.get(p) is None or str(variables.get(p)).strip() == ""
    ]
    if missing:
        raise AppException(
            code="MISSING_TEMPLATE_PARAMS",
            message=f"Missing required template parameters for '{template_key}': {', '.join(missing)}",
            status_code=400,
        )

    body_params = [
        {"type": "text", "text": str(variables[p]).strip()}
        for p in tpl.required_params
    ]
    components = [{"type": "body", "parameters": body_params}] if body_params else []
    return tpl, components
