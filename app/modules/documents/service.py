import asyncio
import hashlib
import logging
from io import BytesIO
from uuid import uuid4

from fastapi import HTTPException
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from sqlalchemy import text

from app.core.config import settings
from app.infra.database import AsyncSessionFactory

logger = logging.getLogger(__name__)


def docling_pages(data, count):
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        do_ocr=False,
        accelerator_options=AcceleratorOptions(
            num_threads=settings.rag.docling_num_threads,
            device=settings.rag.docling_device,
        ),
    )
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    result = converter.convert(DocumentStream(name="policy.pdf", stream=BytesIO(data)))
    return [result.document.export_to_markdown(page_no=i) for i in range(1, count + 1)]


def parse(data):
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(413, "12 MiB limit exceeded")
    try:
        if not data.startswith(b"%PDF-"):
            raise ValueError
        pdf = PdfReader(BytesIO(data))
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 150:
            raise ValueError
        pages = []
        raw = (
            docling_pages(data, len(pdf.pages))
            if settings.rag.pdf_parser == "docling"
            else (page.extract_text() for page in pdf.pages)
        )
        for text_page in raw:
            body = text_page.strip()
            if not body or len(body) > 40000 or "\x00" in body:
                raise ValueError
            pages.append(body)
        return pages
    except Exception as exc:
        raise HTTPException(
            422, "Use a readable text PDF with 1–150 non-empty pages"
        ) from exc


def split(pages, build):
    parents = []
    children = []
    large = RecursiveCharacterTextSplitter(chunk_size=1800, chunk_overlap=100)
    small = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)
    for page, body in enumerate(pages, 1):
        for part in large.split_text(body):
            section = len(parents)
            parents.append(dict(build=build, section=section, page=page, body=part))
            for child in small.split_text(part):
                children.append(
                    Document(
                        page_content=child,
                        metadata=dict(
                            build=build.hex, section=section, child=len(children)
                        ),
                    )
                )
    return parents, children


async def row(db, sql, **kw):
    return (await db.execute(text(sql), kw)).mappings().first()


async def authorize(db, key, u, write=False):
    d = await row(db, "SELECT * FROM documents WHERE id=:key", key=key)
    if d and (
        d.product_id is not None
        and (not write or u["role"] == "admin")
        or d.product_id is None
        and d.owner_id == u["id"]
    ):
        return d
    raise HTTPException(404, "Document not found")


async def lock(db, key):
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        dict(key=str(key)),
    )


async def ingest(state, u, data, name, key=None, product=None, force=False):
    pages = await asyncio.to_thread(parse, data)
    digest = hashlib.sha256(data).hexdigest()
    name = name.replace("\\", "/").split("/")[-1][:180] or "policy.pdf"
    build = uuid4()
    vid = uuid4()
    async with AsyncSessionFactory.begin() as db:
        if key:
            await lock(db, key)
            d = await authorize(db, key, u, True)
            product = d.product_id
        elif product is not None:
            if u["role"] != "admin" or not await row(
                db, "SELECT id FROM products WHERE id=:id", id=product
            ):
                raise HTTPException(404, "Product not found")
        if not key:
            await lock(db, f"{product or u['id']}:{digest}")
            prior = await row(
                db,
                """SELECT d.id FROM documents d JOIN document_versions v ON v.document_id=d.id
    WHERE v.digest=:digest AND ((d.owner_id=:uid AND d.product_id IS NULL AND CAST(:pid AS bigint) IS NULL) OR d.product_id=:pid)
    AND v.state IN ('ready','indexing','failed') LIMIT 1""",
                uid=u["id"],
                digest=digest,
                pid=product,
            )
            key = prior.id if prior else uuid4()
            await lock(db, key)
            if not prior:
                await db.execute(
                    text("INSERT INTO documents VALUES (:id,:uid,:pid,now())"),
                    dict(id=key, uid=u["id"], pid=product),
                )
            else:
                await authorize(db, key, u, True)
        last = await row(
            db,
            "SELECT *,created_at<now()-interval '15 minutes' AS stale FROM document_versions WHERE document_id=:id ORDER BY version DESC LIMIT 1",
            id=key,
        )
        if last and last.state == "indexing":
            if not last.stale:
                raise HTTPException(409, "Indexing already in progress")
            await db.execute(
                text("UPDATE document_versions SET state='failed' WHERE id=:id"),
                dict(id=last.id),
            )
        prior = await row(
            db,
            "SELECT version FROM document_versions WHERE document_id=:id AND digest=:digest AND state='ready'",
            id=key,
            digest=digest,
        )
        if prior and not force:
            return dict(id=key, version=prior.version, reused=True)
        version = last.version + 1 if last else 1
        await db.execute(
            text("""INSERT INTO document_versions(id,document_id,version,filename,digest,pages,state,build)
  VALUES(:id,:doc,:v,:name,:digest,:pages,'indexing',:build)"""),
            dict(
                id=vid,
                doc=key,
                v=version,
                name=name,
                digest=digest,
                pages=len(pages),
                build=build,
            ),
        )
    try:
        await asyncio.to_thread(state.files.put, vid, data)
        parents, children = split(pages, build)
        ids = await asyncio.to_thread(state.library_store.add_documents, children)
        if not children or len(ids) != len(children):
            raise ValueError("Incomplete index")
        async with AsyncSessionFactory.begin() as db:
            await lock(db, key)
            await authorize(db, key, u, True)
            if not await row(
                db,
                "SELECT id FROM document_versions WHERE id=:id AND state='indexing'",
                id=vid,
            ):
                raise ValueError("Superseded")
            await db.execute(
                text(
                    "INSERT INTO document_sections VALUES(:build,:section,:page,:body)"
                ),
                parents,
            )
            await db.execute(
                text(
                    "UPDATE document_versions SET state='archived' WHERE document_id=:id AND state='ready'"
                ),
                dict(id=key),
            )
            await db.execute(
                text("UPDATE document_versions SET state='ready' WHERE id=:id"),
                dict(id=vid),
            )
    except Exception as exc:
        logger.warning("Index failed for %s (%s)", vid, type(exc).__name__)
        async with AsyncSessionFactory.begin() as db:
            await db.execute(
                text(
                    "UPDATE document_versions SET state='failed' WHERE id=:id AND state='indexing'"
                ),
                dict(id=vid),
            )
        raise HTTPException(
            503, "Index unavailable. Retry the upload. Previous version preserved."
        ) from exc
    return dict(id=key, version=version, reused=False)
