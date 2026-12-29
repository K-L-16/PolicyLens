"""Conservative checks on explicit values. Not a semantic entailment test."""

import re
from decimal import Decimal

NUMBER = re.compile(
    r"(?P<currency>CAD\s*\$?|\$)?(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>%|percent\b|dollars?\b|CAD\b|days?\b|months?\b|years?\b)?",
    re.I,
)


def facts(text):
    for m in NUMBER.finditer(text):
        unit = (m["unit"] or "").lower().rstrip("s")
        if unit == "percent":
            unit = "%"
        if unit in {"dollar", "cad"} or m["currency"]:
            unit = "money"
        yield Decimal(m["n"].replace(",", "")), unit


def supported(statement, quotes):
    available = set(facts(" ".join(quotes)))
    return all(
        (n, u) in available or (not u and any(v == n for v, _ in available))
        for n, u in facts(statement)
    )


def report(out, evidence, documents, task):
    refs = list(dict.fromkeys(out.sources))
    if any(i < 0 or i >= len(evidence) for i in refs):
        return None
    cited = [evidence[i] for i in refs]
    if task == "comparison":
        missing = set(documents) - {e["document"] for e in cited}
        if missing or len(documents) < 2:
            return dict(
                text="Comparison incomplete. Each selected policy needs a cited passage. No ranking is available.",
                sources=[],
            )
    if not refs and task != "recommendation":
        return None
    if not supported(out.text, [e["quote"] for e in cited]):
        return None
    return dict(text=out.text, sources=refs)
