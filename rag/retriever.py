from pathlib import Path
import chromadb
from config import get_embeddings

CHROMA_DIR      = Path(__file__).parent.parent / "data" / "chroma_db"
COLLECTION_NAME = "runbooks"
TOP_K           = 3
MAX_DISTANCE    = 0.5


def retrieve_runbook(query: str, top_k: int = TOP_K) -> str:
    """
    Embed `query` and return the top-k most relevant runbook chunks as a
    formatted string ready to paste into an LLM prompt.

    Returns an empty string if nothing relevant is found (distance > MAX_DISTANCE).
    """
    embeddings_model = get_embeddings()
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    query_embedding = embeddings_model.embed_query(query)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    chunks    = results["documents"][0]
    metas     = results["metadatas"][0]
    distances = results["distances"][0]

    relevant = [
        (chunk, meta, dist)
        for chunk, meta, dist in zip(chunks, metas, distances)
        if dist <= MAX_DISTANCE
    ]

    if not relevant:
        return ""

    parts = []
    for chunk, meta, dist in relevant:
        header = f"[{meta['source_file']} — {meta['section_hierarchy']}] (relevance: {1 - dist:.2f})"
        parts.append(f"{header}\n{chunk}")

    return "\n\n---\n\n".join(parts)


if __name__ == "__main__":
    result = retrieve_runbook(
        "Service: order-processing-service\n"
        "Error: ConnectionPoolTimeoutException\n"
        "Symptoms: Redis OOM errors, cache misses, all requests hitting database"
    )
    print(result if result else "No relevant runbooks found.")
