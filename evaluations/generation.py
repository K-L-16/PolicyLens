"""Score cited answers. A copied passage can be authentic and still irrelevant."""

import re


def score(row, docs, answer, citations, abstain):
    gold = set(row["gold"])
    valid = [
        c
        for c in citations
        if c.get("id") in gold
        and c.get("quote", "").strip()
        and c["quote"] in docs[c["id"]]
    ]
    numbers = lambda text: set(re.findall(r"\b\d+(?:\.\d+)?%?", text))
    expected = numbers(" ".join(docs[k] for k in gold))
    return dict(
        abstention_correct=abstain == (not gold),
        citation_precision=len(valid) / len(citations) if citations else None,
        citation_recall=len({c["id"] for c in valid}) / len(gold) if gold else None,
        numeric_match=expected == numbers(answer) if expected else None,
    )


def faithfulness(verdicts):
    if not verdicts:
        return None
    return sum(v == "supported" for v in verdicts) / len(verdicts)
