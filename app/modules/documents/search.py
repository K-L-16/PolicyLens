import asyncio, json, re
from collections import defaultdict
from uuid import UUID
import httpx
from cohere.core import ApiError
from fastapi import HTTPException
from pydantic import BaseModel, Field
from app.core.config import EnvSettings
from app.infra.database import AsyncSessionFactory
from .service import authorize, row


class Retrieval(EnvSettings):
    evidence_min_score: float = Field(default=0.35, ge=0, le=1)
    evidence_bytes: int = Field(default=12000, ge=2000, le=24000)


class Question(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=4)
    question: str = Field(min_length=1, max_length=900, pattern=r"\S")
    previous_question: str = Field(default="", max_length=900)


class Queries(BaseModel):
    standalone: str = Field(min_length=1, max_length=500)
    variants: list[str] = Field(max_length=2)


async def plan(model, q):
    result = await model.with_structured_output(Queries).ainvoke(
        [
            (
                "system",
                "Rewrite the current insurance question as a standalone retrieval query. Use the previous question only to resolve references. Add up to two short terminology variants only if useful. Do not answer.",
            ),
            (
                "human",
                json.dumps(dict(previous=q.previous_question, current=q.question)),
            ),
        ]
    )
    return list(
        dict.fromkeys(
            [result.standalone]
            + [v.strip()[:300] for v in result.variants if v.strip()]
        )
    )


def fuse(groups, build):
    scores = defaultdict(float)
    docs = {}
    for group in groups:
        seen = set()
        for rank, d in enumerate(group, 1):
            if d.metadata.get("build") != build:
                continue
            key = d.metadata["child"]
            if key in seen:
                continue
            seen.add(key)
            scores[key] += 1 / (60 + rank)
            docs[key] = d
    return [docs[k] for k in sorted(scores, key=scores.get, reverse=True)[:20]]


async def candidates(state, queries, build, threshold):
    async def search(query):
        return await state.library_store.asimilarity_search(
            query=query,
            k=20,
            expr=f'build == "{build}"',
            ranker_type="rrf",
            ranker_params={"k": 60},
        )

    hits = fuse(await asyncio.gather(*(search(q) for q in queries)), build)
    try:
        ranked = await asyncio.wait_for(
            state.library_ranker.scored(queries[0], hits, 12), timeout=12
        )
        return [d for d, score in ranked if score >= threshold], False
    except (TimeoutError, httpx.TransportError, ApiError) as exc:
        if isinstance(exc, ApiError) and exc.status_code not in {
            408,
            429,
            500,
            502,
            503,
            504,
        }:
            raise
        # Lower confidence path. Do not compare RRF scores with Cohere scores.
        terms = set(re.findall(r"[a-z]{5,}", queries[0].lower())) - {
            "about",
            "cover",
            "policy",
            "insurance",
            "which",
            "would",
            "compare",
            "coverage",
        }
        return [
            d
            for d in hits
            if terms.intersection(re.findall(r"[a-z]+", d.page_content.lower()))
        ][:5], True


async def versions(keys, u):
    if len(set(keys)) != len(keys):
        raise HTTPException(422, "Duplicate document")
    result = []
    async with AsyncSessionFactory() as db:
        for key in keys:
            await authorize(db, key, u)
            version = await row(
                db,
                "SELECT * FROM document_versions WHERE document_id=:key AND state='ready'",
                key=key,
            )
            if not version:
                raise HTTPException(409, "No ready version")
            result.append(version)
    return result


async def evidence(state, queries, v, budget, threshold):
    hits, degraded = await candidates(state, queries, v.build.hex, threshold)
    sources = []
    async with AsyncSessionFactory() as db:
        for section in dict.fromkeys(d.metadata["section"] for d in hits):
            item = await row(
                db,
                "SELECT page_no,body FROM document_sections WHERE build=:b AND section=:s",
                b=v.build,
                s=section,
            )
            if not item or not 1 <= item.page_no <= v.pages:
                continue
            cost = len(item.body.encode())
            if cost > budget:
                continue
            sources.append(
                dict(
                    document_id=v.document_id,
                    filename=v.filename,
                    version=v.version,
                    page=item.page_no,
                    text=item.body,
                )
            )
            budget -= cost
            if len(sources) == 4:
                break
    return sources, degraded
