"""Register manually reviewed samples in an existing development database."""

import asyncio

from sqlalchemy import select

from app.core.config import APP_ROOT
from app.infra.database import AsyncSessionFactory, close_database
from app.modules.product.models import Product

BASE = "https://www.sunlife.ca/content/dam/sunlife/regional/canada/documents/cxo/"
SAMPLES = {
    "142002-142003-phi-standard-en-sample.pdf": "Standard",
    "142002-142003-phi-standard-sp-hospital-en-sample.pdf": "Standard with Semi-private Hospital and Dental",
}


async def main():
    for filename in SAMPLES:
        path = APP_ROOT / "data" / "kb" / filename
        if not path.exists() or not path.read_bytes().startswith(b"%PDF-"):
            raise ValueError(f"Review and save {BASE}{filename} to {path}")
    try:
        async with AsyncSessionFactory.begin() as session:
            for filename, name in SAMPLES.items():
                existing = await session.scalar(
                    select(Product.id).where(Product.clause_name == filename)
                )
                if existing is None:
                    session.add(
                        Product(
                            name=f"Personal Health Insurance - {name} (sample)",
                            category="medical",
                            insurer="Sun Life",
                            clause_name=filename,
                            description=f"Incomplete sample only. Verify the issued contract. {BASE}{filename}",
                        )
                    )
    finally:
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
