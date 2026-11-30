import os
import sys
import asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.db.session import get_engine

async def apply_sql(sql_file_path: str):
    engine = get_engine()
    with open(sql_file_path, "r", encoding="utf-8") as f:
        sql_content = f.read()

    print(f"Applying SQL file via raw asyncpg connection: {sql_file_path} ({len(sql_content)} bytes)...")
    async with engine.connect() as conn:
        # Extract underlying asyncpg connection and execute multi-statement SQL
        raw_conn = await conn.get_raw_connection()
        await raw_conn.driver_connection.execute(sql_content)
        await conn.commit()
    print("Migration applied successfully!")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python apply_sql.py <path_to_sql_file>")
        sys.exit(1)
    asyncio.run(apply_sql(sys.argv[1]))
