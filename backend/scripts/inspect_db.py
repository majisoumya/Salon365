import os
import sys
import asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.db.session import get_sessionmaker
from sqlalchemy import text

async def main():
    maker = get_sessionmaker()
    async with maker() as session:
        res = await session.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name"))
        rows = [r[0] for r in res.fetchall()]
        print("TABLES:")
        for r in rows:
            print(" -", r)

if __name__ == "__main__":
    asyncio.run(main())
