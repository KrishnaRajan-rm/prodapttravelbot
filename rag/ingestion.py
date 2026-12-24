"""Clause-level ingestion of synthetic supplier terms into SQLite."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from config.settings import get_settings
from database.repository import TripRepository


def parse_supplier_doc(path: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    """Parse header metadata and CLAUSE blocks from a supplier terms file."""
    content = path.read_text(encoding="utf-8")
    meta = {
        "supplier": "Unknown Supplier",
        "document_id": path.stem.upper(),
        "version": "1.0",
        "effective_date": "",
        "filename": path.name,
        "content": content,
    }
    for line in content.splitlines():
        if line.startswith("SUPPLIER:"):
            meta["supplier"] = line.split(":", 1)[1].strip()
        elif line.startswith("DOCUMENT_ID:"):
            meta["document_id"] = line.split(":", 1)[1].strip()
        elif line.startswith("VERSION:"):
            meta["version"] = line.split(":", 1)[1].strip()
        elif line.startswith("EFFECTIVE_DATE:"):
            meta["effective_date"] = line.split(":", 1)[1].strip()

    pattern = re.compile(r"^CLAUSE\s+([A-Z0-9]+)\s*-\s*(.+)$", re.MULTILINE)
    matches = list(pattern.finditer(content))
    chunks: list[dict[str, str]] = []
    for idx, m in enumerate(matches):
        clause_id = m.group(1).strip()
        clause_title = m.group(2).strip()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(content)
        body = content[start:end].strip()
        full_text = f"{meta['supplier']} ({meta['document_id']} v{meta['version']}) - CLAUSE {clause_id} ({clause_title}): {body}"
        chunks.append(
            {
                "chunk_id": f"{meta['document_id']}_{clause_id}",
                "document_id": meta["document_id"],
                "supplier": meta["supplier"],
                "version": meta["version"],
                "clause_id": clause_id,
                "clause_title": clause_title,
                "text": full_text,
            }
        )
    return meta, chunks


def ingest_supplier_terms(repo: TripRepository, data_dir: Path | None = None) -> list[dict[str, Any]]:
    """Ingest all supplier_terms/*.txt files into SQLite and return chunks."""
    base = (data_dir or get_settings().data_dir) / "supplier_terms"
    for fpath in sorted(base.glob("*.txt")):
        meta, chunks = parse_supplier_doc(fpath)
        repo.upsert_supplier_term(
            document_id=meta["document_id"],
            supplier=meta["supplier"],
            version=meta["version"],
            effective_date=meta["effective_date"],
            filename=meta["filename"],
            content=meta["content"],
            chunks=chunks,
        )
    return repo.get_all_term_chunks()
