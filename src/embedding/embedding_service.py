"""
Embedding service with pluggable backends.
Primary: BGE-M3 (dense + sparse + ColBERT in one model)
Alternatives: Voyage-3, Jina CLIP v2
"""
import asyncio
from typing import List, Dict, Any, Optional, Tuple, Union
from dataclasses import dataclass
import hashlib
import json

import numpy as np
from tenacity import retry, stop_after_attempt, wait_exponential

from configs.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class EmbeddingResult:
    """Container for embedding results."""
    dense_embedding: np.ndarray  # Dense vector (1024-dim for BGE-M3)
    sparse_embedding: Optional[Dict[int, float]] = None  # Sparse vector (for BGE-M3)
    colbert_embedding: Optional[np.ndarray] = None  # ColBERT vectors (for BGE-M3)
    metadata: Optional[Dict[str, Any]] = None


class EmbeddingService:
    """
    Service for generating embeddings with multiple backend support.
    """

    def __init__(
        self,
        model_name: str = "BAAI/bge-m3",
        device: str = "cpu",
        batch_size: int = 32,
        cache_enabled: bool = True,
        redis_client: Optional[Any] = None,
    ):
        """
        Initialize embedding service.

        Args:
            model_name: Model to use (BAAI/bge-m3, voyage-3, jinaai/jina-clip-v2)
            device: Device for model (cpu, cuda, mps)
            batch_size: Batch size for encoding
            cache_enabled: Enable Redis caching
            redis_client: Redis client for caching
        """
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.cache_enabled = cache_enabled
        self.redis_client = redis_client

        self._model = None
        self._is_bge_m3 = "bge-m3" in model_name.lower()

        logger.info(
            "EmbeddingService initialized",
            model=model_name,
            device=device,
            batch_size=batch_size,
            cache_enabled=cache_enabled,
        )

    def _load_model(self):
        """Lazy load the embedding model."""
        if self._model is not None:
            return

        try:
            if self._is_bge_m3:
                # Load BGE-M3 using FlagEmbedding
                from FlagEmbedding import BGEM3FlagModel

                self._model = BGEM3FlagModel(
                    self.model_name,
                    use_fp16=self.device != "cpu",
                    device=self.device,
                )
                logger.info("BGE-M3 model loaded successfully")
            else:
                # Load other models using sentence-transformers
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(
                    self.model_name,
                    device=self.device,
                )
                logger.info("Sentence transformer model loaded successfully")

        except Exception as e:
            logger.error("Failed to load embedding model", error=str(e))
            raise

    def embed_texts(
        self,
        texts: Union[str, List[str]],
        return_sparse: bool = True,
        return_colbert: bool = False,
    ) -> Union[EmbeddingResult, List[EmbeddingResult]]:
        """
        Generate embeddings for text(s).

        Args:
            texts: Single text or list of texts
            return_sparse: Return sparse embeddings (BGE-M3 only)
            return_colbert: Return ColBERT embeddings (BGE-M3 only)

        Returns:
            EmbeddingResult or list of EmbeddingResults
        """
        self._load_model()

        # Handle single text
        single_input = isinstance(texts, str)
        if single_input:
            texts = [texts]

        # Check cache
        if self.cache_enabled and self.redis_client:
            cached_results = self._check_cache(texts)
            if cached_results:
                return cached_results[0] if single_input else cached_results

        # Generate embeddings
        if self._is_bge_m3:
            results = self._embed_with_bge_m3(
                texts,
                return_sparse=return_sparse,
                return_colbert=return_colbert,
            )
        else:
            results = self._embed_with_sentence_transformer(texts)

        # Cache results
        if self.cache_enabled and self.redis_client:
            self._cache_results(texts, results)

        logger.info(
            "Embeddings generated",
            num_texts=len(texts),
            model=self.model_name,
        )

        return results[0] if single_input else results

    def _embed_with_bge_m3(
        self,
        texts: List[str],
        return_sparse: bool = True,
        return_colbert: bool = False,
    ) -> List[EmbeddingResult]:
        """Generate embeddings using BGE-M3 (dense + sparse + ColBERT)."""
        results = []

        # Process in batches
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]

            # Encode with BGE-M3
            output = self._model.encode(
                batch,
                batch_size=self.batch_size,
                max_length=8192,  # BGE-M3 supports 8K context
                return_dense=True,
                return_sparse=return_sparse,
                return_colbert_vecs=return_colbert,
            )

            # Extract embeddings
            for j in range(len(batch)):
                dense = output["dense_vecs"][j]
                sparse = output["lexical_weights"][j] if return_sparse else None
                colbert = output["colbert_vecs"][j] if return_colbert else None

                results.append(
                    EmbeddingResult(
                        dense_embedding=dense,
                        sparse_embedding=sparse,
                        colbert_embedding=colbert,
                    )
                )

        return results

    def _embed_with_sentence_transformer(
        self,
        texts: List[str],
    ) -> List[EmbeddingResult]:
        """Generate dense embeddings using sentence-transformers."""
        embeddings = self._model.encode(
            texts,
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
        )

        results = [
            EmbeddingResult(dense_embedding=emb)
            for emb in embeddings
        ]

        return results

    async def embed_texts_async(
        self,
        texts: List[str],
        return_sparse: bool = True,
        return_colbert: bool = False,
    ) -> List[EmbeddingResult]:
        """
        Generate embeddings asynchronously.

        Args:
            texts: List of texts to embed
            return_sparse: Return sparse embeddings
            return_colbert: Return ColBERT embeddings

        Returns:
            List of EmbeddingResults
        """
        # Run in executor to avoid blocking
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.embed_texts(texts, return_sparse, return_colbert),
        )

    def _check_cache(self, texts: List[str]) -> Optional[List[EmbeddingResult]]:
        """Check if embeddings are cached in Redis."""
        if not self.redis_client:
            return None

        try:
            results = []
            all_cached = True

            for text in texts:
                cache_key = self._get_cache_key(text)
                cached = self.redis_client.get(cache_key)

                if cached:
                    result = self._deserialize_embedding(cached)
                    results.append(result)
                else:
                    all_cached = False
                    break

            return results if all_cached else None

        except Exception as e:
            logger.warning("Cache check failed", error=str(e))
            return None

    def _cache_results(
        self,
        texts: List[str],
        results: List[EmbeddingResult],
    ):
        """Cache embedding results in Redis."""
        if not self.redis_client:
            return

        try:
            for text, result in zip(texts, results):
                cache_key = self._get_cache_key(text)
                serialized = self._serialize_embedding(result)

                # Cache for 24 hours
                self.redis_client.setex(
                    cache_key,
                    86400,
                    serialized,
                )

        except Exception as e:
            logger.warning("Caching failed", error=str(e))

    def _get_cache_key(self, text: str) -> str:
        """Generate cache key for text."""
        text_hash = hashlib.sha256(text.encode()).hexdigest()
        return f"emb:{self.model_name}:{text_hash}"

    def _serialize_embedding(self, result: EmbeddingResult) -> bytes:
        """Serialize embedding result for caching."""
        data = {
            "dense": result.dense_embedding.tolist(),
            "sparse": result.sparse_embedding,
            "colbert": result.colbert_embedding.tolist() if result.colbert_embedding is not None else None,
            "metadata": result.metadata,
        }
        return json.dumps(data).encode()

    def _deserialize_embedding(self, data: bytes) -> EmbeddingResult:
        """Deserialize cached embedding result."""
        parsed = json.loads(data.decode())
        return EmbeddingResult(
            dense_embedding=np.array(parsed["dense"]),
            sparse_embedding=parsed.get("sparse"),
            colbert_embedding=np.array(parsed["colbert"]) if parsed.get("colbert") else None,
            metadata=parsed.get("metadata"),
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    def embed_with_retry(
        self,
        texts: Union[str, List[str]],
        return_sparse: bool = True,
        return_colbert: bool = False,
    ) -> Union[EmbeddingResult, List[EmbeddingResult]]:
        """
        Generate embeddings with automatic retry on failure.

        Args:
            texts: Single text or list of texts
            return_sparse: Return sparse embeddings
            return_colbert: Return ColBERT embeddings

        Returns:
            EmbeddingResult or list of EmbeddingResults
        """
        return self.embed_texts(texts, return_sparse, return_colbert)

    def get_embedding_dimension(self) -> int:
        """Get the dimension of dense embeddings."""
        self._load_model()

        if self._is_bge_m3:
            return 1024  # BGE-M3 uses 1024 dimensions
        else:
            # Get dimension from model
            return self._model.get_sentence_embedding_dimension()
