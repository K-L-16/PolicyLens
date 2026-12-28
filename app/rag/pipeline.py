import asyncio
from pathlib import Path
from uuid import uuid4

from langchain_core.documents import Document
from langchain_milvus import Milvus
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

from app.core.config import APP_ROOT, settings
from app.infra.database import AsyncSessionFactory
from app.modules.product.models import Product
from app.rag.models import ParentChunk
from app.rag.repository import ParentChunkRepository


class RagPipeline:
    def __init__(self, vector_store: Milvus):

        self._docling = None
        self._markdown_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                ("#", "h1"),
                ("##", "h2"),
                ("###", "h3"),
                ("####", "h4"),
            ],
            strip_headers=True,
        )

        # 4. Initialize child chunk splitter
        self._child_splitter = RecursiveCharacterTextSplitter(
            chunk_size=500,
            chunk_overlap=50,
            separators=[
                "\n\n",
                "\n",
                "。",
                "；",
                ";",
                "，",
                ",",
                ". ",
                " ",
                "",
            ],
            keep_separator="end",
        )

        # 5. Initialize vector store
        self._vector_store = vector_store

    async def ingest(self, product: Product):

        # 1. Load and parse the PDF document
        file_path = APP_ROOT / "data" / "kb" / product.clause_name

        if not file_path.resolve().is_relative_to((APP_ROOT / "data/kb").resolve()):
            raise ValueError("Invalid policy path")
        markdown = await self._parse_document(file_path)

        # 2. Split into parent and child chunks
        parent_chunks, child_chunks = self._split_documents(
            markdown,
            product,
        )

        if not parent_chunks or not child_chunks:
            raise ValueError("No valid document chunks were generated")

        # 3. Save child chunks to Milvus
        await asyncio.to_thread(
            self._save_child_chunks,
            child_chunks,
            product,
        )

        # 4. Save parent chunks to PostgreSQL
        await self._save_parent_chunks(
            parent_chunks=parent_chunks,
            product=product,
        )

    async def _save_parent_chunks(
        self,
        parent_chunks: list[ParentChunk],
        product: Product,
    ):

        async with AsyncSessionFactory() as session, session.begin():
            repo = ParentChunkRepository(session)

            await repo.delete_by_product(product.id)

            repo.add_all(parent_chunks)

    def _save_child_chunks(
        self,
        child_chunks: list[Document],
        product: Product,
    ):

        # Delete existing child chunks
        store = self._vector_store
        if store.client.has_collection(store.collection_name) and not store.delete(
            expr=f"product_id == {product.id}"
        ):
            raise RuntimeError("Unable to replace existing vectors")

        # Embed and insert new child chunks
        self._vector_store.add_documents(child_chunks)

    async def _parse_document(
        self,
        file_path: Path,
    ) -> str:

        # 1. Validate file path
        if not file_path.is_file():
            raise FileNotFoundError(f"Document not found: {file_path}")

        with file_path.open("rb") as source:
            if source.read(5) != b"%PDF-":
                raise ValueError("Expected a PDF, not a download or sign-in page")
        if settings.rag.pdf_parser == "pypdf":
            return await asyncio.to_thread(self._read_pages, file_path)
        if self._docling is None:
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import (
                AcceleratorDevice,
                AcceleratorOptions,
                PdfPipelineOptions,
            )
            from docling.document_converter import (
                DocumentConverter,
                PdfFormatOption,
            )

            options = PdfPipelineOptions()
            options.accelerator_options = AcceleratorOptions(
                num_threads=settings.rag.docling_num_threads,
                device=AcceleratorDevice(settings.rag.docling_device),
            )
            self._docling = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(pipeline_options=options)
                }
            )
        result = await asyncio.to_thread(
            self._docling.convert,
            str(file_path),
        )

        # 3. Export parsed document to Markdown
        markdown = result.document.export_to_markdown()

        if not markdown.strip():
            raise ValueError("Docling returned empty Markdown content")

        return markdown

    @staticmethod
    def _read_pages(path):
        from pypdf import PdfReader

        pages = []
        for number, page in enumerate(PdfReader(path).pages, 1):
            body = page.extract_text().strip()
            if not body:
                raise ValueError(f"Page {number} needs visual review or OCR")
            pages.append(f"# PDF page {number}\n{body}")
        if not pages:
            raise ValueError("Empty document")
        return "\n\n".join(pages)

    def _split_documents(
        self,
        markdown: str,
        product: Product,
    ) -> tuple[list[ParentChunk], list[Document]]:

        # 1. Split Markdown into structural sections
        sections = self._markdown_splitter.split_text(markdown)

        parent_chunks: list[ParentChunk] = []
        child_chunks: list[Document] = []

        # 2. Process each parent section
        for section in sections:
            section_path = list(section.metadata.values())

            # 2.1 Create parent chunk
            parent = ParentChunk(
                id=uuid4(),
                product_id=product.id,
                content=section.page_content,
                section_path=section_path,
                clause_name=product.clause_name,
            )

            parent_chunks.append(parent)

            # 2.2 Establish parent-child relationship
            section.metadata = {
                "product_id": product.id,
                "parent_id": str(parent.id),
            }

            # 2.3 Split parent into child chunks
            children = self._child_splitter.split_documents([section])

            # 2.4 Add section path to each child chunk
            section_path_header = "\n".join(section_path)

            for child in children:
                if section_path_header:
                    child.page_content = section_path_header + "\n" + child.page_content

            child_chunks.extend(children)

        return parent_chunks, child_chunks
