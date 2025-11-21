"""
Vector store abstraction layer.
Supports Milvus (primary), with easy swap to Qdrant or Pinecone.
"""
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
import numpy as np

from configs.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class SearchResult:
    """Container for search results."""
    id: str
    score: float
    content: str
    metadata: Dict[str, Any]


class VectorStore(ABC):
    """Abstract base class for vector stores."""

    @abstractmethod
    def create_collection(
        self,
        collection_name: str,
        dimension: int,
        **kwargs,
    ) -> bool:
        """Create a new collection."""
        pass

    @abstractmethod
    def insert(
        self,
        collection_name: str,
        ids: List[str],
        dense_vectors: List[np.ndarray],
        contents: List[str],
        metadata: List[Dict[str, Any]],
        sparse_vectors: Optional[List[Dict[int, float]]] = None,
    ) -> bool:
        """Insert vectors into collection."""
        pass

    @abstractmethod
    def search_dense(
        self,
        collection_name: str,
        query_vector: np.ndarray,
        top_k: int = 10,
        filter_expr: Optional[str] = None,
    ) -> List[SearchResult]:
        """Search using dense vectors."""
        pass

    @abstractmethod
    def search_sparse(
        self,
        collection_name: str,
        query_vector: Dict[int, float],
        top_k: int = 10,
        filter_expr: Optional[str] = None,
    ) -> List[SearchResult]:
        """Search using sparse vectors."""
        pass

    @abstractmethod
    def delete(
        self,
        collection_name: str,
        ids: List[str],
    ) -> bool:
        """Delete vectors by IDs."""
        pass

    @abstractmethod
    def collection_exists(self, collection_name: str) -> bool:
        """Check if collection exists."""
        pass


