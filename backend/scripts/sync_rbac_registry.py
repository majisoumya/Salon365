"""Safe RBAC Registry Sync & Baseline Drift Reporter.

Usage:
  python backend/scripts/sync_rbac_registry.py                # Upserts 30 permissions + user_permissions table, reports drift
  python backend/scripts/sync_rbac_registry.py --reconcile    # Also adds missing baseline permissions to system roles (never strips custom grants)
"""

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import selectinload

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.permissions import BASELINE_ROLE_PERMISSIONS, PERMISSION_REGISTRY
from app.db.base import Base
from app.db.session import get_engine, get_sessionmaker
from app.models.identity import Permission, Role, RolePermission, UserPermissionOverride


async def sync_rbac(reconcile_baseline: bool = False) -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[UserPermissionOverride.__table__],
        )

    sm = get_sessionmaker()
    async with sm() as db:
        existing = {p.code: p for p in (await db.execute(select(Permission))).scalars().all()}
        for pdef in PERMISSION_REGISTRY:
            if pdef.code in existing:
                existing[pdef.code].module = pdef.module
                existing[pdef.code].description = pdef.description
            else:
                perm = Permission(code=pdef.code, module=pdef.module, description=pdef.description)
                db.add(perm)
                existing[pdef.code] = perm
        await db.flush()

        roles = (
            await db.execute(
                select(Role).where(Role.is_system.is_(True)).options(selectinload(Role.permissions))
            )
        ).scalars().all()

        for role in roles:
            expected = BASELINE_ROLE_PERMISSIONS.get(role.name)
            if not expected:
                continue
            actual = {p.code for p in role.permissions}
            missing = sorted(expected - actual)
            extra = sorted(actual - expected)
            print(f"Role '{role.name}': db={len(actual)}, target={len(expected)}, missing={missing}, extra={extra}")
            if role.name == "owner" or reconcile_baseline:
                for code in missing:
                    db.add(RolePermission(role_id=role.id, permission_id=existing[code].id))

        await db.commit()
    await engine.dispose()
    print("RBAC registry sync complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reconcile", action="store_true", help="Add missing baseline permissions to system roles")
    args = parser.parse_args()
    asyncio.run(sync_rbac(reconcile_baseline=args.reconcile))
