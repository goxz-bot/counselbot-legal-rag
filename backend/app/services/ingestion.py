import os
import json
import logging
from typing import List, Dict, Any
from pathlib import Path
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, SparseVectorParams, PointStruct,
    Filter, FieldCondition, MatchValue, MatchAny
)
from fastembed import TextEmbedding, SparseTextEmbedding
from docling.document_converter import DocumentConverter
from docling.chunking import HybridChunker
from backend.app.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ingestion")

DENSE_MODEL_NAME = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL_NAME = "prithivida/Splade_PP_en_v1"
LEGAL_COLLECTIONS = ("general", "contracts", "litigation", "compliance", "ip")


def init_vector_store(recreate: bool = False) -> QdrantClient:
    client = QdrantClient(path=settings.QDRANT_STORAGE_PATH)
    for col_name in LEGAL_COLLECTIONS:
        if recreate and client.collection_exists(col_name):
            logger.info(f"Recreating Qdrant collection '{col_name}'...")
            client.delete_collection(collection_name=col_name)
        if not client.collection_exists(col_name):
            logger.info(f"Creating Qdrant collection '{col_name}'...")
            client.create_collection(
                collection_name=col_name,
                vectors_config={"dense": VectorParams(size=384, distance=Distance.COSINE)},
                sparse_vectors_config={"sparse": SparseVectorParams()}
            )
    # Remove legacy single-collection store if present
    if recreate and client.collection_exists(settings.QDRANT_COLLECTION_NAME):
        logger.info(f"Removing legacy single collection '{settings.QDRANT_COLLECTION_NAME}'...")
        client.delete_collection(collection_name=settings.QDRANT_COLLECTION_NAME)
    return client

def parse_markdown_hierarchical(content: str, source_doc: str) -> List[Dict[str, Any]]:
    """
    Parses Markdown files respecting headers and clauses.
    """
    lines = content.split("\n")
    chunks = []
    current_heading = "General"
    current_lines = []

    for line in lines:
        if line.startswith("#"):
            if current_lines:
                chunk_text = "\n".join(current_lines).strip()
                if chunk_text:
                    full_text = f"Section: {current_heading}\n{chunk_text}"
                    chunks.append({
                        "text": full_text,
                        "raw_text": chunk_text,
                        "section_title": current_heading,
                        "chunk_type": "text"
                    })
                current_lines = []
            current_heading = line.lstrip("#").strip()
        else:
            current_lines.append(line)

    if current_lines:
        chunk_text = "\n".join(current_lines).strip()
        if chunk_text:
            full_text = f"Section: {current_heading}\n{chunk_text}"
            chunks.append({
                "text": full_text,
                "raw_text": chunk_text,
                "section_title": current_heading,
                "chunk_type": "text"
            })
    return chunks

def ingest_all_documents():
    manifest_path = Path(settings.MANIFEST_PATH)
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found at {manifest_path}")

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    logger.info("Initializing Embedding models...")
    dense_model = TextEmbedding(model_name=DENSE_MODEL_NAME)
    sparse_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)

    doc_converter = DocumentConverter()
    chunker = HybridChunker()

    client = init_vector_store(recreate=True)

    points_by_collection: Dict[str, List[PointStruct]] = {c: [] for c in LEGAL_COLLECTIONS}
    next_id_by_collection: Dict[str, int] = {c: 1 for c in LEGAL_COLLECTIONS}

    for entry in manifest:
        source_doc = entry["source_document"]
        doc_path = Path("veridian_legal_dataset") / entry["path"]
        collection_type = entry["collection"]
        access_roles = entry["access_roles"]
        matter_id = entry["matter_id"]
        doc_format = entry["format"]

        logger.info(f"Processing '{source_doc}' ({collection_type}, matter: {matter_id})...")

        if not doc_path.exists():
            logger.warning(f"File {doc_path} not found! Skipping.")
            continue

        raw_chunks = []
        if doc_format == "md":
            with open(doc_path, "r", encoding="utf-8") as f:
                content = f.read()
            raw_chunks = parse_markdown_hierarchical(content, source_doc)
        else:
            # Docling parsing with HybridChunker
            conv_res = doc_converter.convert(str(doc_path))
            docling_doc = conv_res.document
            doc_chunks = list(chunker.chunk(docling_doc))

            for ch in doc_chunks:
                headings = getattr(ch.meta, "headings", [])
                section_title = headings[-1] if headings else "Overview"
                
                # Table or text detection
                chunk_type = "table" if getattr(ch.meta, "is_table", False) else "text"
                
                # Contextual parent heading prefix
                formatted_text = f"Document: {source_doc}\nSection: {section_title}\n{ch.text}"
                
                raw_chunks.append({
                    "text": formatted_text,
                    "raw_text": ch.text,
                    "section_title": section_title,
                    "chunk_type": chunk_type
                })

        logger.info(f"Generated {len(raw_chunks)} chunks for {source_doc}")

        # Compute embeddings for chunks
        texts_to_embed = [c["text"] for c in raw_chunks]
        if not texts_to_embed:
            continue

        dense_embeddings = list(dense_model.embed(texts_to_embed))
        sparse_embeddings = list(sparse_model.embed(texts_to_embed))

        for idx, chunk_info in enumerate(raw_chunks):
            dense_vec = dense_embeddings[idx].tolist()
            sparse_obj = sparse_embeddings[idx]

            payload = {
                "source_document": source_doc,
                "collection": collection_type,
                "access_roles": access_roles,
                "matter_id": matter_id,
                "section_title": chunk_info["section_title"],
                "chunk_type": chunk_info["chunk_type"],
                "text": chunk_info["text"],
                "raw_text": chunk_info["raw_text"]
            }

            if collection_type not in points_by_collection:
                raise ValueError(f"Unknown collection '{collection_type}' in manifest for '{source_doc}'")

            point = PointStruct(
                id=next_id_by_collection[collection_type],
                vector={
                    "dense": dense_vec,
                    "sparse": {
                        "indices": sparse_obj.indices.tolist(),
                        "values": sparse_obj.values.tolist()
                    }
                },
                payload=payload
            )
            points_by_collection[collection_type].append(point)
            next_id_by_collection[collection_type] += 1

    # Upsert in batches into each dedicated physical Qdrant collection
    batch_size = 50
    total_points = 0
    for col_name, col_points in points_by_collection.items():
        if not col_points:
            continue
        logger.info(f"Upserting {len(col_points)} points into collection '{col_name}'...")
        for i in range(0, len(col_points), batch_size):
            batch = col_points[i:i + batch_size]
            client.upsert(collection_name=col_name, points=batch)
        total_points += len(col_points)

    logger.info(f"Ingestion complete successfully! Total points across {len(LEGAL_COLLECTIONS)} collections: {total_points}")

if __name__ == "__main__":
    ingest_all_documents()
