"""Retrieval over GBA's evidence: every vendor (listed price or range), every price
range with the listings or published rates behind it, and every compliance registry
entry with its official source. Stored in a local ChromaDB (settings.chroma_dir)
with Chroma's built-in all-MiniLM-L6-v2 embeddings, so it runs offline and free.

Retrieval only ever selects and cites evidence. Every number GBA puts in a plan is
still computed in plain Python from the structured records (design requirement: budget
validation must stay deterministic), never read out of retrieved text.

The index rebuilds itself when any source file changes (a fingerprint of the files
is stored with it), or on demand with scripts/build_rag_index.py.
"""

import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path

from app.config import settings
from app.pii.vault import resolve_path

logger = logging.getLogger(__name__)
COLLECTION = "gba_evidence"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REGISTRY_DIR = Path(__file__).resolve().parent.parent / "compliance" / "registry"


def _source_files() -> list[Path]:
    files = [
        DATA_DIR / "pricing" / "listed_vendors.json",
        DATA_DIR / "pricing" / "ranges.json",
        DATA_DIR / "pricing" / "national_ranges.json",
        DATA_DIR / "vendors" / "osm_vendors.json.gz",
        *sorted(REGISTRY_DIR.glob("*.json")),
    ]
    return [f for f in files if f.exists()]


def fingerprint() -> str:
    digest = hashlib.sha256()
    for f in _source_files():
        digest.update(f.name.encode())
        digest.update(f.read_bytes())
    return digest.hexdigest()[:16]


def _money(value: float) -> str:
    return f"Rs {value:,.0f}"


def _vendor_doc(v) -> tuple[str, dict]:
    unit = "per plate" if v.includes_catering or v.category.value == "catering" else ("per guest" if v.pricing_unit == "per_guest" else "flat")
    if v.price_basis == "range" and v.unit_cost_low is not None:
        price = f"price range {_money(v.unit_cost_low)}-{_money(v.unit_cost_high)} {unit} (no published price)"
    else:
        price = f"listed price {_money(v.unit_cost)} {unit}"
    text = (
        f"{v.name}. {v.category.value.replace('_', ' ')} in {v.city}, {v.state or ''}. "
        f"{', '.join(v.tags)}. {'Food included. ' if v.includes_catering else ''}{price}. {v.price_note or ''}"
    )
    meta = {
        "kind": "vendor",
        "vendor_id": v.id,
        "category": v.category.value,
        "city": v.city,
        "price_basis": v.price_basis,
        "source": v.price_source or "",
        "url": v.price_source_url or "",
    }
    return text, meta


def _documents() -> tuple[list[str], list[str], list[dict]]:
    from app.data.vendor_service import _osm_vendor, listed_catalog, osm_index, price_ranges
    from app.data.places import resolve_place

    ids, docs, metas = [], [], []

    for v in listed_catalog():
        text, meta = _vendor_doc(v)
        ids.append(v.id), docs.append(text), metas.append(meta)

    tiers: dict[str, int] = {}
    for rows in osm_index().values():
        for row in rows:
            tier = tiers.setdefault(row["city"], resolve_place(row["city"]).tier)
            v = _osm_vendor(row, tier)
            if v:
                text, meta = _vendor_doc(v)
                ids.append(v.id), docs.append(text), metas.append(meta)

    for key, rng in price_ranges().items():
        tier = key.split(":")[0]
        where = "all of India" if tier == "*" else f"tier {tier} cities"
        unit = "per guest" if rng["pricing_unit"] == "per_guest" else "flat"
        text = (
            f"Price range for {rng['category'].replace('_', ' ')} in {where}: "
            f"{_money(rng['low'])} to {_money(rng['high'])} {unit}. {rng['basis']}."
        )
        sources = rng.get("sources") or ["app/data/pricing/listed_vendors.json"]
        ids.append(f"range:{key}"), docs.append(text)
        metas.append({"kind": "range", "range_key": key, "category": rng["category"], "city": "", "url": sources[0]})

    for path in sorted(REGISTRY_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for entry in data.get("entries", []):
            source = (entry.get("sources") or [{}])[0]
            text = (
                f"{entry.get('name')}. {entry.get('purpose', '')} Authority: {entry.get('authority', '')}. "
                f"Jurisdiction: {data.get('name', data.get('code'))}."
            )
            ids.append(f"rule:{entry['id']}"), docs.append(text)
            metas.append({"kind": "rule", "entry_id": entry["id"], "jurisdiction": data.get("code", ""),
                          "category": "", "city": "", "url": source.get("url", "")})
    return ids, docs, metas


@lru_cache(maxsize=1)
def _client():
    import chromadb

    path = resolve_path(settings.chroma_dir)
    path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path))


def collection(rebuild: bool = False):
    """The evidence collection, rebuilt when the source files have changed."""
    client = _client()
    current = fingerprint()
    try:
        col = client.get_collection(COLLECTION)
        meta = col.metadata or {}
        # Current only if the build finished: the fingerprint and count are written last, so an
        # interrupted rebuild (a killed process mid-embedding) is detected and redone.
        if not rebuild and meta.get("fingerprint") == current and meta.get("documents") == col.count():
            return col
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    col = client.create_collection(COLLECTION, metadata={"fingerprint": "building"})
    ids, docs, metas = _documents()
    for start in range(0, len(ids), 2000):
        col.add(ids=ids[start:start + 2000], documents=docs[start:start + 2000], metadatas=metas[start:start + 2000])
    col.modify(metadata={"fingerprint": current, "documents": len(ids)})
    logger.info("Built RAG index: %d documents", len(ids))
    return col


def enabled() -> bool:
    return settings.rag_enabled


def search(query: str, *, kind: str | None = None, city: str | None = None, category: str | None = None,
           ids: list[str] | None = None, limit: int = 5) -> list[dict]:
    """Similarity search with exact metadata filters. Returns [] if RAG is off or fails,
    so callers always have a deterministic non-RAG path."""
    if not enabled() or not query.strip():
        return []
    clauses = [{k: v} for k, v in (("kind", kind), ("city", city), ("category", category)) if v]
    if ids:
        clauses.append({"vendor_id": {"$in": ids}})
    where = None if not clauses else clauses[0] if len(clauses) == 1 else {"$and": clauses}
    try:
        result = collection().query(query_texts=[query], n_results=limit, where=where)
    except Exception:
        logger.exception("RAG search failed; continuing without retrieval.")
        return []
    return [
        {"id": i, "text": d, "distance": round(dist, 4), **m}
        for i, d, m, dist in zip(result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0])
    ]


def evidence_for(doc_id: str) -> dict | None:
    """Exact lookup by id (a vendor id or "range:<key>"), no similarity involved."""
    if not enabled():
        return None
    try:
        got = collection().get(ids=[doc_id])
    except Exception:
        return None
    if not got["ids"]:
        return None
    return {"id": got["ids"][0], "text": got["documents"][0], **got["metadatas"][0]}
