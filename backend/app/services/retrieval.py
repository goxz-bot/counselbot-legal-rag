import logging
from typing import Any, Dict, List
from qdrant_client import QdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    Fusion,
    FusionQuery,
    MatchAny,
    MatchValue,
    Prefetch,
)
from fastembed import SparseTextEmbedding, TextEmbedding
from sentence_transformers import CrossEncoder
from backend.app.config import settings
from backend.app.services.ingestion import DENSE_MODEL_NAME, SPARSE_MODEL_NAME

logger = logging.getLogger("retrieval")

# Dedicated physical Qdrant collections accessible per role
ROLE_COLLECTIONS: Dict[str, List[str]] = {
    "corporate_counsel": ["contracts", "ip", "general"],
    "litigation_counsel": ["litigation", "ip", "general"],
    "compliance_officer": ["compliance", "general"],
    "paralegal": ["contracts", "general"],
    "general_counsel": ["general", "contracts", "litigation", "compliance", "ip"],
}


class HybridRetriever:
    def __init__(self):
        self.client = QdrantClient(path=settings.QDRANT_STORAGE_PATH)
        self.dense_model = TextEmbedding(model_name=DENSE_MODEL_NAME)
        self.sparse_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)
        # Cross-encoder reranker normalizes relevance scores across multiple collections
        self.reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

    def get_allowed_collections(self, role: str) -> List[str]:
        """Returns only the physical Qdrant collections the user's role may query."""
        return ROLE_COLLECTIONS.get(role, ["general"])

    def build_access_filter(self, role: str, matters: List[str]) -> Filter:
        """
        Builds the per-collection Qdrant pre-filter enforced at retrieval time.
        Physical collection isolation already enforces the first boundary; this
        filter enforces document-level role permissions and the matter ethical wall:
          user.role in chunk.access_roles
          AND (chunk.matter_id == 'NONE' OR chunk.matter_id in user.matters OR '*' in user.matters)
        """
        must_conditions = [
            FieldCondition(key="access_roles", match=MatchValue(value=role)),
        ]

        # Ethical wall conditions
        if "*" in matters:
            # General counsel sees all matters
            pass
        elif not matters:
            must_conditions.append(
                FieldCondition(key="matter_id", match=MatchValue(value="NONE"))
            )
        else:
            allowed_matters_with_none = list(set(["NONE"] + matters))
            must_conditions.append(
                FieldCondition(
                    key="matter_id", match=MatchAny(any=allowed_matters_with_none)
                )
            )

        return Filter(must=must_conditions)

    def _query_collection(
        self,
        collection_name: str,
        query_dense: List[float],
        query_sparse: Dict[str, Any] | None,
        access_filter: Filter,
        top_k: int,
        mode: str,
    ) -> List[Dict[str, Any]]:
        if not self.client.collection_exists(collection_name):
            logger.warning(f"Qdrant collection '{collection_name}' does not exist; skipping.")
            return []

        if mode == "dense":
            points = self.client.query_points(
                collection_name=collection_name,
                query=query_dense,
                using="dense",
                query_filter=access_filter,
                limit=top_k,
            ).points
        else:
            prefetch_requests = [
                Prefetch(
                    query=query_dense,
                    using="dense",
                    filter=access_filter,
                    limit=top_k * 2,
                ),
                Prefetch(
                    query=query_sparse,
                    using="sparse",
                    filter=access_filter,
                    limit=top_k * 2,
                ),
            ]
            points = self.client.query_points(
                collection_name=collection_name,
                prefetch=prefetch_requests,
                query=FusionQuery(fusion=Fusion.RRF),
                limit=top_k,
            ).points

        return [
            {
                "score": float(r.score),
                "text": r.payload["text"],
                "raw_text": r.payload["raw_text"],
                "source_document": r.payload["source_document"],
                "section_title": r.payload["section_title"],
                "collection": r.payload["collection"],
                "matter_id": r.payload["matter_id"],
            }
            for r in points
        ]

    def retrieve(
        self,
        query: str,
        role: str,
        matters: List[str],
        top_k: int = 10,
        rerank_top_k: int = 3,
        mode: str = "hybrid_rerank",  # "dense", "hybrid", "hybrid_rerank"
    ) -> List[Dict[str, Any]]:
        """
        Executes multi-collection vector/hybrid search ONLY against the user's
        authorized physical collections, applying per-collection role + matter
        pre-filtering, then reranks the merged candidate pool with a Cross-Encoder.
        """
        allowed_collections = self.get_allowed_collections(role)
        access_filter = self.build_access_filter(role, matters)

        # Compute query embeddings once and reuse across authorized collections
        query_dense = list(self.dense_model.embed([query]))[0].tolist()
        query_sparse = None
        if mode != "dense":
            query_sparse_obj = list(self.sparse_model.embed([query]))[0]
            query_sparse = {
                "indices": query_sparse_obj.indices.tolist(),
                "values": query_sparse_obj.values.tolist(),
            }

        # Fan out ONLY to authorized collections
        candidate_chunks: List[Dict[str, Any]] = []
        for col_name in allowed_collections:
            candidate_chunks.extend(
                self._query_collection(
                    collection_name=col_name,
                    query_dense=query_dense,
                    query_sparse=query_sparse,
                    access_filter=access_filter,
                    top_k=top_k,
                    mode=mode,
                )
            )

        if not candidate_chunks:
            return []

        candidate_chunks.sort(key=lambda x: x["score"], reverse=True)

        if mode == "dense":
            return candidate_chunks[:top_k]

        if mode == "hybrid":
            return candidate_chunks[:rerank_top_k]

        # Cross-Encoder Reranking across the unified multi-collection candidate pool
        pool = candidate_chunks[: max(top_k * 2, rerank_top_k)]
        pairs = [[query, chunk["text"]] for chunk in pool]
        rerank_scores = self.reranker.predict(pairs)

        for chunk, score in zip(pool, rerank_scores):
            chunk["rerank_score"] = float(score)

        pool.sort(key=lambda x: x["rerank_score"], reverse=True)
        return pool[:rerank_top_k]
