"""Initializes Step 25 inventory tables, triggers, and constraints."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models.inventory import (  # noqa: F401
    InventoryAlert,
    InventoryProduct,
    InventoryTransaction,
    ProductConsumption,
    ServiceProduct,
)

TRIGGER_SQL = [
    "DROP TRIGGER IF EXISTS trg_inv_products_updated_at ON inventory_products;",
    "CREATE TRIGGER trg_inv_products_updated_at BEFORE UPDATE ON inventory_products FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_inv_tx_updated_at ON inventory_transactions;",
    "CREATE TRIGGER trg_inv_tx_updated_at BEFORE UPDATE ON inventory_transactions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_service_products_updated_at ON service_products;",
    "CREATE TRIGGER trg_service_products_updated_at BEFORE UPDATE ON service_products FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_prod_cons_updated_at ON product_consumption;",
    "CREATE TRIGGER trg_prod_cons_updated_at BEFORE UPDATE ON product_consumption FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_inv_alerts_updated_at ON inventory_alerts;",
    "CREATE TRIGGER trg_inv_alerts_updated_at BEFORE UPDATE ON inventory_alerts FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                InventoryProduct.__table__,
                InventoryTransaction.__table__,
                ServiceProduct.__table__,
                ProductConsumption.__table__,
                InventoryAlert.__table__,
            ],
        )
        for stmt in TRIGGER_SQL:
            await conn.execute(text(stmt))
    await engine.dispose()
    print("Inventory tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
