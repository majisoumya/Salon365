"""Customer Management Service: Centralized Profiles, Preferences, Consultation Notes and Consent Auditing."""

import uuid
from datetime import datetime
from typing import Dict, List, Optional, Set

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch, commit_and_invalidate, user_scope_key
from app.core.errors import AppException
from app.models.audit import AuditLog
from app.models.customer import Customer, CustomerNote, CustomerPreference
from app.models.staff import Staff
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.customer import (
    CustomerCreate,
    CustomerDetailResponse,
    CustomerLookupResponse,
    CustomerNoteCreate,
    CustomerNoteResponse,
    CustomerPreferenceSchema,
    CustomerSummaryResponse,
    CustomerUpdate,
    normalize_phone_e164,
)


class CustomerService:
    """Manages centralized client records, communication preferences, consent tracking, and staff notes."""

    @staticmethod
    def _get_user_accessible_branch_ids(user: UserSummary) -> Optional[Set[uuid.UUID]]:
        """Returns set of branch IDs the user is assigned to, or None if org-wide/owner."""
        if user.is_owner or "*" in user.permissions:
            return None
        branches = {r.branch_id for r in user.roles if r.branch_id is not None}
        if any(r.branch_id is None for r in user.roles):
            return None
        return branches

    # =========================================================================
    # CUSTOMER PROFILES & SEARCH
    # =========================================================================

    @staticmethod
    async def list_customers(
        db: AsyncSession,
        organization_id: uuid.UUID,
        search: Optional[str] = None,
        preferred_branch_id: Optional[uuid.UUID] = None,
        marketing_opt_in: Optional[bool] = None,
        gender: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        user: Optional[UserSummary] = None,
    ) -> List[CustomerSummaryResponse]:
        """Lists and searches customer profiles within the organization."""
        cache_key = (
            f"customers:list:{organization_id}:{user_scope_key(user)}:{search}:"
            f"{preferred_branch_id}:{marketing_opt_in}:{gender}:{limit}:{offset}"
        )

        async def _load() -> List[CustomerSummaryResponse]:
            return await CustomerService._query_customers(
                db=db,
                organization_id=organization_id,
                search=search,
                preferred_branch_id=preferred_branch_id,
                marketing_opt_in=marketing_opt_in,
                gender=gender,
                limit=limit,
                offset=offset,
            )

        return await cached_fetch(db, cache_key, 20.0, _load)

    @staticmethod
    async def _query_customers(
        db: AsyncSession,
        organization_id: uuid.UUID,
        search: Optional[str] = None,
        preferred_branch_id: Optional[uuid.UUID] = None,
        marketing_opt_in: Optional[bool] = None,
        gender: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[CustomerSummaryResponse]:
        stmt = (
            select(
                Customer,
                Branch.name.label("preferred_branch_name"),
                Staff.display_name.label("preferred_staff_name"),
                CustomerPreference.is_sensitive,
                CustomerPreference.allergies_sensitivities,
            )
            .outerjoin(Branch, Branch.id == Customer.preferred_branch_id)
            .outerjoin(Staff, Staff.id == Customer.preferred_staff_id)
            .outerjoin(CustomerPreference, CustomerPreference.customer_id == Customer.id)
            .where(
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
            )
        )

        if preferred_branch_id:
            stmt = stmt.where(Customer.preferred_branch_id == preferred_branch_id)
        if marketing_opt_in is not None:
            stmt = stmt.where(Customer.marketing_opt_in == marketing_opt_in)
        if gender:
            stmt = stmt.where(Customer.gender == gender)

        if search and search.strip():
            q = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                (func.lower(Customer.full_name).like(q))
                | (Customer.phone_e164.like(f"%{search.strip()}%"))
                | (func.lower(Customer.email).like(q))
            )

        stmt = stmt.order_by(Customer.created_at.desc()).limit(limit).offset(offset)
        res = await db.execute(stmt)

        items = []
        for cust, b_name, s_name, is_sens, allergies in res.all():
            items.append(
                CustomerSummaryResponse(
                    id=cust.id,
                    organization_id=cust.organization_id,
                    full_name=cust.full_name,
                    phone_e164=cust.phone_e164,
                    email=cust.email,
                    gender=cust.gender,
                    date_of_birth=cust.date_of_birth,
                    source=cust.source,
                    referral_code=cust.referral_code,
                    marketing_opt_in=cust.marketing_opt_in,
                    whatsapp_opt_in=cust.whatsapp_opt_in,
                    preferred_language=cust.preferred_language,
                    preferred_branch_id=cust.preferred_branch_id,
                    preferred_branch_name=b_name,
                    preferred_staff_id=cust.preferred_staff_id,
                    preferred_staff_name=s_name,
                    is_sensitive=bool(is_sens),
                    allergies_summary=allergies,
                    first_visit_at=cust.first_visit_at,
                    last_visit_at=cust.last_visit_at,
                    created_at=cust.created_at,
                    updated_at=cust.updated_at,
                )
            )
        return items

    @staticmethod
    async def get_customer(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        user: UserSummary,
    ) -> CustomerDetailResponse:
        """Fetches full customer profile, communication preferences, and staff consultation notes."""
        stmt = (
            select(Customer)
            .options(
                selectinload(Customer.preferences),
                selectinload(Customer.notes).selectinload(CustomerNote.author),
                selectinload(Customer.notes).selectinload(CustomerNote.branch),
            )
            .where(
                Customer.id == customer_id,
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
            )
        )
        res = await db.execute(stmt)
        cust = res.scalar_one_or_none()
        if not cust:
            raise AppException(status_code=404, message="Customer profile not found")

        # Access control for notes: Filter out branch-private notes belonging to branches the user cannot access
        allowed_branches = CustomerService._get_user_accessible_branch_ids(user)
        visible_notes: List[CustomerNoteResponse] = []
        for n in cust.notes:
            if n.visibility == "org" or allowed_branches is None or n.branch_id in allowed_branches:
                visible_notes.append(
                    CustomerNoteResponse(
                        id=n.id,
                        customer_id=n.customer_id,
                        branch_id=n.branch_id,
                        branch_name=n.branch.name if n.branch else None,
                        author_user_id=n.author_user_id,
                        author_name=n.author.full_name if n.author else None,
                        note=n.note,
                        visibility=n.visibility,
                        created_at=n.created_at,
                        updated_at=n.updated_at,
                    )
                )

        # Sort notes newest first
        visible_notes.sort(key=lambda x: x.created_at, reverse=True)

        pref_schema = None
        is_sens = False
        allergies = None
        if cust.preferences:
            pref_schema = CustomerPreferenceSchema.model_validate(cust.preferences)
            is_sens = cust.preferences.is_sensitive
            allergies = cust.preferences.allergies_sensitivities

        b_name = cust.preferred_branch.name if cust.preferred_branch else None
        s_name = cust.preferred_staff.display_name if cust.preferred_staff else None

        return CustomerDetailResponse(
            id=cust.id,
            organization_id=cust.organization_id,
            full_name=cust.full_name,
            phone_e164=cust.phone_e164,
            email=cust.email,
            gender=cust.gender,
            date_of_birth=cust.date_of_birth,
            source=cust.source,
            referral_code=cust.referral_code,
            marketing_opt_in=cust.marketing_opt_in,
            marketing_opt_in_at=cust.marketing_opt_in_at,
            marketing_opt_out_at=cust.marketing_opt_out_at,
            whatsapp_opt_in=cust.whatsapp_opt_in,
            preferred_language=cust.preferred_language,
            preferred_branch_id=cust.preferred_branch_id,
            preferred_branch_name=b_name,
            preferred_staff_id=cust.preferred_staff_id,
            preferred_staff_name=s_name,
            is_sensitive=is_sens,
            allergies_summary=allergies,
            first_visit_at=cust.first_visit_at,
            last_visit_at=cust.last_visit_at,
            preferences=pref_schema,
            notes=visible_notes,
            created_at=cust.created_at,
            updated_at=cust.updated_at,
        )

    # =========================================================================
    # FAST LOOKUP & DUPLICATE DETECTION
    # =========================================================================

    @staticmethod
    async def lookup_by_phone(
        db: AsyncSession,
        organization_id: uuid.UUID,
        raw_phone: str,
    ) -> Optional[CustomerLookupResponse]:
        """
        Looks up a customer by phone number with automatic E.164 normalization.
        Used for fast reception check-in, duplicate detection, and WhatsApp bot identification.
        """
        phone_e164 = normalize_phone_e164(raw_phone)
        stmt = (
            select(
                Customer,
                CustomerPreference.is_sensitive,
            )
            .outerjoin(CustomerPreference, CustomerPreference.customer_id == Customer.id)
            .where(
                Customer.organization_id == organization_id,
                Customer.phone_e164 == phone_e164,
                Customer.deleted_at.is_(None),
            )
        )
        res = await db.execute(stmt)
        row = res.first()
        if not row:
            return None
        cust, is_sens = row
        return CustomerLookupResponse(
            id=cust.id,
            full_name=cust.full_name,
            phone_e164=cust.phone_e164,
            email=cust.email,
            preferred_branch_id=cust.preferred_branch_id,
            preferred_staff_id=cust.preferred_staff_id,
            is_sensitive=bool(is_sens),
            last_visit_at=cust.last_visit_at,
        )

    # =========================================================================
    # CREATE, UPDATE & ARCHIVE
    # =========================================================================

    @staticmethod
    async def create_customer(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: CustomerCreate,
        user: UserSummary,
    ) -> CustomerSummaryResponse:
        """Creates a new customer profile with duplicate phone check and consent tracking."""
        # 1. Duplicate check by phone_e164 within organization
        dup_check = await db.execute(
            select(Customer.id, Customer.full_name).where(
                Customer.organization_id == organization_id,
                Customer.phone_e164 == data.phone_e164,
                Customer.deleted_at.is_(None),
            )
        )
        existing = dup_check.first()
        if existing:
            raise AppException(
                status_code=409,
                message=f"A customer with phone number '{data.phone_e164}' already exists ({existing[1]}).",
                details={"existing_customer_id": str(existing[0])},
            )

        now = datetime.utcnow()
        opt_in_at = now if data.marketing_opt_in else None

        customer = Customer(
            organization_id=organization_id,
            full_name=data.full_name.strip(),
            phone_e164=data.phone_e164,
            email=data.email,
            gender=data.gender,
            date_of_birth=data.date_of_birth,
            source=data.source,
            referral_code=data.referral_code.strip() if data.referral_code else None,
            marketing_opt_in=data.marketing_opt_in,
            marketing_opt_in_at=opt_in_at,
            marketing_opt_out_at=None,
            whatsapp_opt_in=data.whatsapp_opt_in,
            preferred_language=data.preferred_language,
            preferred_branch_id=data.preferred_branch_id,
            preferred_staff_id=data.preferred_staff_id,
        )
        db.add(customer)
        await db.flush()

        # Add preferences if provided
        is_sens = False
        allergies = None
        if data.preferences:
            pref = CustomerPreference(
                customer_id=customer.id,
                allergies_sensitivities=data.preferences.allergies_sensitivities,
                is_sensitive=data.preferences.is_sensitive,
                preferred_time_of_day=data.preferences.preferred_time_of_day,
                quiet_hours=data.preferences.quiet_hours,
                communication_channel=data.preferences.communication_channel,
            )
            db.add(pref)
            is_sens = pref.is_sensitive
            allergies = pref.allergies_sensitivities

        # Add initial note if provided
        if data.initial_note and data.initial_note.strip() and data.preferred_branch_id:
            note = CustomerNote(
                customer_id=customer.id,
                branch_id=data.preferred_branch_id,
                author_user_id=user.id,
                note=data.initial_note.strip(),
                visibility="branch",
            )
            db.add(note)

        # Audit log
        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=customer.preferred_branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="customer.created",
                entity_type="customers",
                entity_id=str(customer.id),
                after_state={
                    "full_name": customer.full_name,
                    "phone": customer.phone_e164,
                    "source": customer.source,
                    "marketing_opt_in": customer.marketing_opt_in,
                },
            )
        )

        await commit_and_invalidate(db, "customers:", "reports:")
        await db.refresh(customer)

        b_name = customer.preferred_branch.name if customer.preferred_branch else None
        s_name = customer.preferred_staff.display_name if customer.preferred_staff else None

        return CustomerSummaryResponse(
            id=customer.id,
            organization_id=customer.organization_id,
            full_name=customer.full_name,
            phone_e164=customer.phone_e164,
            email=customer.email,
            gender=customer.gender,
            date_of_birth=customer.date_of_birth,
            source=customer.source,
            referral_code=customer.referral_code,
            marketing_opt_in=customer.marketing_opt_in,
            whatsapp_opt_in=customer.whatsapp_opt_in,
            preferred_language=customer.preferred_language,
            preferred_branch_id=customer.preferred_branch_id,
            preferred_branch_name=b_name,
            preferred_staff_id=customer.preferred_staff_id,
            preferred_staff_name=s_name,
            is_sensitive=is_sens,
            allergies_summary=allergies,
            first_visit_at=customer.first_visit_at,
            last_visit_at=customer.last_visit_at,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )

    @staticmethod
    async def update_customer(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        data: CustomerUpdate,
        user: UserSummary,
    ) -> CustomerSummaryResponse:
        """Updates customer profile details and tracks marketing consent transitions."""
        stmt = select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == organization_id,
            Customer.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        cust = res.scalar_one_or_none()
        if not cust:
            raise AppException(status_code=404, message="Customer profile not found")

        # Duplicate check if phone changed
        if data.phone_e164 and data.phone_e164 != cust.phone_e164:
            dup_check = await db.execute(
                select(Customer.id, Customer.full_name).where(
                    Customer.organization_id == organization_id,
                    Customer.id != customer_id,
                    Customer.phone_e164 == data.phone_e164,
                    Customer.deleted_at.is_(None),
                )
            )
            existing = dup_check.first()
            if existing:
                raise AppException(
                    status_code=409,
                    message=f"Phone number '{data.phone_e164}' is already registered to {existing[1]}.",
                )
            cust.phone_e164 = data.phone_e164

        if data.full_name is not None:
            cust.full_name = data.full_name.strip()
        if data.email is not None:
            cust.email = data.email
        if data.gender is not None:
            cust.gender = data.gender
        if data.date_of_birth is not None:
            cust.date_of_birth = data.date_of_birth
        if data.source is not None:
            cust.source = data.source
        if data.referral_code is not None:
            cust.referral_code = data.referral_code.strip() if data.referral_code else None
        if data.whatsapp_opt_in is not None:
            cust.whatsapp_opt_in = data.whatsapp_opt_in
        if data.preferred_language is not None:
            cust.preferred_language = data.preferred_language
        if data.preferred_branch_id is not None:
            cust.preferred_branch_id = data.preferred_branch_id
        if data.preferred_staff_id is not None:
            cust.preferred_staff_id = data.preferred_staff_id

        # Consent transition tracking
        if data.marketing_opt_in is not None and data.marketing_opt_in != cust.marketing_opt_in:
            now = datetime.utcnow()
            if data.marketing_opt_in:
                cust.marketing_opt_in = True
                cust.marketing_opt_in_at = now
            else:
                cust.marketing_opt_in = False
                cust.marketing_opt_out_at = now

        cust.updated_at = datetime.utcnow()

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=cust.preferred_branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="customer.updated",
                entity_type="customers",
                entity_id=str(cust.id),
                after_state={"full_name": cust.full_name, "marketing_opt_in": cust.marketing_opt_in},
            )
        )

        await commit_and_invalidate(db, "customers:", "reports:")
        await db.refresh(cust)

        b_name = cust.preferred_branch.name if cust.preferred_branch else None
        s_name = cust.preferred_staff.display_name if cust.preferred_staff else None

        # Fetch sensitivity info
        pref_res = await db.execute(
            select(CustomerPreference).where(CustomerPreference.customer_id == cust.id)
        )
        pref = pref_res.scalar_one_or_none()
        is_sens = pref.is_sensitive if pref else False
        allergies = pref.allergies_sensitivities if pref else None

        return CustomerSummaryResponse(
            id=cust.id,
            organization_id=cust.organization_id,
            full_name=cust.full_name,
            phone_e164=cust.phone_e164,
            email=cust.email,
            gender=cust.gender,
            date_of_birth=cust.date_of_birth,
            source=cust.source,
            referral_code=cust.referral_code,
            marketing_opt_in=cust.marketing_opt_in,
            whatsapp_opt_in=cust.whatsapp_opt_in,
            preferred_language=cust.preferred_language,
            preferred_branch_id=cust.preferred_branch_id,
            preferred_branch_name=b_name,
            preferred_staff_id=cust.preferred_staff_id,
            preferred_staff_name=s_name,
            is_sensitive=is_sens,
            allergies_summary=allergies,
            first_visit_at=cust.first_visit_at,
            last_visit_at=cust.last_visit_at,
            created_at=cust.created_at,
            updated_at=cust.updated_at,
        )

    @staticmethod
    async def delete_customer(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        user: UserSummary,
    ) -> None:
        """Soft deletes customer profile while preserving appointments and financial logs."""
        stmt = select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == organization_id,
            Customer.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        cust = res.scalar_one_or_none()
        if not cust:
            raise AppException(status_code=404, message="Customer profile not found")

        cust.deleted_at = datetime.utcnow()
        cust.marketing_opt_in = False
        cust.whatsapp_opt_in = False

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=cust.preferred_branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="customer.archived",
                entity_type="customers",
                entity_id=str(cust.id),
                after_state={"full_name": cust.full_name, "soft_deleted": True},
            )
        )
        await commit_and_invalidate(db, "customers:", "reports:")

    # =========================================================================
    # PREFERENCES & NOTES
    # =========================================================================

    @staticmethod
    async def update_preferences(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        data: CustomerPreferenceSchema,
        user: UserSummary,
    ) -> CustomerPreferenceSchema:
        """Updates client preferences, quiet hours, and sensitivities."""
        cust_check = await db.execute(
            select(Customer.id).where(
                Customer.id == customer_id,
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
            )
        )
        if not cust_check.scalar_one_or_none():
            raise AppException(status_code=404, message="Customer not found")

        pref_res = await db.execute(
            select(CustomerPreference).where(CustomerPreference.customer_id == customer_id)
        )
        pref = pref_res.scalar_one_or_none()

        if pref:
            pref.allergies_sensitivities = data.allergies_sensitivities
            pref.is_sensitive = data.is_sensitive
            pref.preferred_time_of_day = data.preferred_time_of_day
            pref.quiet_hours = data.quiet_hours
            pref.communication_channel = data.communication_channel
            pref.updated_at = datetime.utcnow()
        else:
            pref = CustomerPreference(
                customer_id=customer_id,
                allergies_sensitivities=data.allergies_sensitivities,
                is_sensitive=data.is_sensitive,
                preferred_time_of_day=data.preferred_time_of_day,
                quiet_hours=data.quiet_hours,
                communication_channel=data.communication_channel,
            )
            db.add(pref)

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="customer_preferences.updated",
                entity_type="customer_preferences",
                entity_id=str(customer_id),
                after_state={"is_sensitive": pref.is_sensitive, "channel": pref.communication_channel},
            )
        )

        await commit_and_invalidate(db, "customers:", "reports:")
        await db.refresh(pref)
        return CustomerPreferenceSchema.model_validate(pref)

    @staticmethod
    async def create_note(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        data: CustomerNoteCreate,
        user: UserSummary,
    ) -> CustomerNoteResponse:
        """Adds a staff consultation note with visibility scope."""
        cust_check = await db.execute(
            select(Customer.id).where(
                Customer.id == customer_id,
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
            )
        )
        if not cust_check.scalar_one_or_none():
            raise AppException(status_code=404, message="Customer not found")

        # Verify branch belongs to organization
        b_res = await db.execute(
            select(Branch).where(
                Branch.id == data.branch_id,
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        branch = b_res.scalar_one_or_none()
        if not branch:
            raise AppException(status_code=404, message="Branch not found")

        note = CustomerNote(
            customer_id=customer_id,
            branch_id=data.branch_id,
            author_user_id=user.id,
            note=data.note.strip(),
            visibility=data.visibility,
        )
        db.add(note)
        await db.flush()

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=data.branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="customer_note.created",
                entity_type="customer_notes",
                entity_id=str(note.id),
                after_state={"customer_id": str(customer_id), "visibility": data.visibility},
            )
        )

        await commit_and_invalidate(db, "customers:", "reports:")
        await db.refresh(note)

        return CustomerNoteResponse(
            id=note.id,
            customer_id=note.customer_id,
            branch_id=note.branch_id,
            branch_name=branch.name,
            author_user_id=note.author_user_id,
            author_name=user.full_name,
            note=note.note,
            visibility=note.visibility,
            created_at=note.created_at,
            updated_at=note.updated_at,
        )
