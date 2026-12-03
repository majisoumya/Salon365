"""Aggregate Router for API v1."""

from fastapi import APIRouter
from app.api.v1.auth import router as auth_router
from app.api.v1.health import router as health_router
from app.api.v1.roles import router as roles_router
from app.api.v1.users import router as users_router
from app.api.v1.audit import router as audit_router
from app.api.v1.branches import router as branches_router, public_router as public_branches_router
from app.api.v1.organizations import router as organizations_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.catalog import (
    categories_router,
    services_router,
    branch_services_router,
    service_prices_router,
    public_catalog_router,
)
from app.api.v1.staff import (
    branch_staff_router,
    staff_router,
    public_staff_router,
)
from app.api.v1.customers import router as customers_router
from app.api.v1.customer_portal import router as customer_portal_router
from app.api.v1.availability import router as availability_router
from app.api.v1.appointments import router as appointments_router
from app.api.v1.public_booking import router as public_booking_router
from app.api.v1.pricing import router as pricing_router
from app.api.v1.payments import router as payments_router
from app.api.v1.wallets import router as wallets_router
from app.api.v1.cancellations import router as cancellations_router
from app.api.v1.ai import ai_router
from app.api.v1.commissions import commissions_router
from app.api.v1.inventory import inventory_router
from app.api.v1.loyalty import loyalty_router
from app.api.v1.marketing import marketing_router
from app.api.v1.notifications import notifications_router
from app.api.v1.reports import reports_router
from app.api.v1.whatsapp import webhook_router as whatsapp_webhook_router, whatsapp_router

api_v1_router = APIRouter(prefix="/v1")
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(roles_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(branches_router)
api_v1_router.include_router(public_branches_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(dashboard_router)
api_v1_router.include_router(categories_router)
api_v1_router.include_router(services_router)
api_v1_router.include_router(branch_services_router)
api_v1_router.include_router(service_prices_router)
api_v1_router.include_router(public_catalog_router)
api_v1_router.include_router(branch_staff_router)
api_v1_router.include_router(staff_router)
api_v1_router.include_router(public_staff_router)
api_v1_router.include_router(customers_router)
api_v1_router.include_router(customer_portal_router)
api_v1_router.include_router(availability_router)
api_v1_router.include_router(appointments_router)
api_v1_router.include_router(public_booking_router)
api_v1_router.include_router(pricing_router)
api_v1_router.include_router(payments_router)
api_v1_router.include_router(wallets_router)
api_v1_router.include_router(cancellations_router)
api_v1_router.include_router(whatsapp_webhook_router)
api_v1_router.include_router(whatsapp_router)
api_v1_router.include_router(notifications_router)
api_v1_router.include_router(marketing_router)
api_v1_router.include_router(loyalty_router)
api_v1_router.include_router(inventory_router)
api_v1_router.include_router(commissions_router)
api_v1_router.include_router(reports_router)
api_v1_router.include_router(ai_router)
