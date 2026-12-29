import os
import tempfile
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import test_identity as auth
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.main import app
from app.modules.documents.search import Finding, Findings, Queries, candidates, fuse
from app.modules.documents.service import parse, split
from app.modules.documents.storage import LocalFiles


def pdf(label="Dental coverage includes fillings"):
    writer = PdfWriter()
    page = writer.add_blank_page(600, 800)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 30 740 Td ({label}) Tj ET".encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


class Unit(unittest.IsolatedAsyncioTestCase):
    def test_fusion(self):
        build = uuid4()
        _, chunks = split(parse(pdf()), build)
        self.assertEqual(fuse([chunks, chunks], build.hex), chunks)
        self.assertFalse(fuse([chunks], uuid4().hex))

    async def test_fallback(self):
        build = uuid4()
        _, chunks = split(parse(pdf()), build)
        state = SimpleNamespace(library_store=AsyncMock(), library_ranker=AsyncMock())
        state.library_store.asimilarity_search.return_value = chunks
        state.library_ranker.scored.side_effect = TimeoutError
        self.assertEqual(
            await candidates(state, ["fillings"], build.hex, 0.4), (chunks, True)
        )
        state.library_ranker.scored.side_effect = None
        state.library_ranker.scored.return_value = [(chunks[0], 0.15)]
        self.assertEqual(
            await candidates(state, ["fillings"], build.hex, 0.4), ([], False)
        )


@unittest.skipUnless(
    os.getenv("POLICYLENS_INTEGRATION") == "1", "requires PostgreSQL and Redis"
)
class Library(unittest.IsolatedAsyncioTestCase):
    account = auth.Identity.account
    asyncTearDown = auth.Identity.asyncTearDown

    async def asyncSetUp(self):
        await auth.Identity.asyncSetUp(self)
        app.state.security.chat_per_minute = 10
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        app.state.files = LocalFiles(root.name)
        self.store = app.state.library_store = MagicMock()
        self.store.add_documents.side_effect = lambda docs: list(range(len(docs)))
        self.store.client.has_collection.return_value = True
        self.store.delete.return_value = True

    async def test_versions(self):
        h, _, _ = await self.account()
        c = self.client
        f = {"file": ("plan.pdf", pdf(), "application/pdf")}
        self.assertEqual(
            (
                await c.post(
                    "documents", files={"file": ("bad.pdf", b"html")}, headers=h
                )
            ).status_code,
            422,
        )
        created = await c.post("documents", files=f, headers=h)
        self.assertEqual(created.status_code, 200, created.text)
        path = "documents/" + created.json()["id"]
        self.assertTrue(
            (await c.post("documents", files=f, headers=h)).json()["reused"]
        )
        self.store.add_documents.side_effect = RuntimeError("offline")
        f2 = {"file": ("v2.pdf", pdf("Replacement sample"), "application/pdf")}
        self.assertEqual(
            (await c.post(path + "/versions", files=f2, headers=h)).status_code, 503
        )
        self.assertEqual(
            (await c.get(path + "/download", headers=h)).content, f["file"][1]
        )
        self.store.add_documents.side_effect = lambda docs: list(range(len(docs)))
        self.assertEqual(
            (await c.post(path + "/versions", files=f2, headers=h)).status_code, 200
        )
        self.assertEqual(
            (await c.get(path + "/download?version=1", headers=h)).content, f["file"][1]
        )
        self.assertEqual(
            (await c.get(path + "/download", headers=h)).content, f2["file"][1]
        )
        self.assertEqual((await c.delete(path, headers=h)).status_code, 204)
        self.assertEqual((await c.get(path, headers=h)).status_code, 404)

    async def test_access_compare(self):
        a, _, uid = await self.account()
        b, _, _ = await self.account()
        c = self.client
        f = {"file": ("plan.pdf", pdf(), "application/pdf")}
        private = (await c.post("documents", headers=b, files=f)).json()["id"]
        await auth.one(
            "UPDATE users SET role='admin' WHERE id=:id RETURNING id", id=uid
        )
        for endpoint in ["", "/download"]:
            self.assertEqual(
                (await c.get("documents/" + private + endpoint, headers=a)).status_code,
                404,
            )
        self.assertEqual(
            (await c.delete("documents/" + private, headers=a)).status_code, 404
        )
        product = (
            await c.post(
                "admin/products",
                headers=a,
                json={"name": "Example", "insurer": "Test", "category": "medical"},
            )
        ).json()["id"]
        endpoint = f"admin/products/{product}/documents"
        self.assertEqual((await c.post(endpoint, headers=b, files=f)).status_code, 403)
        public = (await c.post(endpoint, headers=a, files=f)).json()["id"]
        self.assertNotEqual(private, public)
        self.assertEqual(
            (
                await c.post("documents/" + public + "/versions", headers=b, files=f)
            ).status_code,
            404,
        )
        q = dict(document_ids=[private, public], question="Cover fillings?")
        self.assertEqual(
            (await c.post("library/analyze", headers=a, json=q)).status_code, 404
        )
        docs = [call.args[0][0] for call in self.store.add_documents.call_args_list]

        async def retrieve(**kw):
            return [d for d in docs if d.metadata["build"] in kw["expr"]]

        self.store.asimilarity_search = retrieve
        app.state.library_ranker = AsyncMock()
        app.state.library_ranker.scored.side_effect = lambda q, docs, k: [
            (d, 0.9) for d in docs
        ]
        model = app.state.library_model = MagicMock()
        model.with_structured_output.return_value.ainvoke = AsyncMock(
            side_effect=[
                Queries(standalone="dental fillings", variants=["restorations"])
            ]
            + [
                Findings(
                    findings=[
                        Finding(source=0, quote="invented limit", summary="bad"),
                        Finding(source=0, quote="includes fillings", summary="ok"),
                    ]
                )
            ]
            * 2
        )
        answer = await c.post("library/analyze", headers=b, json=q)
        self.assertEqual(answer.status_code, 200, answer.text)
        results = answer.json()["results"]
        self.assertEqual([r["document_id"] for r in results], [private, public])
        for r in results:
            self.assertEqual(
                r["findings"],
                [{"summary": "ok", "quote": "includes fillings", "page": 1}],
            )
