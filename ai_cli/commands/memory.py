"""
commands/memory.py

Subcommand: ai memory <action> [options]

Inspect and manage the shared RAG memory (ChromaDB).
"""

from rag_memory import _client, COLLECTIONS, search_memory, count


def add_subparser(subparsers):
    p = subparsers.add_parser("memory", help="Query and manage the agent's RAG memory.")
    sub = p.add_subparsers(dest="action", required=True)

    sub.add_parser("status", help="Show how many items are stored in each collection")

    p_search = sub.add_parser("search", help="Search a collection by semantic similarity")
    p_search.add_argument("collection", choices=COLLECTIONS)
    p_search.add_argument("query", help="Search text")
    p_search.add_argument("--n", type=int, default=3, help="How many results to show")

    p_list = sub.add_parser("list", help="List all contents of a collection")
    p_list.add_argument("collection", choices=COLLECTIONS)

    p_delete = sub.add_parser("delete", help="Delete an item by its ID")
    p_delete.add_argument("collection", choices=COLLECTIONS)
    p_delete.add_argument("id", help="ID of the item to delete (visible via 'list')")

    p_clear = sub.add_parser("clear", help="Delete ALL contents of a collection")
    p_clear.add_argument("collection", choices=COLLECTIONS)

    p.set_defaults(func=run)


def run(args):
    actions = {
        "status": _status,
        "search": _search,
        "list": _list,
        "delete": _delete,
        "clear": _clear,
    }
    actions[args.action](args)


def _status(args):
    print("RAG memory status:\n")
    for c in COLLECTIONS:
        print(f"  {c}: {count(c)} items stored")


def _search(args):
    results = search_memory(args.collection, args.query, n=args.n)
    if not results:
        print("No results.")
        return
    for i, r in enumerate(results, 1):
        print(f"\n[{i}] Metadata: {r['metadata']}")
        print(f"    Text: {r['text'][:300]}{'...' if len(r['text']) > 300 else ''}")


def _list(args):
    col = _client.get_or_create_collection(name=args.collection)
    total = col.count()
    if total == 0:
        print(f"Collection '{args.collection}' is empty.")
        return
    data = col.get()
    for doc_id, doc, meta in zip(data["ids"], data["documents"], data["metadatas"]):
        print(f"\nID: {doc_id}")
        print(f"Metadata: {meta}")
        print(f"Text: {doc[:200]}{'...' if len(doc) > 200 else ''}")


def _delete(args):
    col = _client.get_or_create_collection(name=args.collection)
    col.delete(ids=[args.id])
    print(f"Item '{args.id}' deleted from '{args.collection}'.")


def _clear(args):
    confirm = input(
        f"This will delete ALL contents of collection '{args.collection}'. Confirm? [y/N]: "
    ).strip().lower()
    if confirm != "y":
        print("Cancelled.")
        return
    _client.delete_collection(name=args.collection)
    _client.get_or_create_collection(name=args.collection)
    print(f"Collection '{args.collection}' cleared.")
