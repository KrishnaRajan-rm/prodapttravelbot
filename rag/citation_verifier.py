"""Citation verification for grounded supplier-terms answers."""
from __future__ import annotations

import re
from typing import Any


def verify_citations(answer: str, retrieved_chunks: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    """Verify answer is either NOT FOUND or cites only retrieved Document/Clause IDs."""
    if answer.strip().upper() == "NOT FOUND":
        return True, []

    valid_pairs = {(c["document_id"], c["clause_id"]) for c in retrieved_chunks}
    found = re.findall(r"\[(TERMS-[A-Z]+-\d+)\s*/\s*([A-Z0-9]+)\]", answer)
    if not found:
        return False, []
    for doc_id, clause_id in found:
        if (doc_id, clause_id) not in valid_pairs:
            return False, []
    return True, [f"{d} / {c}" for d, c in found]
