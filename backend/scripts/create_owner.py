"""CLI Utility to Create or Seed an Organization Owner Account."""

import asyncio
import sys
from pathlib import Path

# Add backend to sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from sqlalchemy import select
from app.db.session import get_sessionmaker
from app.core.security import hash_password
from app.models.tenancy import Organization, Branch
from app.models.identity import User, Role, UserBranchRole


async def create_owner_account(
    email: str = "owner@salon360.com",
    password: str = "SalonOwner@2026",
    full_name: str = "Rajesh Verma (Owner)",
    org_name: str = "Salon360 Flagship",
    org_slug: str = "flagship",
    branch_name: str = "Kolkata Flagship",
    branch_slug: str = "kolkata-flagship",
):
    session_factory = get_sessionmaker()
    async with session_factory() as db:
        print(f"Checking for existing organization '{org_slug}'...")
        res = await db.execute(select(Organization).where(Organization.slug == org_slug))
        org = res.scalar_one_or_none()

        if not org:
            org = Organization(
                name=org_name,
                legal_name=f"{org_name} Pvt Ltd",
                slug=org_slug,
                currency="INR",
                timezone="Asia/Kolkata",
            )
            db.add(org)
            await db.flush()
            print(f"Created Organization: {org.name} ({org.id})")

        print(f"Checking for existing branch '{branch_slug}'...")
        res = await db.execute(select(Branch).where(Branch.public_slug == branch_slug))
        branch = res.scalar_one_or_none()

        if not branch:
            branch = Branch(
                organization_id=org.id,
                name=branch_name,
                code="KOL01",
                address="101 Park Street, Central",
                city="Kolkata",
                phone="+91-98765-00001",
                public_slug=branch_slug,
            )
            db.add(branch)
            await db.flush()
            print(f"Created Branch: {branch.name} ({branch.id})")

        print(f"Checking for existing user '{email}'...")
        res = await db.execute(select(User).where(User.email == email.lower()))
        user = res.scalar_one_or_none()

        if not user:
            user = User(
                organization_id=org.id,
                email=email.lower(),
                phone="+91-98765-11111",
                password_hash=hash_password(password),
                full_name=full_name,
                is_active=True,
            )
            db.add(user)
            await db.flush()
            print(f"Created User: {user.email} ({user.id})")

            # Assign Owner role
            role_res = await db.execute(select(Role).where(Role.name == "owner"))
            role = role_res.scalar_one_or_none()
            if role:
                ubr = UserBranchRole(
                    user_id=user.id,
                    role_id=role.id,
                    branch_id=None,  # Global Org-wide
                )
                db.add(ubr)
                print(f"Assigned 'owner' role to {user.email}")

        await db.commit()
        print("\nOwner account is ready!")
        print(f"Email:    {email}")
        print(f"Password: {password}")


if __name__ == "__main__":
    asyncio.run(create_owner_account())
