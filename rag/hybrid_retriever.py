"""Hybrid retriever combining BM25 and Vector rankings via Reciprocal Rank Fusion (RRF)."""
from __future__ import annotations

from typing import Any

from rag.bm25_retriever import BM25Retriever
from rag.vector_retriever import VectorRetriever


class HybridRetriever:
    """Reciprocal Rank Fusion (RRF) over BM25 and Vector retrievers."""

    name = "hybrid"

    def __init__(self, chunks: list[dict[str, Any]], rrf_k: int = 60) -> None:
        self.bm25 = BM25Retriever(chunks)
        self.vector = VectorRetriever(chunks)
        self.rrf_k = rrf_k
        self.by_id = {c["chunk_id"]: c for c in chunks}

    def retrieve(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        n = len(self.by_id)
        bm25_hits = self.bm25.retrieve(query, top_k=n)
        vec_hits = self.vector.retrieve(query, top_k=n)

        scores: dict[str, float] = {cid: 0.0 for cid in self.by_id}
        bm25_raw: dict[str, float] = {}
        vec_raw: dict[str, float] = {}

        for rank, item in enumerate(bm25_hits, start=1):
            cid = item["chunk_id"]
            bm25_raw[cid] = item["score"]
            if item["score"] > 0:
                scores[cid] += 1.0 / (self.rrf_k + rank)

        for rank, item in enumerate(vec_hits, start=1):
            cid = item["chunk_id"]
            vec_raw[cid] = item["score"]
            if item["score"] > 0.05:
                scores[cid] += 1.0 / (self.rrf_k + rank)

        ordered = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
        return [
            {
                **self.by_id[cid],
                "score": round(sc, 5),
                "bm25_score": bm25_raw.get(cid, 0.0),
                "vector_score": vec_raw.get(cid, 0.0),
            }
            for cid, sc in ordered
        ]
