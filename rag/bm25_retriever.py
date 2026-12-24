"""Pure-Python Okapi BM25 retriever over supplier-term clauses."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "and", "or",
    "in", "on", "at", "for", "with", "if", "when", "what", "how", "does", "do",
    "can", "will", "this", "that", "it", "my", "by", "from", "as",
}


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


class BM25Retriever:
    """Okapi BM25 clause retriever."""

    name = "bm25"

    def __init__(self, chunks: list[dict[str, Any]], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.docs = [tokenize(f"{c['clause_title']} {c['text']}") for c in chunks]
        self.N = len(self.docs)
        self.avgdl = (sum(len(d) for d in self.docs) / self.N) if self.N else 1.0
        self.doc_freqs: Counter[str] = Counter()
        self.tf_list: list[Counter[str]] = []
        for d in self.docs:
            counts = Counter(d)
            self.tf_list.append(counts)
            for term in counts:
                self.doc_freqs[term] += 1

    def retrieve(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        q_tokens = tokenize(query)
        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, chunk in enumerate(self.chunks):
            tf = self.tf_list[idx]
            dl = len(self.docs[idx]) or 1
            score = 0.0
            for term in q_tokens:
                if term not in tf:
                    continue
                df = self.doc_freqs.get(term, 0)
                idf = math.log(1.0 + (self.N - df + 0.5) / (df + 0.5))
                freq = tf[term]
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                score += idf * (freq * (self.k1 + 1.0) / denom)
            scored.append((score, chunk))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [{**c, "score": round(s, 4)} for s, c in scored[:top_k]]
