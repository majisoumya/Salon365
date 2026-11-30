"""Live Database Verification Script: Concurrency Race & GiST Exclusion Guarantee.

Tests concurrent attempts to book the same stylist and time slot simultaneously
on the live Supabase database engine, proving that:
1. Exactly ONE concurrent transaction succeeds and commits.
2. The competing transaction is rejected with SlotUnavailableError.
3. Zero double-bookings occur at the database engine level.
"""

import asyncio
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import delete, select
from app.db.session import get_engine, get_sessionmaker
from app.core.errors import SlotUnavailableError
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.catalog import BranchService
from app.models.customer import Customer
from app.models.staff import Staff
from app.models.tenancy import Branch
from app.schemas.appointment import AppointmentCreate, AppointmentServiceCreate
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.booking_service import BookingService


async def test_live_concurrency():
    session_factory = get_sessionmaker()

    async with session_factory() as db:
        # 1. Fetch real branch, service, stylist, customer
        b_res = await db.execute(select(Branch).where(Branch.code == "KOL01"))
        branch = b_res.scalar_one_or_none()
        if not branch:
            print("Branch CCU-01 not found.")
            return

        bs_res = await db.execute(select(BranchService).where(BranchService.branch_id == branch.id).limit(1))
        bs = bs_res.scalar_one_or_none()
        if not bs:
            print("No branch service found.")
            return

        staff_res = await db.execute(select(Staff).where(Staff.branch_id == branch.id, Staff.is_bookable == True).limit(1))
        stylist = staff_res.scalar_one_or_none()
        if not stylist:
            print("No bookable stylist found.")
            return

        cust_res = await db.execute(select(Customer).where(Customer.organization_id == branch.organization_id).limit(1))
        customer = cust_res.scalar_one_or_none()
        if not customer:
            print("No customer found.")
            return

        print(f"Testing on Branch: {branch.name} ({branch.id})")
        print(f"Service: {bs.service_id}, Stylist: {stylist.display_name} ({stylist.id})")
        print(f"Customer: {customer.full_name} ({customer.id})")

    # Target future test slot: 2026-12-20 at 14:00 UTC
    target_slot = datetime(2026, 12, 20, 14, 0, tzinfo=timezone.utc)

    user = UserSummary(
        id=uuid.uuid4(),
        email="receptionist@salon.com",
        full_name="Front Desk",
        organization_id=branch.organization_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="receptionist", branch_id=branch.id, permissions=["*"])],
        permissions=["*"],
    )

    req1 = AppointmentCreate(
        branch_id=branch.id,
        customer_id=customer.id,
        services=[
            AppointmentServiceCreate(
                service_id=bs.service_id,
                staff_id=stylist.id,
                starts_at=target_slot,
                duration_min=45,
            )
        ],
        notes="Concurrent Test Client 1",
    )

    req2 = AppointmentCreate(
        branch_id=branch.id,
        customer_id=customer.id,
        services=[
            AppointmentServiceCreate(
                service_id=bs.service_id,
                staff_id=stylist.id,
                starts_at=target_slot,  # Exactly identical time slot and stylist!
                duration_min=45,
            )
        ],
        notes="Concurrent Test Client 2",
    )

    print("\nExecuting two simultaneous booking transactions in parallel...")

    async def attempt_booking(req, name):
        async with session_factory() as sess:
            try:
                res = await BookingService.create_appointment(
                    db=sess,
                    organization_id=branch.organization_id,
                    data=req,
                    user=user,
                )
                print(f"[{name}] SUCCESS: Appointment booked with ID {res.id}")
                return ("success", res.id)
            except SlotUnavailableError as exc:
                print(f"[{name}] REJECTED AS EXPECTED: {exc.code} - {exc.message}")
                return ("conflict", str(exc))
            except Exception as exc:
                print(f"[{name}] UNEXPECTED ERROR: {type(exc).__name__}: {exc}")
                return ("error", str(exc))

    # Fire both concurrently!
    results = await asyncio.gather(
        attempt_booking(req1, "Transaction A"),
        attempt_booking(req2, "Transaction B"),
    )

    success_count = sum(1 for r, _ in results if r == "success")
    conflict_count = sum(1 for r, _ in results if r == "conflict")

    print(f"\nResults: {success_count} succeeded, {conflict_count} conflicted/rejected.")
    assert success_count == 1, f"Expected exactly 1 success, got {success_count}"
    assert conflict_count == 1, f"Expected exactly 1 conflict, got {conflict_count}"
    print("VERIFICATION PASSED: Database GiST exclusion constraint prevented double-booking under concurrent race condition!")

    # Clean up test appointment
    created_id = next(id_val for r, id_val in results if r == "success")
    async with session_factory() as sess:
        await sess.execute(delete(Appointment).where(Appointment.id == created_id))
        await sess.commit()
    print("Cleaned up test appointment record.")


if __name__ == "__main__":
    asyncio.run(test_live_concurrency())
