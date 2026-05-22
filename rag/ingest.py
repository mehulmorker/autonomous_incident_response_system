import hashlib
from pathlib import Path
import chromadb
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from config import get_embeddings

RUNBOOKS_DIR = Path(__file__).parent.parent / "data" / "runbooks"
CHROMA_DIR   = Path(__file__).parent.parent / "data" / "chroma_db"

HEADERS_TO_SPLIT = [("#", "h1"), ("##", "h2"), ("###", "h3")]
CHUNK_SIZE      = 1000
CHUNK_OVERLAP   = 200
COLLECTION_NAME = "runbooks"


def _section_path(metadata: dict) -> str:
    parts = [metadata.get("h1", ""), metadata.get("h2", ""), metadata.get("h3", "")]
    return " > ".join(p for p in parts if p)


def ingest():
    embeddings_model = get_embeddings()
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    md_splitter   = MarkdownHeaderTextSplitter(headers_to_split_on=HEADERS_TO_SPLIT, strip_headers=False)
    char_splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)

    ids, embeddings, documents, metadatas = [], [], [], []

    for runbook_path in sorted(RUNBOOKS_DIR.glob("*.md")):
        raw = runbook_path.read_text()
        source_file = runbook_path.name

        title = next(
            (line.lstrip("# ").strip() for line in raw.splitlines() if line.startswith("# ")),
            source_file,
        )

        header_docs = md_splitter.split_text(raw)
        chunks = char_splitter.split_documents(header_docs)

        for i, chunk in enumerate(chunks):
            raw_chunk = chunk.page_content
            section   = _section_path(chunk.metadata)

            embed_text = (
                f"Document: {title}\nSection: {section}\n{raw_chunk}"
                if section else
                f"Document: {title}\n{raw_chunk}"
            )

            ids.append(f"{source_file}::chunk_{i}")
            embeddings.append(embeddings_model.embed_query(embed_text))
            documents.append(raw_chunk)
            metadatas.append({
                "source_file": source_file,
                "title": title,
                "section_hierarchy": section,
                "chunk_index": i,
                "total_chunks": len(chunks),
                "chunk_hash": hashlib.sha256(raw_chunk.encode()).hexdigest()[:16],
            })

        print(f"  Processed {source_file}: {len(chunks)} chunks")

    collection.upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
    print(f"\nIngested {len(ids)} chunks from {len(list(RUNBOOKS_DIR.glob('*.md')))} runbooks.")
    print(f"ChromaDB stored at: {CHROMA_DIR}")


if __name__ == "__main__":
    ingest()
