"""
Hybrid search combining BM25, dense, and sparse vector search.
Uses Reciprocal Rank Fusion (RRF) for result combination.
"""
import asyncio
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from collections import defaultdict

import numpy as np
from rank_bm25 import BM25Okapi

from configs.logging_config import get_logger
from .vector_store import VectorStore, SearchResult

logger = get_logger(__name__)


@dataclass
class HybridSearchResult:
    """Container for hybrid search results."""
    id: str
    score: float
    content: str
    metadata: Dict[str, Any]
    method_scores: Dict[str, float]  # Scores from each method


class HybridSearchService:
    """
    Three-way hybrid search combining:
    1. BM25 keyword search
    2. Dense vector search
    3. Sparse vector search

    Uses Reciprocal Rank Fusion (RRF) for combining results.
    """

    def __init__(
        self,
        vector_store: VectorStore,
        embedding_service: Any,
        collection_name: str = "documents",
        dense_weight: float = 0.4,
        sparse_weight: float = 0.2,
        bm25_weight: float = 0.4,
        rrf_k: int = 60,
    ):
        """
        Initialize hybrid search service.

        Args:
            vector_store: Vector store instance
            embedding_service: Embedding service instance
            collection_name: Collection to search
            dense_weight: Weight for dense search (default 0.4)
            sparse_weight: Weight for sparse search (default 0.2)
            bm25_weight: Weight for BM25 search (default 0.4)
            rrf_k: Constant for RRF (default 60)
        """
        self.vector_store = vector_store
        self.embedding_service = embedding_service
        self.collection_name = collection_name
        self.dense_weight = dense_weight
        self.sparse_weight = sparse_weight
        self.bm25_weight = bm25_weight
        self.rrf_k = rrf_k

        # BM25 index (will be built from documents)
        self._bm25_index = None
        self._bm25_documents = []
        self._bm25_doc_ids = []

        logger.info(
            "HybridSearchService initialized",
            collection=collection_name,
            weights=f"dense={dense_weight}, sparse={sparse_weight}, bm25={bm25_weight}",
            rrf_k=rrf_k,
        )

    def build_bm25_index(
        self,
        documents: List[Dict[str, Any]],
    ):
        """
        Build BM25 index from documents.

        Args:
            documents: List of dicts with 'id', 'content', 'metadata'
        """
        logger.info("Building BM25 index", num_docs=len(documents))

        # Extract and tokenize content
        self._bm25_doc_ids = [doc["id"] for doc in documents]
        self._bm25_documents = [doc["content"] for doc in documents]

        # Tokenize (simple whitespace tokenization)
        tokenized_corpus = [
            doc.lower().split() for doc in self._bm25_documents
        ]

        # Build BM25 index
        self._bm25_index = BM25Okapi(tokenized_corpus)

        logger.info("BM25 index built successfully")

    def search(
        self,
        query: str,
        top_k: int = 10,
        top_k_retrieval: int = 100,
        filter_expr: Optional[str] = None,
        query_variations: Optional[List[str]] = None,
    ) -> List[HybridSearchResult]:
        """
        Perform hybrid search.

        Args:
            query: Search query
            top_k: Number of final results to return
            top_k_retrieval: Number of candidates from each method
            filter_expr: Optional filter expression
            query_variations: Optional query expansions

        Returns:
            List of hybrid search results
        """
        logger.info(
            "Performing hybrid search",
            query=query[:100],
            top_k=top_k,
            top_k_retrieval=top_k_retrieval,
        )

        # Use query variations if provided, otherwise just the original
        queries = [query] + (query_variations or [])

        # Collect results from all methods
        all_results = {
            "dense": [],
            "sparse": [],
            "bm25": [],
        }

        # Search with each query variation
        for q in queries:
            # 1. Dense vector search
            dense_results = self._search_dense(
                q,
                top_k=top_k_retrieval,
                filter_expr=filter_expr,
            )
            all_results["dense"].extend(dense_results)

            # 2. Sparse vector search
            sparse_results = self._search_sparse(
                q,
                top_k=top_k_retrieval,
                filter_expr=filter_expr,
            )
            all_results["sparse"].extend(sparse_results)

            # 3. BM25 search
            bm25_results = self._search_bm25(
                q,
                top_k=top_k_retrieval,
            )
            all_results["bm25"].extend(bm25_results)

        # Apply Reciprocal Rank Fusion
        fused_results = self._reciprocal_rank_fusion(
            all_results,
            top_k=top_k,
        )

        logger.info(
            "Hybrid search completed",
            num_results=len(fused_results),
        )

        return fused_results

    def _search_dense(
        self,
        query: str,
        top_k: int,
        filter_expr: Optional[str],
    ) -> List[SearchResult]:
        """Search using dense vectors."""
        try:
            # Generate query embedding
            embedding_result = self.embedding_service.embed_texts(
                query,
                return_sparse=False,
                return_colbert=False,
            )

            # Search
            results = self.vector_store.search_dense(
                collection_name=self.collection_name,
                query_vector=embedding_result.dense_embedding,
                top_k=top_k,
                filter_expr=filter_expr,
            )

            return results

        except Exception as e:
            logger.error("Dense search failed", error=str(e))
            return []

    def _search_sparse(
        self,
        query: str,
        top_k: int,
        filter_expr: Optional[str],
    ) -> List[SearchResult]:
        """Search using sparse vectors."""
        try:
            # Generate query embedding with sparse
            embedding_result = self.embedding_service.embed_texts(
                query,
                return_sparse=True,
                return_colbert=False,
            )

            if not embedding_result.sparse_embedding:
                return []

            # Search
            results = self.vector_store.search_sparse(
                collection_name=self.collection_name,
                query_vector=embedding_result.sparse_embedding,
                top_k=top_k,
                filter_expr=filter_expr,
            )

            return results

        except Exception as e:
            logger.error("Sparse search failed", error=str(e))
            return []

    def _search_bm25(
        self,
        query: str,
        top_k: int,
    ) -> List[SearchResult]:
        """Search using BM25."""
        if self._bm25_index is None:
            logger.warning("BM25 index not built, skipping BM25 search")
            return []

        try:
            # Tokenize query
            tokenized_query = query.lower().split()

            # Get scores
            scores = self._bm25_index.get_scores(tokenized_query)

            # Get top-k indices
            top_indices = np.argsort(scores)[::-1][:top_k]

            # Build results
            results = []
            for idx in top_indices:
                if scores[idx] > 0:  # Only include non-zero scores
                    results.append(
                        SearchResult(
                            id=self._bm25_doc_ids[idx],
                            score=float(scores[idx]),
                            content=self._bm25_documents[idx],
                            metadata={},
                        )
                    )

            return results

        except Exception as e:
            logger.error("BM25 search failed", error=str(e))
            return []

    def _reciprocal_rank_fusion(
        self,
        method_results: Dict[str, List[SearchResult]],
        top_k: int,
    ) -> List[HybridSearchResult]:
        """
        Combine results using Reciprocal Rank Fusion.

        RRF score = Σ(1 / (k + rank)) for each method
        where k is a constant (typically 60).
        """
        # Deduplicate results per method and assign ranks
        method_rankings = {}

        for method, results in method_results.items():
            # Deduplicate by ID, keeping highest score
            seen = {}
            for result in results:
                if result.id not in seen or result.score > seen[result.id].score:
                    seen[result.id] = result

            # Sort by score and assign ranks
            sorted_results = sorted(
                seen.values(),
                key=lambda x: x.score,
                reverse=True,
            )

            method_rankings[method] = {
                result.id: (rank + 1, result)
                for rank, result in enumerate(sorted_results)
            }

        # Calculate RRF scores
        rrf_scores = defaultdict(float)
        result_map = {}
        method_score_map = defaultdict(dict)

        for method, rankings in method_rankings.items():
            weight = self._get_weight(method)

            for doc_id, (rank, result) in rankings.items():
                rrf_score = weight / (self.rrf_k + rank)
                rrf_scores[doc_id] += rrf_score
                method_score_map[doc_id][method] = rrf_score

                # Store result data (use first occurrence)
                if doc_id not in result_map:
                    result_map[doc_id] = result

        # Sort by RRF score and get top-k
        sorted_ids = sorted(
            rrf_scores.items(),
            key=lambda x: x[1],
            reverse=True,
        )[:top_k]

        # Build final results
        final_results = []
        for doc_id, score in sorted_ids:
            result = result_map[doc_id]
            final_results.append(
                HybridSearchResult(
                    id=result.id,
                    score=score,
                    content=result.content,
                    metadata=result.metadata,
                    method_scores=method_score_map[doc_id],
                )
            )

        return final_results

    def _get_weight(self, method: str) -> float:
        """Get weight for a search method."""
        weights = {
            "dense": self.dense_weight,
            "sparse": self.sparse_weight,
            "bm25": self.bm25_weight,
        }
        return weights.get(method, 1.0)

    async def search_async(
        self,
        query: str,
        top_k: int = 10,
        top_k_retrieval: int = 100,
        filter_expr: Optional[str] = None,
        query_variations: Optional[List[str]] = None,
    ) -> List[HybridSearchResult]:
        """
        Perform async hybrid search.

        Args:
            query: Search query
            top_k: Number of final results
            top_k_retrieval: Number of candidates from each method
            filter_expr: Optional filter
            query_variations: Optional query expansions

        Returns:
            List of hybrid search results
        """
        # Run in executor to avoid blocking
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.search(
                query,
                top_k,
                top_k_retrieval,
                filter_expr,
                query_variations,
            ),
        )
