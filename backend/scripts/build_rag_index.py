"""(Re)builds the ChromaDB evidence index (app/rag/index.py). The app also rebuilds it
on its own whenever the source data changes; this is for doing it ahead of time.

Run from backend/:  python scripts/build_rag_index.py ["a query to try"]
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.rag.index import collection, search  # noqa: E402

started = time.monotonic()
col = collection(rebuild=True)
print(f"indexed {col.count()} documents in {time.monotonic() - started:.0f}s")
for query in sys.argv[1:]:
    print(f"\n{query}")
    for hit in search(query, limit=5):
        print(f"  [{hit['kind']}] {hit['text'][:110]}  <{hit['url']}>")
