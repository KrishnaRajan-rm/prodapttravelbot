"""Dense vector retriever using TF-IDF + TruncatedSVD LSA embeddings (offline-safe)."""
from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize


class VectorRetriever:
    """Dense LSA vector cosine-similarity retriever over clause chunks."""

    name = "vector"

    def __init__(self, chunks: list[dict[str, Any]], n_components: int = 12) -> None:
        self.chunks = chunks
        texts = [f"{c['clause_title']} {c['text']}" for c in chunks]
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        if texts:
            tfidf = self.vectorizer.fit_transform(texts)
            k = max(2, min(n_components, tfidf.shape[0] - 1, tfidf.shape[1] - 1))
            self.svd = TruncatedSVD(n_components=k, random_state=42)
            self.doc_vecs = normalize(self.svd.fit_transform(tfidf))
        else:
            self.svd = None
            self.doc_vecs = np.zeros((0, 2))

    def retrieve(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        if not self.chunks or self.svd is None:
            return []
        q_tfidf = self.vectorizer.transform([query])
        q_vec = normalize(self.svd.transform(q_tfidf))[0]
        sims = self.doc_vecs @ q_vec
        order = np.argsort(-sims)[:top_k]
        return [{**self.chunks[int(i)], "score": round(float(sims[int(i)]), 4)} for i in order]
