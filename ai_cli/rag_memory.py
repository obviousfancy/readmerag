"""
rag_memory.py

Persistent memory module using ChromaDB, with two separate collections so
different domains of context don't mix:

  - "projects"       -> generated READMEs, code analysis, technical decisions
  - "personal_life"  -> tasks, priorities, everyday decisions from agente-personal

ChromaDB runs embedded (no separate server needed), storing everything on disk
at ~/Documents/Agent/rag_memory_data/ so it persists across sessions and reboots.
"""

import os
import uuid
import chromadb

MEMORY_DIR = os.path.expanduser("~/Documents/Agent/rag_memory_data")
os.makedirs(MEMORY_DIR, exist_ok=True)

_client = chromadb.PersistentClient(path=MEMORY_DIR)

COLLECTIONS = ["projects", "personal_life"]


def _get_collection(name):
    if name not in COLLECTIONS:
        raise ValueError(f"Unknown collection: {name}. Use one of {COLLECTIONS}")
    return _client.get_or_create_collection(name=name)


def save_memory(collection, text, metadata=None):
    col = _get_collection(collection)
    doc_id = str(uuid.uuid4())
    col.add(documents=[text], metadatas=[metadata or {}], ids=[doc_id])
    return doc_id


def search_memory(collection, query, n=3):
    col = _get_collection(collection)
    if col.count() == 0:
        return []
    n_real = min(n, col.count())
    results = col.query(query_texts=[query], n_results=n_real)
    fragments = []
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    for doc, meta in zip(docs, metas):
        fragments.append({"text": doc, "metadata": meta})
    return fragments


def count(collection):
    return _get_collection(collection).count()
