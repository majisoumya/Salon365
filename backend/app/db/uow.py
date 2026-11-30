"""Unit of Work Pattern for Explicit Atomic Transactions."""

from types import TracebackType
from typing import Optional, Type
from sqlalchemy.ext.asyncio import AsyncSession


class UnitOfWork:
    """Manages transactional scope and boundaries across multiple repositories."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def __aenter__(self) -> "UnitOfWork":
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        if exc_type is not None:
            await self.rollback()
        else:
            await self.commit()

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
