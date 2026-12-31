"""Standard-library lexical baselines. Stable section IDs, scoped per policy."""

import json
import math
import re
import sqlite3
from collections import Counter
from statistics import mean

from .build import ROOT


def rows(name):
    return [
        json.loads(line)
        for line in (ROOT / "datasets" / f"{name}.jsonl").read_text().splitlines()
    ]


def corpus():
    result = {}
    for path in sorted((ROOT / "documents").glob("*.md")):
        for line in path.read_text().splitlines()[2:]:
            index, text = line.split(". ", 1)
            result[path.stem + ":" + index] = text
    return result


def metrics(gold, ranking, k=3):
    relevant = set(gold)
    if not relevant:
        raise ValueError("Abstention needs separate scoring")
    top = list(dict.fromkeys(ranking))[:k]
    hits = [i for i, x in enumerate(top, 1) if x in relevant]
    dcg = lambda ranks: sum(1 / math.log2(i + 1) for i in ranks)
    return [
        len(hits) / len(relevant),
        len(hits) / k,
        1 / hits[0] if hits else 0,
        dcg(hits) / dcg(range(1, min(k, len(relevant)) + 1)),
    ]


def terms(text):
    return re.findall("[a-z0-9]+", text.lower())


STOP_WORDS = frozenset(
    terms(
        "a an the and or to for how who what can do does my we is are in of with by "
        "at i it on if under will did this which from be as me each have has about "
        "much when there should would within during they that after before"
    )
)


class Index:
    def __init__(self, docs, *, english=False):
        self.db = sqlite3.connect(":memory:")
        self.english = english
        tokenizer = "porter unicode61" if english else "unicode61"
        self.db.execute(
            f"create virtual table docs using fts5(id UNINDEXED,body,tokenize='{tokenizer}')"
        )
        self.db.executemany("insert into docs values(?,?)", docs.items())
        self.docs = docs

    def rank(self, row, method):
        query = row["question"]
        if method == "expanded":
            query = row.get("previous", "") + " " + query
            for word, extra in [
                ("filling", "fillings"),
                ("deadline", "submit days"),
                ("paperwork", "receipt"),
                ("allowances", "allowance"),
                ("maximum", "limit"),
            ]:
                if word in query.lower():
                    query += " " + extra
        tokens = set(terms(query))
        keys = [k for k in self.docs if k.split(":")[0] in row["documents"]]
        if method == "overlap":
            scores = Counter(
                {k: len(tokens.intersection(terms(self.docs[k]))) for k in keys}
            )
            return [k for k, n in scores.most_common() if n]
        if not tokens:
            return []
        if self.english:
            tokens = tokens - STOP_WORDS or tokens
        match = " OR ".join('"' + t + '"' for t in sorted(tokens))
        return [
            k
            for (k,) in self.db.execute(
                "select id from docs where docs match ? order by bm25(docs),id",
                (match,),
            )
            if k in keys
        ]


def compare():
    idx = Index(corpus())
    results = []
    try:
        for split in ("dev", "test", "paraphrases"):
            if split == "paraphrases":
                samples = rows(split)
            else:
                samples = [
                    r for r in rows("policies") if r["gold"] and r["split"] == split
                ]
            for method in ["overlap", "bm25", "expanded"]:
                scores = [metrics(r["gold"], idx.rank(r, method)) for r in samples]
                results.append((split, len(samples), method, *map(mean, zip(*scores))))
    finally:
        idx.db.close()
    return results


if __name__ == "__main__":
    print(
        "# Synthetic retrieval benchmark\n\nMacro averages at K=3. Only answerable questions. No external models.\n"
    )
    print(
        "|Split|N|Method|Recall|Precision|MRR|NDCG|\n|---|---:|---|---:|---:|---:|---:|"
    )
    for s, n, m, *vals in compare():
        print(f"|{s}|{n}|{m}|" + "".join(f"{v:.4f}|" for v in vals))
