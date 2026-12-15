"""Service Catalogue Management Service: Categories, Services, Branch Overrides and Public Booking Catalog."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch, commit_and_invalidate
from app.core.errors import AppException
from app.models.audit import AuditLog
from app.models.catalog import BranchService, Service, ServiceCategory, ServicePrice
from app.models.staff import Staff, StaffService
from app.models.tenancy import Branch, Organization
from app.schemas.auth import UserSummary
from app.schemas.catalog import (
    BranchServiceConfig,
    BranchServiceResponse,
    CategoryCreate,
    CategoryResponse,
    CategoryUpdate,
    PublicBranchCatalogResponse,
    PublicCategoryCatalog,
    PublicServiceItem,
    ServiceCreate,
    ServicePriceCreate,
    ServicePriceResponse,
    ServiceResponse,
    ServiceUpdate,
)


class CatalogService:
    """Manages salon service categories, master catalogue items, branch configurations and pricing."""

    # =========================================================================
    # CATEGORIES
    # =========================================================================

    @staticmethod
    async def list_categories(
        db: AsyncSession,
        organization_id: uuid.UUID,
        active_only: bool = False,
    ) -> List[CategoryResponse]:
        """Lists service categories within an organization with service count."""
        cache_key = f"catalog:categories:{organization_id}:{active_only}"

        async def _load() -> List[CategoryResponse]:
            return await CatalogService._query_categories(db, organization_id, active_only)

        return await cached_fetch(db, cache_key, 45.0, _load)

    @staticmethod
    async def _query_categories(
        db: AsyncSession,
        organization_id: uuid.UUID,
        active_only: bool = False,
    ) -> List[CategoryResponse]:
        stmt = (
            select(
                ServiceCategory,
                func.count(Service.id).filter(
                    Service.deleted_at.is_(None),
                    Service.is_active.is_(True) if active_only else True,
                ).label("services_count"),
            )
            .outerjoin(Service, Service.category_id == ServiceCategory.id)
            .where(ServiceCategory.organization_id == organization_id)
        )

        if active_only:
            stmt = stmt.where(ServiceCategory.is_active.is_(True))

        stmt = stmt.group_by(ServiceCategory.id).order_by(
            ServiceCategory.sort_order.asc(), ServiceCategory.name.asc()
        )

        result = await db.execute(stmt)
        categories = []
        for cat, count in result.all():
            cat_dict = {
                "id": cat.id,
                "organization_id": cat.organization_id,
                "name": cat.name,
                "description": cat.description,
                "icon": cat.icon,
                "sort_order": cat.sort_order,
                "is_active": cat.is_active,
                "services_count": count or 0,
                "created_at": cat.created_at,
                "updated_at": cat.updated_at,
            }
            categories.append(CategoryResponse(**cat_dict))
        return categories

    @staticmethod
    async def get_category(
        db: AsyncSession,
        organization_id: uuid.UUID,
        category_id: uuid.UUID,
    ) -> ServiceCategory:
        """Fetches a single category by ID scoped to organization."""
        stmt = select(ServiceCategory).where(
            ServiceCategory.id == category_id,
            ServiceCategory.organization_id == organization_id,
        )
        result = await db.execute(stmt)
        category = result.scalar_one_or_none()
        if not category:
            raise AppException(status_code=404, message="Service category not found")
        return category

    @staticmethod
    async def create_category(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: CategoryCreate,
        user: UserSummary,
    ) -> CategoryResponse:
        """Creates a new service category for the organization."""
        # Check duplicate category name within organization
        dup_check = await db.execute(
            select(ServiceCategory.id).where(
                ServiceCategory.organization_id == organization_id,
                func.lower(ServiceCategory.name) == data.name.strip().lower(),
            )
        )
        if dup_check.scalar_one_or_none():
            raise AppException(
                status_code=409,
                message=f"A service category named '{data.name}' already exists in this organization.",
            )

        category = ServiceCategory(
            organization_id=organization_id,
            name=data.name.strip(),
            description=data.description.strip() if data.description else None,
            icon=data.icon.strip() if data.icon else "Sparkles",
            sort_order=data.sort_order,
            is_active=data.is_active,
        )
        db.add(category)
        await db.flush()

        # Audit log
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="category.created",
                entity_type="service_categories",
                entity_id=str(category.id),
                after_state={"name": category.name, "icon": category.icon},
            )
        )
        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")
        await db.refresh(category)

        return CategoryResponse(
            id=category.id,
            organization_id=category.organization_id,
            name=category.name,
            description=category.description,
            icon=category.icon,
            sort_order=category.sort_order,
            is_active=category.is_active,
            services_count=0,
            created_at=category.created_at,
            updated_at=category.updated_at,
        )

    @staticmethod
    async def update_category(
        db: AsyncSession,
        organization_id: uuid.UUID,
        category_id: uuid.UUID,
        data: CategoryUpdate,
        user: UserSummary,
    ) -> CategoryResponse:
        """Updates an existing service category."""
        category = await CatalogService.get_category(db, organization_id, category_id)

        if data.name and data.name.strip().lower() != category.name.lower():
            dup_check = await db.execute(
                select(ServiceCategory.id).where(
                    ServiceCategory.organization_id == organization_id,
                    ServiceCategory.id != category_id,
                    func.lower(ServiceCategory.name) == data.name.strip().lower(),
                )
            )
            if dup_check.scalar_one_or_none():
                raise AppException(
                    status_code=409,
                    message=f"Another category named '{data.name}' already exists.",
                )
            category.name = data.name.strip()

        if data.description is not None:
            category.description = data.description.strip() if data.description else None
        if data.icon is not None:
            category.icon = data.icon.strip()
        if data.sort_order is not None:
            category.sort_order = data.sort_order
        if data.is_active is not None:
            category.is_active = data.is_active

        category.updated_at = datetime.utcnow()

        # Audit log
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="category.updated",
                entity_type="service_categories",
                entity_id=str(category.id),
                after_state={"name": category.name, "is_active": category.is_active},
            )
        )
        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")
        await db.refresh(category)

        # Count services
        cnt_res = await db.execute(
            select(func.count(Service.id)).where(
                Service.category_id == category.id, Service.deleted_at.is_(None)
            )
        )
        count = cnt_res.scalar_one() or 0

        return CategoryResponse(
            id=category.id,
            organization_id=category.organization_id,
            name=category.name,
            description=category.description,
            icon=category.icon,
            sort_order=category.sort_order,
            is_active=category.is_active,
            services_count=count,
            created_at=category.created_at,
            updated_at=category.updated_at,
        )

    @staticmethod
    async def delete_category(
        db: AsyncSession,
        organization_id: uuid.UUID,
        category_id: uuid.UUID,
        user: UserSummary,
    ) -> None:
        """Deletes a category and unassigns linked services."""
        category = await CatalogService.get_category(db, organization_id, category_id)

        # Nullify category on associated services
        await db.execute(
            update(Service)
            .where(Service.category_id == category_id)
            .values(category_id=None, updated_at=datetime.utcnow())
        )

        await db.delete(category)

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="category.deleted",
                entity_type="service_categories",
                entity_id=str(category_id),
                after_state={"name": category.name},
            )
        )
        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")

    # =========================================================================
    # SERVICES
    # =========================================================================

    @staticmethod
    async def list_services(
        db: AsyncSession,
        organization_id: uuid.UUID,
        category_id: Optional[uuid.UUID] = None,
        branch_id: Optional[uuid.UUID] = None,
        is_active: Optional[bool] = None,
        search: Optional[str] = None,
        include_deleted: bool = False,
    ) -> List[ServiceResponse]:
        """Lists salon services within an organization with optional category, branch, and status filters."""
        cache_key = (
            f"catalog:services:{organization_id}:{category_id}:{branch_id}:"
            f"{is_active}:{search}:{include_deleted}"
        )

        async def _load() -> List[ServiceResponse]:
            return await CatalogService._query_services(
                db=db,
                organization_id=organization_id,
                category_id=category_id,
                branch_id=branch_id,
                is_active=is_active,
                search=search,
                include_deleted=include_deleted,
            )

        return await cached_fetch(db, cache_key, 45.0, _load)

    @staticmethod
    async def _query_services(
        db: AsyncSession,
        organization_id: uuid.UUID,
        category_id: Optional[uuid.UUID] = None,
        branch_id: Optional[uuid.UUID] = None,
        is_active: Optional[bool] = None,
        search: Optional[str] = None,
        include_deleted: bool = False,
    ) -> List[ServiceResponse]:
        stmt = (
            select(
                Service,
                ServiceCategory.name.label("category_name"),
                func.count(BranchService.id).filter(BranchService.is_active.is_(True)).label("branches_count"),
            )
            .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
            .outerjoin(BranchService, BranchService.service_id == Service.id)
            .where(Service.organization_id == organization_id)
        )

        if not include_deleted:
            stmt = stmt.where(Service.deleted_at.is_(None))

        if category_id:
            stmt = stmt.where(Service.category_id == category_id)

        if is_active is not None:
            stmt = stmt.where(Service.is_active == is_active)

        if search:
            search_term = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                (func.lower(Service.name).like(search_term))
                | (func.lower(Service.description).like(search_term))
            )

        if branch_id:
            # Filter only services enabled in this branch
            branch_sub = select(BranchService.service_id).where(
                BranchService.branch_id == branch_id,
                BranchService.is_active.is_(True),
            )
            stmt = stmt.where(Service.id.in_(branch_sub))

        stmt = stmt.group_by(Service.id, ServiceCategory.name).order_by(
            Service.sort_order.asc(), Service.name.asc()
        )

        result = await db.execute(stmt)
        services = []
        for srv, cat_name, b_count in result.all():
            srv_dict = {
                "id": srv.id,
                "organization_id": srv.organization_id,
                "category_id": srv.category_id,
                "category_name": cat_name,
                "name": srv.name,
                "description": srv.description,
                "default_duration_min": srv.default_duration_min,
                "default_price": srv.default_price,
                "image_urls": srv.image_urls or [],
                "is_active": srv.is_active,
                "requires_patch_test": srv.requires_patch_test,
                "repeat_interval_days": srv.repeat_interval_days,
                "sort_order": srv.sort_order,
                "branches_count": b_count or 0,
                "created_at": srv.created_at,
                "updated_at": srv.updated_at,
            }
            services.append(ServiceResponse(**srv_dict))
        return services

    @staticmethod
    async def get_service(
        db: AsyncSession,
        organization_id: uuid.UUID,
        service_id: uuid.UUID,
    ) -> Service:
        """Fetches a service by ID scoped to organization."""
        stmt = (
            select(Service)
            .options(
                selectinload(Service.category),
                selectinload(Service.branch_services).selectinload(BranchService.prices),
            )
            .where(
                Service.id == service_id,
                Service.organization_id == organization_id,
                Service.deleted_at.is_(None),
            )
        )
        result = await db.execute(stmt)
        service = result.scalar_one_or_none()
        if not service:
            raise AppException(status_code=404, message="Service not found")
        return service

    @staticmethod
    async def create_service(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: ServiceCreate,
        user: UserSummary,
    ) -> ServiceResponse:
        """Creates a new service in the catalogue with optional automatic branch assignment."""
        # Check duplicate name among active services
        dup = await db.execute(
            select(Service.id).where(
                Service.organization_id == organization_id,
                Service.deleted_at.is_(None),
                func.lower(Service.name) == data.name.strip().lower(),
            )
        )
        if dup.scalar_one_or_none():
            raise AppException(
                status_code=409,
                message=f"A service named '{data.name}' already exists in your catalogue.",
            )

        # Check category belongs to org if specified
        cat_name = None
        if data.category_id:
            cat = await db.execute(
                select(ServiceCategory).where(
                    ServiceCategory.id == data.category_id,
                    ServiceCategory.organization_id == organization_id,
                )
            )
            cat_obj = cat.scalar_one_or_none()
            if not cat_obj:
                raise AppException(
                    status_code=400, message="Selected category does not exist in this organization."
                )
            cat_name = cat_obj.name

        service = Service(
            organization_id=organization_id,
            category_id=data.category_id,
            name=data.name.strip(),
            description=data.description.strip() if data.description else None,
            default_duration_min=data.default_duration_min,
            default_price=data.default_price,
            image_urls=data.image_urls or [],
            is_active=data.is_active,
            requires_patch_test=data.requires_patch_test,
            repeat_interval_days=data.repeat_interval_days,
            sort_order=data.sort_order,
        )
        db.add(service)
        await db.flush()

        # If enable_in_all_branches is requested, create branch_service for all active branches
        branches_count = 0
        if data.enable_in_all_branches:
            branches_res = await db.execute(
                select(Branch.id).where(
                    Branch.organization_id == organization_id,
                    Branch.deleted_at.is_(None),
                    Branch.is_active.is_(True),
                )
            )
            branch_ids = [r[0] for r in branches_res.all()]
            for b_id in branch_ids:
                branch_svc = BranchService(
                    branch_id=b_id,
                    service_id=service.id,
                    duration_min=service.default_duration_min,
                    buffer_before_min=0,
                    buffer_after_min=10,
                    base_price=service.default_price,
                    advance_type="none",
                    advance_value=Decimal("0.00"),
                    is_active=True,
                )
                db.add(branch_svc)
                await db.flush()
                staff_ids_res = await db.execute(
                    select(Staff.id).where(
                        Staff.branch_id == b_id,
                        Staff.is_active == True,
                        Staff.is_bookable == True,
                    )
                )
                for s_id in staff_ids_res.scalars().all():
                    db.add(StaffService(staff_id=s_id, branch_service_id=branch_svc.id))
            branches_count = len(branch_ids)

        # Audit log
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="service.created",
                entity_type="services",
                entity_id=str(service.id),
                after_state={
                    "name": service.name,
                    "default_price": str(service.default_price),
                    "default_duration_min": service.default_duration_min,
                    "branches_enrolled": branches_count,
                },
            )
        )

        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")
        await db.refresh(service)

        return ServiceResponse(
            id=service.id,
            organization_id=service.organization_id,
            category_id=service.category_id,
            category_name=cat_name,
            name=service.name,
            description=service.description,
            default_duration_min=service.default_duration_min,
            default_price=service.default_price,
            image_urls=service.image_urls,
            is_active=service.is_active,
            requires_patch_test=service.requires_patch_test,
            repeat_interval_days=service.repeat_interval_days,
            sort_order=service.sort_order,
            branches_count=branches_count,
            created_at=service.created_at,
            updated_at=service.updated_at,
        )

    @staticmethod
    async def update_service(
        db: AsyncSession,
        organization_id: uuid.UUID,
        service_id: uuid.UUID,
        data: ServiceUpdate,
        user: UserSummary,
    ) -> ServiceResponse:
        """Updates service attributes and ensures safe modification without affecting historic records."""
        service = await CatalogService.get_service(db, organization_id, service_id)

        if data.name and data.name.strip().lower() != service.name.lower():
            dup = await db.execute(
                select(Service.id).where(
                    Service.organization_id == organization_id,
                    Service.id != service_id,
                    Service.deleted_at.is_(None),
                    func.lower(Service.name) == data.name.strip().lower(),
                )
            )
            if dup.scalar_one_or_none():
                raise AppException(
                    status_code=409,
                    message=f"Another service named '{data.name}' already exists in your catalogue.",
                )
            service.name = data.name.strip()

        if data.category_id is not None:
            if data.category_id:
                cat = await db.execute(
                    select(ServiceCategory.id).where(
                        ServiceCategory.id == data.category_id,
                        ServiceCategory.organization_id == organization_id,
                    )
                )
                if not cat.scalar_one_or_none():
                    raise AppException(
                        status_code=400, message="Selected category does not exist in this organization."
                    )
            service.category_id = data.category_id

        old_default_duration = service.default_duration_min
        old_default_price = service.default_price

        if data.description is not None:
            service.description = data.description.strip() if data.description else None
        if data.default_duration_min is not None:
            service.default_duration_min = data.default_duration_min
            if data.sync_branch_pricing or data.default_duration_min != old_default_duration:
                for bs in service.branch_services:
                    if data.sync_branch_pricing or bs.duration_min == old_default_duration:
                        bs.duration_min = data.default_duration_min
        if data.default_price is not None:
            service.default_price = data.default_price
            if data.sync_branch_pricing or data.default_price != old_default_price:
                for bs in service.branch_services:
                    if data.sync_branch_pricing or bs.base_price == old_default_price:
                        bs.base_price = data.default_price
        if data.image_urls is not None:
            service.image_urls = data.image_urls
        if data.is_active is not None:
            service.is_active = data.is_active
        if data.requires_patch_test is not None:
            service.requires_patch_test = data.requires_patch_test
        if data.repeat_interval_days is not None:
            service.repeat_interval_days = data.repeat_interval_days
        if data.sort_order is not None:
            service.sort_order = data.sort_order

        service.updated_at = datetime.utcnow()

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="service.updated",
                entity_type="services",
                entity_id=str(service.id),
                after_state={"name": service.name, "is_active": service.is_active},
            )
        )

        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")
        await db.refresh(service)

        cat_name = service.category.name if service.category else None
        b_count = len([b for b in service.branch_services if b.is_active])

        return ServiceResponse(
            id=service.id,
            organization_id=service.organization_id,
            category_id=service.category_id,
            category_name=cat_name,
            name=service.name,
            description=service.description,
            default_duration_min=service.default_duration_min,
            default_price=service.default_price,
            image_urls=service.image_urls,
            is_active=service.is_active,
            requires_patch_test=service.requires_patch_test,
            repeat_interval_days=service.repeat_interval_days,
            sort_order=service.sort_order,
            branches_count=b_count,
            created_at=service.created_at,
            updated_at=service.updated_at,
        )

    @staticmethod
    async def delete_service(
        db: AsyncSession,
        organization_id: uuid.UUID,
        service_id: uuid.UUID,
        user: UserSummary,
    ) -> None:
        """
        Soft deletes a service so that historic bookings, invoices and transactions
        remain completely intact and uncorrupted.
        """
        service = await CatalogService.get_service(db, organization_id, service_id)

        # Soft delete service
        service.deleted_at = datetime.utcnow()
        service.is_active = False

        # Deactivate all branch service associations
        await db.execute(
            update(BranchService)
            .where(BranchService.service_id == service_id)
            .values(is_active=False, updated_at=datetime.utcnow())
        )

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="service.archived",
                entity_type="services",
                entity_id=str(service.id),
                after_state={"name": service.name, "soft_deleted": True},
            )
        )
        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")

    # =========================================================================
    # BRANCH SERVICES CONFIGURATION
    # =========================================================================

    @staticmethod
    async def list_branch_services(
        db: AsyncSession,
        branch_id: uuid.UUID,
        organization_id: uuid.UUID,
        active_only: bool = False,
    ) -> List[BranchServiceResponse]:
        """Lists configured services for a specific salon branch."""
        cache_key = f"catalog:branch_services:{organization_id}:{branch_id}:{active_only}"

        async def _load() -> List[BranchServiceResponse]:
            return await CatalogService._query_branch_services(
                db=db, branch_id=branch_id, organization_id=organization_id, active_only=active_only
            )

        return await cached_fetch(db, cache_key, 45.0, _load)

    @staticmethod
    async def _query_branch_services(
        db: AsyncSession,
        branch_id: uuid.UUID,
        organization_id: uuid.UUID,
        active_only: bool = False,
    ) -> List[BranchServiceResponse]:
        # Verify branch belongs to organization
        branch = await db.execute(
            select(Branch).where(
                Branch.id == branch_id,
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        if not branch.scalar_one_or_none():
            raise AppException(status_code=404, message="Branch not found")

        stmt = (
            select(BranchService, Service, ServiceCategory.name.label("category_name"))
            .join(Service, Service.id == BranchService.service_id)
            .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
            .where(
                BranchService.branch_id == branch_id,
                Service.deleted_at.is_(None),
            )
        )
        if active_only:
            stmt = stmt.where(BranchService.is_active.is_(True), Service.is_active.is_(True))

        stmt = stmt.order_by(Service.sort_order.asc(), Service.name.asc())
        result = await db.execute(stmt)

        items = []
        for bs, srv, cat_name in result.all():
            items.append(
                BranchServiceResponse(
                    id=bs.id,
                    branch_id=bs.branch_id,
                    service_id=bs.service_id,
                    service_name=srv.name,
                    category_id=srv.category_id,
                    category_name=cat_name,
                    duration_min=bs.duration_min,
                    buffer_before_min=bs.buffer_before_min,
                    buffer_after_min=bs.buffer_after_min,
                    base_price=bs.base_price,
                    advance_type=bs.advance_type,
                    advance_value=bs.advance_value,
                    is_active=bs.is_active,
                    created_at=bs.created_at,
                    updated_at=bs.updated_at,
                )
            )
        return items

    @staticmethod
    async def configure_branch_service(
        db: AsyncSession,
        branch_id: uuid.UUID,
        service_id: uuid.UUID,
        organization_id: uuid.UUID,
        config: BranchServiceConfig,
        user: UserSummary,
    ) -> BranchServiceResponse:
        """
        Enables or updates branch-specific duration, price overrides, buffers, and advance rules.
        """
        # Ensure branch belongs to org
        b_res = await db.execute(
            select(Branch).where(
                Branch.id == branch_id,
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        branch = b_res.scalar_one_or_none()
        if not branch:
            raise AppException(status_code=404, message="Branch not found")

        # Ensure service belongs to org and is not deleted
        service = await CatalogService.get_service(db, organization_id, service_id)

        # Upsert branch_service
        bs_res = await db.execute(
            select(BranchService).where(
                BranchService.branch_id == branch_id,
                BranchService.service_id == service_id,
            )
        )
        bs = bs_res.scalar_one_or_none()

        duration = config.duration_min or service.default_duration_min
        price = config.base_price if config.base_price is not None else service.default_price

        if bs:
            bs.duration_min = duration
            bs.buffer_before_min = config.buffer_before_min
            bs.buffer_after_min = config.buffer_after_min
            bs.base_price = price
            bs.advance_type = config.advance_type
            bs.advance_value = config.advance_value
            bs.is_active = config.is_active
            bs.updated_at = datetime.utcnow()
        else:
            bs = BranchService(
                branch_id=branch_id,
                service_id=service_id,
                duration_min=duration,
                buffer_before_min=config.buffer_before_min,
                buffer_after_min=config.buffer_after_min,
                base_price=price,
                advance_type=config.advance_type,
                advance_value=config.advance_value,
                is_active=config.is_active,
            )
            db.add(bs)
            await db.flush()
            staff_ids_res = await db.execute(
                select(Staff.id).where(
                    Staff.branch_id == branch_id,
                    Staff.is_active == True,
                    Staff.is_bookable == True,
                )
            )
            for s_id in staff_ids_res.scalars().all():
                db.add(StaffService(staff_id=s_id, branch_service_id=bs.id))

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="branch_service.configured",
                entity_type="branch_services",
                entity_id=str(bs.id),
                after_state={
                    "branch_id": str(branch_id),
                    "service_id": str(service_id),
                    "duration_min": duration,
                    "base_price": str(price),
                    "advance_type": config.advance_type,
                    "is_active": config.is_active,
                },
            )
        )

        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")
        await db.refresh(bs)

        cat_name = service.category.name if service.category else None

        return BranchServiceResponse(
            id=bs.id,
            branch_id=bs.branch_id,
            service_id=bs.service_id,
            service_name=service.name,
            category_id=service.category_id,
            category_name=cat_name,
            duration_min=bs.duration_min,
            buffer_before_min=bs.buffer_before_min,
            buffer_after_min=bs.buffer_after_min,
            base_price=bs.base_price,
            advance_type=bs.advance_type,
            advance_value=bs.advance_value,
            is_active=bs.is_active,
            created_at=bs.created_at,
            updated_at=bs.updated_at,
        )

    # =========================================================================
    # SERVICE PRICE OVERRIDES
    # =========================================================================

    @staticmethod
    async def list_service_prices(
        db: AsyncSession,
        branch_service_id: uuid.UUID,
    ) -> List[ServicePriceResponse]:
        """Lists staff/seasonal price overrides for a branch service."""
        stmt = (
            select(ServicePrice)
            .where(ServicePrice.branch_service_id == branch_service_id)
            .order_by(ServicePrice.valid_from.desc())
        )
        res = await db.execute(stmt)
        return [ServicePriceResponse.model_validate(p) for p in res.scalars().all()]

    @staticmethod
    async def create_service_price(
        db: AsyncSession,
        branch_service_id: uuid.UUID,
        organization_id: uuid.UUID,
        data: ServicePriceCreate,
        user: UserSummary,
    ) -> ServicePriceResponse:
        """Adds a price override (e.g. senior stylist tier, holiday rate)."""
        # Ensure branch service exists
        bs = await db.execute(
            select(BranchService).where(BranchService.id == branch_service_id)
        )
        branch_service = bs.scalar_one_or_none()
        if not branch_service:
            raise AppException(status_code=404, message="Branch service not found")

        sp = ServicePrice(
            branch_service_id=branch_service_id,
            staff_id=data.staff_id,
            price=data.price,
            valid_from=data.valid_from or datetime.utcnow(),
            valid_to=data.valid_to,
        )
        db.add(sp)
        await db.flush()

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="service_price.created",
                entity_type="service_prices",
                entity_id=str(sp.id),
                after_state={
                    "branch_service_id": str(branch_service_id),
                    "price": str(data.price),
                    "staff_id": str(data.staff_id) if data.staff_id else None,
                },
            )
        )

        await commit_and_invalidate(db, "public:", "catalog:", "dashboard:", "pricing:", "availability:")
        await db.refresh(sp)
        return ServicePriceResponse.model_validate(sp)

    # =========================================================================
    # PUBLIC / WHATSAPP BOOKING CATALOG
    # =========================================================================

    @staticmethod
    async def get_public_catalog(
        db: AsyncSession,
        branch_identifier: str,
    ) -> PublicBranchCatalogResponse:
        """
        Public endpoint for WhatsApp Receptionist AI and Online Booking (60s TTL cached).
        Resolves branch by UUID or slug, and returns organized active categories
        and services with pricing, durations, buffer times, and advance rules.
        """
        from app.core.cache import cached_fetch

        async def _load() -> PublicBranchCatalogResponse:
            is_uuid = False
            parsed_uuid = None
            try:
                parsed_uuid = uuid.UUID(branch_identifier)
                is_uuid = True
            except ValueError:
                pass

            b_stmt = (
                select(Branch, Organization)
                .join(Organization, Organization.id == Branch.organization_id)
                .where(
                    (Branch.id == parsed_uuid) if is_uuid else (Branch.slug == branch_identifier),
                    Branch.deleted_at.is_(None),
                    Branch.is_active.is_(True),
                )
            )
            b_res = await db.execute(b_stmt)
            row = b_res.first()
            if not row:
                raise AppException(status_code=404, message="Branch not found or inactive")

            branch, org = row

            stmt = (
                select(
                    BranchService,
                    Service,
                    ServiceCategory,
                )
                .join(Service, Service.id == BranchService.service_id)
                .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
                .where(
                    BranchService.branch_id == branch.id,
                    BranchService.is_active.is_(True),
                    Service.is_active.is_(True),
                    Service.deleted_at.is_(None),
                )
                .order_by(
                    func.coalesce(ServiceCategory.sort_order, 999).asc(),
                    Service.sort_order.asc(),
                    Service.name.asc(),
                )
            )

            result = await db.execute(stmt)
            cat_map: Dict[uuid.UUID, Dict] = {}
            uncategorized_items: List[PublicServiceItem] = []
            total_services = 0

            for bs, srv, cat in result.all():
                total_services += 1
                item = PublicServiceItem(
                    service_id=srv.id,
                    branch_service_id=bs.id,
                    name=srv.name,
                    description=srv.description,
                    duration_min=bs.duration_min,
                    total_duration_min=bs.duration_min + bs.buffer_after_min,
                    base_price=bs.base_price,
                    advance_type=bs.advance_type,
                    advance_value=bs.advance_value,
                    requires_patch_test=srv.requires_patch_test,
                    repeat_interval_days=srv.repeat_interval_days,
                    image_urls=srv.image_urls or [],
                    category_id=cat.id if cat else None,
                    category_name=cat.name if cat else "General",
                )

                if cat:
                    if cat.id not in cat_map:
                        cat_map[cat.id] = {
                            "category_id": cat.id,
                            "name": cat.name,
                            "icon": cat.icon,
                            "description": cat.description,
                            "services": [],
                        }
                    cat_map[cat.id]["services"].append(item)
                else:
                    uncategorized_items.append(item)

            categories_list = [PublicCategoryCatalog(**c) for c in cat_map.values()]
            if uncategorized_items:
                categories_list.append(
                    PublicCategoryCatalog(
                        category_id=uuid.UUID("00000000-0000-0000-0000-000000000000"),
                        name="General Services",
                        icon="Sparkles",
                        description="Standard salon treatments",
                        services=uncategorized_items,
                    )
                )

            return PublicBranchCatalogResponse(
                branch_id=branch.id,
                branch_name=branch.name,
                currency=org.currency,
                total_services=total_services,
                categories=categories_list,
            )

        return await cached_fetch(db, f"public:catalog:{branch_identifier}", 60.0, _load)
