"""Keyword search (mandatory baseline) + chunked semantic vector search with provenance."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from datetime import date
from decimal import Decimal
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Document, DocumentChunk, ExtractedEvidence, Invoice
from app.schemas.api import SearchResponse, SearchResultItem

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 256
TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _local_hash_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic local dense embedding using hashed word + character-trigram features.

    Provides zero-dependency semantic retrieval when external embedding APIs are unavailable.
    """
    vec = [0.0] * dim
    low = text.lower()
    words = TOKEN_RE.findall(low)
    if not words:
        return vec

    features: list[tuple[str, float]] = []
    for w in words:
        features.append((f"w:{w}", 1.5))
        if len(w) >= 4:
            for i in range(len(w) - 2):
                features.append((f"t:{w[i:i+3]}", 0.5))
    # Word bigrams capture phrases like "home health", "nursing hours", "invoice total"
    for i in range(len(words) - 1):
        features.append((f"b:{words[i]}_{words[i+1]}", 1.2))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [round(x / norm, 6) for x in vec]
    return vec


def compute_embedding(text: str) -> tuple[str, list[float]]:
    """Use OpenAI embeddings if configured; otherwise fall back to local_hash_v1."""
    settings = get_settings()
    if settings.openai_api_key.strip():
        try:
            with httpx.Client(timeout=20) as client:
                resp = client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={"model": settings.openai_embedding_model, "input": text[:8000]},
                )
                resp.raise_for_status()
                emb = resp.json()["data"][0]["embedding"]
                return settings.openai_embedding_model, emb
        except Exception as exc:
            logger.warning("OpenAI embedding failed; falling back to local_hash_v1: %s", type(exc).__name__)
    return "local_hash_v1", _local_hash_embedding(text)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def index_document_chunks(db: Session, document: Document) -> int:
    """Chunk extracted evidence and store vector embeddings with exact source provenance."""
    # Delete prior chunks for idempotency on reprocess
    db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).delete()

    evidence_rows = (
        db.execute(select(ExtractedEvidence).where(ExtractedEvidence.document_id == document.id))
        .scalars()
        .all()
    )

    chunk_index = 0
    for ev in evidence_rows:
        raw_text = (ev.text or "").strip()
        if not raw_text:
            continue
        # Chunk long pages into ~700-char overlapping passages
        step = 600
        window = 750
        for start in range(0, len(raw_text), step):
            segment = raw_text[start : start + window].strip()
            if not segment:
                continue
            model_name, vec = compute_embedding(segment)
            db.add(
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=chunk_index,
                    source_location_json={
                        "page": ev.page_number,
                        "sheet": ev.sheet_name,
                        "row": ev.row_number,
                        "cell": ev.cell_ref,
                        "extraction_method": ev.extraction_method,
                    },
                    text=segment,
                    embedding_model=model_name,
                    embedding_json=vec,
                )
            )
            chunk_index += 1
            if start + window >= len(raw_text):
                break

    return chunk_index