class MilvusVectorStore(VectorStore):
    """
    Milvus vector store implementation.
    Supports sub-10ms p50 latency at billions of vectors.
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 19530,
        user: str = "root",
        password: str = "Milvus",
    ):
        """
        Initialize Milvus connection.

        Args:
            host: Milvus host
            port: Milvus port
            user: Username
            password: Password
        """
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self._client = None

        logger.info(
            "MilvusVectorStore initialized",
            host=host,
            port=port,
        )

    def _connect(self):
        """Establish connection to Milvus."""
        if self._client is not None:
            return

        try:
            from pymilvus import connections, utility

            connections.connect(
                alias="default",
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password,
            )

            self._client = connections
            logger.info("Connected to Milvus successfully")

        except ImportError:
            logger.error("pymilvus not installed")
            raise
        except Exception as e:
            logger.error("Failed to connect to Milvus", error=str(e))
            raise

    def create_collection(
        self,
        collection_name: str,
        dimension: int,
        metric_type: str = "COSINE",
        index_type: str = "HNSW",
        **kwargs,
    ) -> bool:
        """
        Create a Milvus collection with dense and sparse vector fields.

        Args:
            collection_name: Name of the collection
            dimension: Dimension of dense vectors
            metric_type: Metric type (COSINE, IP, L2)
            index_type: Index type (HNSW, IVF_FLAT, etc.)
            **kwargs: Additional parameters

        Returns:
            True if successful
        """
        self._connect()

        try:
            from pymilvus import (
                Collection,
                CollectionSchema,
                FieldSchema,
                DataType,
                utility,
            )

            # Check if collection exists
            if utility.has_collection(collection_name):
                logger.warning(
                    "Collection already exists",
                    collection=collection_name,
                )
                return True

            # Define schema
            fields = [
                FieldSchema(name="id", dtype=DataType.VARCHAR, is_primary=True, max_length=65535),
                FieldSchema(name="dense_vector", dtype=DataType.FLOAT_VECTOR, dim=dimension),
                FieldSchema(name="sparse_vector", dtype=DataType.SPARSE_FLOAT_VECTOR),
                FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535),
                FieldSchema(name="metadata", dtype=DataType.JSON),
            ]

            schema = CollectionSchema(
                fields=fields,
                description=f"Multimodal RAG collection: {collection_name}",
            )

            # Create collection
            collection = Collection(
                name=collection_name,
                schema=schema,
            )

            # Create index for dense vectors
            dense_index_params = {
                "metric_type": metric_type,
                "index_type": index_type,
                "params": {"M": 16, "efConstruction": 256},
            }

            collection.create_index(
                field_name="dense_vector",
                index_params=dense_index_params,
            )

            # Create index for sparse vectors
            sparse_index_params = {
                "index_type": "SPARSE_INVERTED_INDEX",
                "metric_type": "IP",
            }

            collection.create_index(
                field_name="sparse_vector",
                index_params=sparse_index_params,
            )

            logger.info(
                "Collection created successfully",
                collection=collection_name,
                dimension=dimension,
            )

            return True

        except Exception as e:
            logger.error("Failed to create collection", error=str(e))
            raise

    def insert(
        self,
        collection_name: str,
        ids: List[str],
        dense_vectors: List[np.ndarray],
        contents: List[str],
        metadata: List[Dict[str, Any]],
        sparse_vectors: Optional[List[Dict[int, float]]] = None,
    ) -> bool:
        """
        Insert vectors into Milvus collection.

        Args:
            collection_name: Collection name
            ids: List of IDs
            dense_vectors: List of dense vectors
            contents: List of text contents
            metadata: List of metadata dicts
            sparse_vectors: Optional list of sparse vectors

        Returns:
            True if successful
        """
        self._connect()

        try:
            from pymilvus import Collection

            collection = Collection(collection_name)

            # Prepare data
            data = [
                ids,
                dense_vectors,
                sparse_vectors if sparse_vectors else [{}] * len(ids),
                contents,
                metadata,
            ]

            # Insert
            collection.insert(data)
            collection.flush()

            logger.info(
                "Vectors inserted",
                collection=collection_name,
                count=len(ids),
            )

            return True

        except Exception as e:
            logger.error("Failed to insert vectors", error=str(e))
            raise

    def search_dense(
        self,
        collection_name: str,
        query_vector: np.ndarray,
        top_k: int = 10,
        filter_expr: Optional[str] = None,
    ) -> List[SearchResult]:
        """
        Search using dense vectors.

        Args:
            collection_name: Collection name
            query_vector: Query vector
            top_k: Number of results to return
            filter_expr: Optional filter expression

        Returns:
            List of search results
        """
        self._connect()

        try:
            from pymilvus import Collection

            collection = Collection(collection_name)
            collection.load()

            search_params = {
                "metric_type": "COSINE",
                "params": {"ef": 128},
            }

            results = collection.search(
                data=[query_vector.tolist()],
                anns_field="dense_vector",
                param=search_params,
                limit=top_k,
                expr=filter_expr,
                output_fields=["id", "content", "metadata"],
            )

            # Parse results
            search_results = []
            for hits in results:
                for hit in hits:
                    search_results.append(
                        SearchResult(
                            id=hit.entity.get("id"),
                            score=hit.score,
                            content=hit.entity.get("content"),
                            metadata=hit.entity.get("metadata", {}),
                        )
                    )

            logger.info(
                "Dense search completed",
                collection=collection_name,
                results=len(search_results),
            )

            return search_results

        except Exception as e:
            logger.error("Dense search failed", error=str(e))
            raise

    def search_sparse(
        self,
        collection_name: str,
        query_vector: Dict[int, float],
        top_k: int = 10,
        filter_expr: Optional[str] = None,
    ) -> List[SearchResult]:
        """
        Search using sparse vectors.

        Args:
            collection_name: Collection name
            query_vector: Sparse query vector
            top_k: Number of results to return
            filter_expr: Optional filter expression

        Returns:
            List of search results
        """
        self._connect()

        try:
            from pymilvus import Collection

            collection = Collection(collection_name)
            collection.load()

            search_params = {
                "metric_type": "IP",
                "params": {},
            }

            results = collection.search(
                data=[query_vector],
                anns_field="sparse_vector",
                param=search_params,
                limit=top_k,
                expr=filter_expr,
                output_fields=["id", "content", "metadata"],
            )

            # Parse results
            search_results = []
            for hits in results:
                for hit in hits:
                    search_results.append(
                        SearchResult(
                            id=hit.entity.get("id"),
                            score=hit.score,
                            content=hit.entity.get("content"),
                            metadata=hit.entity.get("metadata", {}),
                        )
                    )

            logger.info(
                "Sparse search completed",
                collection=collection_name,
                results=len(search_results),
            )

            return search_results

        except Exception as e:
            logger.error("Sparse search failed", error=str(e))
            raise

    def delete(
        self,
        collection_name: str,
        ids: List[str],
    ) -> bool:
        """
        Delete vectors by IDs.

        Args:
            collection_name: Collection name
            ids: List of IDs to delete

        Returns:
            True if successful
        """
        self._connect()

        try:
            from pymilvus import Collection

            collection = Collection(collection_name)

            # Build expression for deletion
            id_list = ", ".join([f"'{id}'" for id in ids])
            expr = f"id in [{id_list}]"

            collection.delete(expr)

            logger.info(
                "Vectors deleted",
                collection=collection_name,
                count=len(ids),
            )

            return True

        except Exception as e:
            logger.error("Failed to delete vectors", error=str(e))
            raise

    def collection_exists(self, collection_name: str) -> bool:
        """Check if collection exists."""
        self._connect()

        try:
            from pymilvus import utility

            return utility.has_collection(collection_name)

        except Exception as e:
            logger.error("Failed to check collection", error=str(e))
            return False
