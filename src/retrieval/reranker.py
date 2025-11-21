"""
Reranking service with two-stage architecture.
Stage 1: Fast retrieval (BM25 + vectors) → 100-200 candidates
Stage 2: Cross-encoder reranking → final top-k

Supports: BGE-reranker-v2-m3, Cohere Rerank 3.5, Jina reranker-v2
"""
from typing import List, Dict, Any, Optional, Literal
from dataclasses import dataclass

import numpy as np
from tenacity import retry, stop_after_attempt, wait_exponential

from configs.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class RerankResult:
    """Container for reranking results."""
    id: str
    score: float
    content: str
    metadata: Dict[str, Any]
    original_score: float
    rank: int


class RerankerService:
    """
    Two-stage reranking service with multiple backend support.
    """

    def __init__(
        self,
        model_type: Literal["bge", "cohere", "jina"] = "bge",
        model_name: str = "BAAI/bge-reranker-v2-m3",
        device: str = "cpu",
        api_key: Optional[str] = None,
    ):
        """
        Initialize reranker service.

        Args:
            model_type: Type of reranker (bge, cohere, jina)
            model_name: Model name/identifier
            device: Device for local models (cpu, cuda)
            api_key: API key for Cohere/Jina
        """
        self.model_type = model_type
        self.model_name = model_name
        self.device = device
        self.api_key = api_key

        self._model = None
        self._client = None

        logger.info(
            "RerankerService initialized",
            model_type=model_type,
            model_name=model_name,
            device=device,
        )

    def _load_model(self):
        """Lazy load the reranker model."""
        if self._model is not None or self._client is not None:
            return

        try:
            if self.model_type == "bge":
                self._load_bge_reranker()
            elif self.model_type == "cohere":
                self._load_cohere_client()
            elif self.model_type == "jina":
                self._load_jina_client()
            else:
                raise ValueError(f"Unknown reranker type: {self.model_type}")

        except Exception as e:
            logger.error("Failed to load reranker", error=str(e))
            raise

    def _load_bge_reranker(self):
        """Load BGE reranker using FlagEmbedding."""
        try:
            from FlagEmbedding import FlagReranker

            self._model = FlagReranker(
                self.model_name,
                use_fp16=self.device != "cpu",
                device=self.device,
            )

            logger.info("BGE reranker loaded successfully")

        except ImportError:
            logger.warning("FlagEmbedding not available, trying sentence-transformers")
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(
                self.model_name,
                device=self.device,
            )

            logger.info("Cross-encoder loaded successfully")

    def _load_cohere_client(self):
        """Load Cohere client."""
        try:
            import cohere

            if not self.api_key:
                raise ValueError("Cohere API key required")

            self._client = cohere.Client(self.api_key)

            logger.info("Cohere client initialized")

        except ImportError:
            logger.error("cohere package not installed")
            raise

    def _load_jina_client(self):
        """Load Jina client."""
        try:
            # Jina uses HTTP API
            import httpx

            if not self.api_key:
                raise ValueError("Jina API key required")

            self._client = httpx.Client(
                base_url="https://api.jina.ai/v1",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
            )

            logger.info("Jina client initialized")

        except ImportError:
            logger.error("httpx package not installed")
            raise

    def rerank(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_k: int = 10,
        instructions: Optional[str] = None,
    ) -> List[RerankResult]:
        """
        Rerank candidates using cross-encoder.

        Args:
            query: Search query
            candidates: List of candidate dicts with 'id', 'content', 'score', 'metadata'
            top_k: Number of results to return
            instructions: Optional reranking instructions (e.g., "prefer recent docs")

        Returns:
            List of reranked results
        """
        self._load_model()

        if not candidates:
            return []

        logger.info(
            "Reranking candidates",
            query=query[:100],
            num_candidates=len(candidates),
            top_k=top_k,
        )

        # Apply instructions if provided
        effective_query = query
        if instructions:
            effective_query = f"{instructions}\n\nQuery: {query}"

        # Rerank based on model type
        if self.model_type == "bge":
            results = self._rerank_with_bge(effective_query, candidates, top_k)
        elif self.model_type == "cohere":
            results = self._rerank_with_cohere(effective_query, candidates, top_k)
        elif self.model_type == "jina":
            results = self._rerank_with_jina(effective_query, candidates, top_k)
        else:
            results = []

        logger.info(
            "Reranking completed",
            num_results=len(results),
        )

        return results

    def _rerank_with_bge(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_k: int,
    ) -> List[RerankResult]:
        """Rerank using BGE reranker."""
        try:
            # Prepare pairs
            pairs = [[query, cand["content"]] for cand in candidates]

            # Compute scores
            if hasattr(self._model, "compute_score"):
                # FlagReranker
                scores = self._model.compute_score(
                    pairs,
                    normalize=True,
                )
            else:
                # CrossEncoder
                scores = self._model.predict(pairs)

            # Convert to list if numpy array
            if isinstance(scores, np.ndarray):
                scores = scores.tolist()

            # Ensure scores is a list
            if not isinstance(scores, list):
                scores = [scores]

            # Combine with candidates
            scored_candidates = [
                (score, cand) for score, cand in zip(scores, candidates)
            ]

            # Sort by score
            scored_candidates.sort(key=lambda x: x[0], reverse=True)

            # Get top-k
            results = []
            for rank, (score, cand) in enumerate(scored_candidates[:top_k]):
                results.append(
                    RerankResult(
                        id=cand["id"],
                        score=float(score),
                        content=cand["content"],
                        metadata=cand.get("metadata", {}),
                        original_score=cand.get("score", 0.0),
                        rank=rank + 1,
                    )
                )

            return results

        except Exception as e:
            logger.error("BGE reranking failed", error=str(e))
            # Fallback: return original ordering
            return self._fallback_rerank(candidates, top_k)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    def _rerank_with_cohere(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_k: int,
    ) -> List[RerankResult]:
        """Rerank using Cohere Rerank API."""
        try:
            # Prepare documents
            documents = [cand["content"] for cand in candidates]

            # Call Cohere API
            response = self._client.rerank(
                query=query,
                documents=documents,
                top_n=top_k,
                model="rerank-english-v3.0",
            )

            # Build results
            results = []
            for rank, result in enumerate(response.results):
                cand = candidates[result.index]
                results.append(
                    RerankResult(
                        id=cand["id"],
                        score=result.relevance_score,
                        content=cand["content"],
                        metadata=cand.get("metadata", {}),
                        original_score=cand.get("score", 0.0),
                        rank=rank + 1,
                    )
                )

            return results

        except Exception as e:
            logger.error("Cohere reranking failed", error=str(e))
            return self._fallback_rerank(candidates, top_k)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    def _rerank_with_jina(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_k: int,
    ) -> List[RerankResult]:
        """Rerank using Jina Reranker API."""
        try:
            # Prepare request
            documents = [cand["content"] for cand in candidates]

            payload = {
                "model": "jina-reranker-v2-base-multilingual",
                "query": query,
                "documents": documents,
                "top_n": top_k,
            }

            # Call Jina API
            response = self._client.post("/rerank", json=payload)
            response.raise_for_status()
            data = response.json()

            # Build results
            results = []
            for rank, result in enumerate(data["results"]):
                cand = candidates[result["index"]]
                results.append(
                    RerankResult(
                        id=cand["id"],
                        score=result["relevance_score"],
                        content=cand["content"],
                        metadata=cand.get("metadata", {}),
                        original_score=cand.get("score", 0.0),
                        rank=rank + 1,
                    )
                )

            return results

        except Exception as e:
            logger.error("Jina reranking failed", error=str(e))
            return self._fallback_rerank(candidates, top_k)

    def _fallback_rerank(
        self,
        candidates: List[Dict[str, Any]],
        top_k: int,
    ) -> List[RerankResult]:
        """Fallback: return candidates in original order."""
        logger.warning("Using fallback reranking")

        results = []
        for rank, cand in enumerate(candidates[:top_k]):
            results.append(
                RerankResult(
                    id=cand["id"],
                    score=cand.get("score", 0.0),
                    content=cand["content"],
                    metadata=cand.get("metadata", {}),
                    original_score=cand.get("score", 0.0),
                    rank=rank + 1,
                )
            )

        return results

    def apply_business_rules(
        self,
        results: List[RerankResult],
        rules: Dict[str, Any],
    ) -> List[RerankResult]:
        """
        Apply business rules as score modifiers.

        Args:
            results: Reranked results
            rules: Dict of rules (e.g., {"prefer_recent": True, "boost_source": "arxiv"})

        Returns:
            Results with modified scores
        """
        logger.info("Applying business rules", rules=rules)

        modified_results = []

        for result in results:
            score = result.score
            metadata = result.metadata

            # Example rule: boost recent documents
            if rules.get("prefer_recent"):
                if "timestamp" in metadata:
                    # Simple recency boost (can be more sophisticated)
                    age_days = metadata.get("age_days", 0)
                    recency_boost = max(0, 1.0 - (age_days / 365.0))
                    score *= (1.0 + recency_boost * 0.2)

            # Example rule: boost specific source
            if "boost_source" in rules:
                preferred_source = rules["boost_source"]
                if metadata.get("source") == preferred_source:
                    score *= 1.3

            modified_results.append(
                RerankResult(
                    id=result.id,
                    score=score,
                    content=result.content,
                    metadata=result.metadata,
                    original_score=result.original_score,
                    rank=result.rank,
                )
            )

        # Re-sort by modified scores
        modified_results.sort(key=lambda x: x.score, reverse=True)

        # Update ranks
        for rank, result in enumerate(modified_results):
            result.rank = rank + 1

        return modified_results
