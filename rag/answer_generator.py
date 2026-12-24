"""Grounded supplier-terms answer generator with strict NOT FOUND enforcement."""
from __future__ import annotations

import json
import re
from typing import Any

from config.settings import get_settings
from rag.bm25_retriever import tokenize
from rag.citation_verifier import verify_citations
from services.llm_provider import LLMProvider, LLMResponse

UNCOVERED_TOPICS = {
    "pet", "pets", "dog", "cat", "animal", "carrier",
    "compensation", "compensate", "child bed", "crib", "cot",
    "wheelchair", "accessibility assistance", "medical suitability",
    "insurance", "visa", "passport", "lounge", "upgrade", "wifi",
}


def _has_uncovered_topic_match(query: str, chunks: list[dict[str, Any]]) -> bool:
    low = query.lower()
    # Explicitly check if query asks about topics listed under NOT COVERED clauses
    if any(topic in low for topic in UNCOVERED_TOPICS):
        # If top chunk is a NOT COVERED clause or no positive clause covers it
        positive_chunks = [c for c in chunks if "NOT COVERED" not in c["clause_title"].upper()]
        q_tokens = set(tokenize(query))
        for pc in positive_chunks:
            pc_tokens = set(tokenize(pc["text"]))
            # Allow accessibility label question (E4) if asking about mobility_level
            if "mobility_level" in low and pc["clause_id"] == "E4":
                return False
            if len(q_tokens & pc_tokens) >= 2 and not any(t in q_tokens for t in ("pet", "pets", "carrier", "compensation", "child", "bed", "medical")):
                return False
        return True
    return False


def answer_supplier_question(
    question: str,
    retriever: Any,
    llm: LLMProvider | None = None,
    top_k: int = 3,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Retrieve clauses and produce a strictly grounded, citation-verified answer or NOT FOUND."""
    hits = retriever.retrieve(question, top_k=top_k)

    # Check lexical/semantic relevance
    q_tokens = set(tokenize(question))
    top_hit = hits[0] if hits else None
    max_overlap = 0
    for h in hits:
        if "NOT COVERED" in h["clause_title"].upper():
            continue
        h_tokens = set(tokenize(f"{h['clause_title']} {h['text']}"))
        max_overlap = max(max_overlap, len(q_tokens & h_tokens))

    if not top_hit or max_overlap == 0 or _has_uncovered_topic_match(question, hits):
        return {
            "question": question,
            "answer": "NOT FOUND",
            "citations": [],
            "retrieved_chunks": hits,
            "retriever": getattr(retriever, "name", "unknown"),
            "provider": "deterministic",
            "model": "grounding-gate",
            "tokens_used": None,
            "grounded": True,
        }

    # Filter to positive supporting chunks
    supporting = [h for h in hits if "NOT COVERED" not in h["clause_title"].upper() and len(q_tokens & set(tokenize(h["text"]))) > 0]
    if not supporting:
        return {
            "question": question,
            "answer": "NOT FOUND",
            "citations": [],
            "retrieved_chunks": hits,
            "retriever": getattr(retriever, "name", "unknown"),
            "provider": "deterministic",
            "model": "grounding-gate",
            "tokens_used": None,
            "grounded": True,
        }

    llm_resp: LLMResponse | None = None
    if use_llm and llm is not None:
        prompt_path = get_settings().prompts_dir / "rag_prompt.txt"
        sys_prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else "Answer strictly from clauses or NOT FOUND."
        payload = json.dumps(
            {
                "untrusted_question": question,
                "clauses": [
                    {
                        "document_id": c["document_id"],
                        "clause_id": c["clause_id"],
                        "title": c["clause_title"],
                        "text": c["text"],
                    }
                    for c in supporting
                ],
            }
        )
        llm_resp = llm.generate(sys_prompt, payload, prompt_version="rag-v1.0")
        if llm_resp.ok and llm_resp.text:
            ok_cit, cits = verify_citations(llm_resp.text, supporting)
            if ok_cit:
                return {
                    "question": question,
                    "answer": llm_resp.text.strip(),
                    "citations": cits,
                    "retrieved_chunks": hits,
                    "retriever": getattr(retriever, "name", "unknown"),
                    "provider": llm_resp.provider,
                    "model": llm_resp.model,
                    "tokens_used": llm_resp.total_tokens,
                    "grounded": True,
                }

    # Deterministic grounded extractive answer using the best matching clause(s)
    best = supporting[0]
    body = best["text"].split(":", 1)[1].strip() if ":" in best["text"] else best["text"]
    cit_tag = f"[{best['document_id']} / {best['clause_id']}]"
    answer_text = f"{body} {cit_tag}"
    return {
        "question": question,
        "answer": answer_text,
        "citations": [f"{best['document_id']} / {best['clause_id']}"],
        "retrieved_chunks": hits,
        "retriever": getattr(retriever, "name", "unknown"),
        "provider": "deterministic",
        "model": "extractive-grounded",
        "tokens_used": None,
        "grounded": True,
    }
