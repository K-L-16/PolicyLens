"""Publish reviewed catalogue PDFs via the same versioned library as admin uploads."""

import argparse
import asyncio
from types import SimpleNamespace

from app.core.config import APP_ROOT
from app.infra.database import AsyncSessionFactory, close_database
from app.modules.auth import user
from app.modules.documents.service import ingest
from app.modules.documents.storage import files
from app.modules.product.service import ProductService
from app.rag.factory import close_vector_store, create_vector_store


async def main(admin_id):
    store = None
    try:
        owner = await user(admin_id)
        if owner["role"] != "admin":
            raise PermissionError("Active admin required")
        async with AsyncSessionFactory() as db:
            products = await ProductService(db).list_products()
        store = create_vector_store()
        state = SimpleNamespace(library_store=store, files=files())
        root = (APP_ROOT / "data" / "kb").resolve()
        for p in products:
            if not p.clause_name:
                continue
            path = (root / p.clause_name).resolve()
            if path.parent != root or path.suffix.lower() != ".pdf":
                raise ValueError("Invalid sample path")
            result = await ingest(
                state, owner, path.read_bytes(), path.name, product=p.id
            )
            print(p.id, result)
    finally:
        try:
            if store is not None:
                await close_vector_store(store)
        finally:
            await close_database()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--admin-id", required=True, type=int)
    asyncio.run(main(args.parse_args().admin_id))