def search_documents(
    db: Session,
    *,
    q: Optional[str] = None,
    mode: str = "keyword",
    supplier: Optional[str] = None,
    invoice_number: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    amount_min: Optional[Decimal] = None,
    amount_max: Optional[Decimal] = None,
    currency: Optional[str] = None,
    status: Optional[str] = None,
    review_status: Optional[str] = None,
    file_category: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> SearchResponse:
    """Execute keyword, semantic, or hybrid search with structured filters."""
    mode = mode.lower().strip()
    if mode not in ("keyword", "semantic", "hybrid"):
        mode = "keyword"

    # Load candidate documents with metadata filters
    doc_stmt = select(Document)
    if status:
        doc_stmt = doc_stmt.where(Document.status == status)
    if file_category:
        doc_stmt = doc_stmt.where(Document.file_category == file_category)
    docs = db.execute(doc_stmt).scalars().all()
    doc_map = {d.id: d for d in docs}

    if not doc_map:
        return SearchResponse(mode=mode, query=q, total=0, page=page, page_size=page_size, items=[])

    # Load invoices for candidate documents and apply invoice-level filters
    inv_stmt = select(Invoice).where(Invoice.document_id.in_(list(doc_map.keys())))
    if supplier:
        inv_stmt = inv_stmt.where(Invoice.supplier_name.ilike(f"%{supplier.strip()}%"))
    if invoice_number:
        inv_stmt = inv_stmt.where(Invoice.invoice_number.ilike(f"%{invoice_number.strip()}%"))
    if date_from:
        inv_stmt = inv_stmt.where(Invoice.invoice_date >= date_from)
    if date_to:
        inv_stmt = inv_stmt.where(Invoice.invoice_date <= date_to)
    if amount_min is not None:
        inv_stmt = inv_stmt.where(Invoice.total >= amount_min)
    if amount_max is not None:
        inv_stmt = inv_stmt.where(Invoice.total <= amount_max)
    if currency:
        inv_stmt = inv_stmt.where(Invoice.currency == currency.upper().strip())
    if review_status:
        inv_stmt = inv_stmt.where(Invoice.review_status == review_status)

    invoices = db.execute(inv_stmt).scalars().all()
    has_invoice_filters = any(
        x is not None
        for x in (supplier, invoice_number, date_from, date_to, amount_min, amount_max, currency, review_status)
    )

    # Preload chunks per document for full-text and semantic lookup
    chunk_rows = (
        db.execute(select(DocumentChunk).where(DocumentChunk.document_id.in_(list(doc_map.keys()))))
        .scalars()
        .all()
    )
    chunks_by_doc: dict[str, list[DocumentChunk]] = {}
    for ch in chunk_rows:
        chunks_by_doc.setdefault(ch.document_id, []).append(ch)

    q_clean = (q or "").strip()
    q_low = q_clean.lower()
    q_tokens = TOKEN_RE.findall(q_low) if q_clean else []
    q_emb: Optional[list[float]] = None
    if q_clean and mode in ("semantic", "hybrid"):
        _, q_emb = compute_embedding(q_clean)

    results: list[SearchResultItem] = []

    def _best_chunk_for_doc(doc_id: str) -> tuple[float, float, str, dict[str, Any]]:
        doc_chunks = chunks_by_doc.get(doc_id, [])
        if not doc_chunks:
            return 0.0, 0.0, "", {}
        best_kw = 0.0
        best_sem = 0.0
        best_snip = doc_chunks[0].text[:240]
        best_loc = doc_chunks[0].source_location_json or {}
        best_combined = -1.0

        for ch in doc_chunks:
            txt_low = ch.text.lower()
            kw_s = 0.0
            if q_low:
                if q_low in txt_low:
                    kw_s = 1.0
                elif q_tokens:
                    hits = sum(1 for t in q_tokens if t in txt_low)
                    kw_s = hits / len(q_tokens)
            sem_s = 0.0
            if q_emb and ch.embedding_json and len(ch.embedding_json) == len(q_emb):
                sem_s = max(0.0, cosine_similarity(q_emb, ch.embedding_json))

            comb = sem_s if mode == "semantic" else (kw_s if mode == "keyword" else 0.55 * kw_s + 0.45 * sem_s)
            if comb > best_combined:
                best_combined = comb
                best_kw = kw_s
                best_sem = sem_s
                best_snip = ch.text[:260]
                best_loc = ch.source_location_json or {}
        return best_kw, best_sem, best_snip, best_loc

    seen_doc_ids: set[str] = set()

    for inv in invoices:
        doc = doc_map[inv.document_id]
        seen_doc_ids.add(doc.id)
        meta_blob = " ".join(
            str(x)
            for x in (
                doc.original_filename,
                inv.invoice_number or "",
                inv.supplier_name or "",
                inv.customer_name or "",
                inv.currency or "",
            )
        ).lower()

        kw_chunk, sem_chunk, snippet, loc = _best_chunk_for_doc(doc.id)

        kw_meta = 0.0
        if q_low:
            if q_low in meta_blob:
                kw_meta = 1.2
            elif q_tokens:
                kw_meta = sum(1 for t in q_tokens if t in meta_blob) / len(q_tokens)

        kw_score = max(kw_meta, kw_chunk)

        if q_clean:
            if mode == "keyword":
                if kw_score <= 0.0:
                    continue
                score = kw_score
            elif mode == "semantic":
                # Also compute semantic similarity on structured invoice summary
                inv_summary_vec = _local_hash_embedding(meta_blob)
                sem_meta = (
                    max(0.0, cosine_similarity(q_emb, inv_summary_vec))
                    if q_emb and len(q_emb) == len(inv_summary_vec)
                    else 0.0
                )
                score = max(sem_chunk, sem_meta)
                if score < 0.08:
                    continue
            else:
                score = 0.6 * kw_score + 0.4 * sem_chunk
                if score < 0.08:
                    continue
        else:
            score = 1.0

        results.append(
            SearchResultItem(
                document_id=doc.id,
                original_filename=doc.original_filename,
                file_category=doc.file_category,
                document_status=doc.status,
                review_status=inv.review_status,
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                invoice_date=inv.invoice_date.isoformat() if inv.invoice_date else inv.raw_invoice_date,
                supplier_name=inv.supplier_name,
                customer_name=inv.customer_name,
                total=f"{inv.total.quantize(Decimal('0.01'))}" if inv.total is not None else None,
                currency=inv.currency,
                match_mode=mode,
                score=round(float(score), 4),
                snippet=snippet or f"Invoice {inv.invoice_number or 'N/A'} — {inv.supplier_name or doc.original_filename}",
                source_location=inv.source_location_json or loc,
            )
        )

    # Include non-invoice documents (e.g. failed or general documents) when no invoice-specific filter is active
    if not has_invoice_filters:
        for doc_id, doc in doc_map.items():
            if doc_id in seen_doc_ids:
                continue
            kw_chunk, sem_chunk, snippet, loc = _best_chunk_for_doc(doc_id)
            fname_hit = 1.0 if (q_low and q_low in doc.original_filename.lower()) else 0.0
            kw_score = max(kw_chunk, fname_hit)
            if q_clean:
                score = kw_score if mode == "keyword" else (sem_chunk if mode == "semantic" else 0.6 * kw_score + 0.4 * sem_chunk)
                if score < 0.08:
                    continue
            else:
                score = 0.5
            results.append(
                SearchResultItem(
                    document_id=doc.id,
                    original_filename=doc.original_filename,
                    file_category=doc.file_category,
                    document_status=doc.status,
                    review_status=doc.review_status,
                    match_mode=mode,
                    score=round(float(score), 4),
                    snippet=snippet or (doc.error_message or doc.original_filename),
                    source_location=loc,
                )
            )

    results.sort(key=lambda r: r.score, reverse=True)
    total = len(results)
    start = (page - 1) * page_size
    paged = results[start : start + page_size]

    semantic_note = (
        "Semantic similarity is for passage retrieval only and is never treated as proof that financial records match."
        if mode in ("semantic", "hybrid")
        else None
    )
    return SearchResponse(
        mode=mode,
        query=q,
        total=total,
        page=page,
        page_size=page_size,
        semantic_note=semantic_note,
        items=paged,
    )
