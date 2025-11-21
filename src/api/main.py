"""
FastAPI backend for Multimodal RAG system.
Provides REST API endpoints for document upload, search, and chat.
"""
import os
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime
import tempfile

from fastapi import FastAPI, File, UploadFile, HTTPException, Depends, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
import uvicorn

from configs.config import settings
from configs.logging_config import setup_logging, get_logger
from src.ingestion import DocumentProcessor, ChunkingService
from src.embedding import EmbeddingService
from src.retrieval import MilvusVectorStore, HybridSearchService, RerankerService
from src.memory import MemoryService
from src.api.vlm_service import VLMService
from src.api.rag_pipeline import RAGPipeline
from src.ingestion.media_processors import AudioProcessor
from src.api.audio_endpoint import transcribe_audio_endpoint, TranscriptionResponse

# Setup logging
setup_logging(settings.app.log_level)
logger = get_logger(__name__)

# Initialize FastAPI
app = FastAPI(
    title=settings.app.app_name,
    version=settings.app.app_version,
    description="Production Multimodal RAG System",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global services (initialized on startup)
services = {}


# Request/Response Models
class DocumentUploadResponse(BaseModel):
    """Response for document upload."""
    doc_id: str
    filename: str
    doc_type: str
    num_chunks: int
    message: str


class SearchRequest(BaseModel):
    """Request for search endpoint."""
    query: str = Field(..., description="Search query")
    top_k: int = Field(10, description="Number of results", ge=1, le=100)
    filter_expr: Optional[str] = Field(None, description="Filter expression")


class SearchResponse(BaseModel):
    """Response for search endpoint."""
    results: List[Dict[str, Any]]
    num_results: int
    query: str


class ChatRequest(BaseModel):
    """Request for chat endpoint."""
    query: str = Field(..., description="User question")
    user_id: Optional[str] = Field(None, description="User identifier")
    session_id: Optional[str] = Field(None, description="Session identifier")
    top_k: int = Field(10, description="Number of results", ge=1, le=50)
    use_memory: bool = Field(True, description="Use conversation memory")
    use_reranking: bool = Field(True, description="Use reranking")


class ChatResponse(BaseModel):
    """Response for chat endpoint."""
    answer: str
    citations: List[Dict[str, Any]]
    metadata: Dict[str, Any]


# API Key validation
async def verify_api_key(x_api_key: str = Header(None)):
    """Verify API key if authentication is enabled."""
    if not settings.security.api_key_enabled:
        return True

    if not x_api_key or x_api_key not in settings.security.api_keys:
        raise HTTPException(status_code=403, detail="Invalid API key")

    return True


@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    logger.info("Initializing services...")

    try:
        # Document processor
        services["document_processor"] = DocumentProcessor(
            use_docling=settings.document_processing.doc_processor == "docling",
            docling_dpi=settings.document_processing.docling_dpi,
            max_file_size_mb=settings.document_processing.max_file_size_mb,
        )

        # Chunking service
        services["chunking_service"] = ChunkingService(
            strategy=settings.document_processing.chunking_strategy,
            chunk_size=settings.document_processing.chunk_size,
            chunk_overlap=settings.document_processing.chunk_overlap,
        )

        # Redis client for caching
        redis_client = None
        if settings.embedding.embedding_cache_enabled:
            try:
                import redis
                redis_client = redis.Redis(
                    host=settings.redis.redis_host,
                    port=settings.redis.redis_port,
                    db=settings.redis.redis_db,
                    password=settings.redis.redis_password if settings.redis.redis_password else None,
                    decode_responses=False,
                )
                # Test connection
                redis_client.ping()
                logger.info("Redis client connected successfully")
            except Exception as e:
                logger.warning(f"Redis connection failed, caching disabled: {e}")
                redis_client = None

        # Embedding service
        services["embedding_service"] = EmbeddingService(
            model_name=settings.embedding.embedding_model,
            device=settings.embedding.embedding_device,
            batch_size=settings.embedding.embedding_batch_size,
            cache_enabled=settings.embedding.embedding_cache_enabled,
            redis_client=redis_client,
        )

        # Vector store
        services["vector_store"] = MilvusVectorStore(
            host=settings.milvus.milvus_host,
            port=settings.milvus.milvus_port,
            user=settings.milvus.milvus_user,
            password=settings.milvus.milvus_password,
        )

        # Create collection if needed
        if not services["vector_store"].collection_exists(settings.milvus.milvus_collection):
            services["vector_store"].create_collection(
                collection_name=settings.milvus.milvus_collection,
                dimension=settings.embedding.embedding_dim,
                metric_type=settings.milvus.milvus_metric_type,
                index_type=settings.milvus.milvus_index_type,
            )

        # Hybrid search
        services["hybrid_search"] = HybridSearchService(
            vector_store=services["vector_store"],
            embedding_service=services["embedding_service"],
            collection_name=settings.milvus.milvus_collection,
            dense_weight=settings.retrieval.dense_weight,
            sparse_weight=settings.retrieval.sparse_weight,
            bm25_weight=1.0 - settings.retrieval.dense_weight - settings.retrieval.sparse_weight,
            rrf_k=settings.retrieval.hybrid_fusion_k,
        )

        # Reranker
        services["reranker"] = RerankerService(
            model_type="bge",
            model_name=settings.reranker.reranker_model,
            device=settings.embedding.embedding_device,
        )

        # Memory service
        memory_vector_config = {
            "host": settings.milvus.milvus_host,
            "port": settings.milvus.milvus_port,
            "user": settings.milvus.milvus_user,
            "password": settings.milvus.milvus_password,
        }
        memory_graph_config = {
            "host": settings.redis.redis_host,
            "port": settings.redis.redis_port,
            "password": settings.redis.redis_password if settings.redis.redis_password else None,
        }
        services["memory_service"] = MemoryService(
            vector_store_config=memory_vector_config,
            graph_store_config=memory_graph_config,
            enabled=settings.memory.mem0_enabled,
        )

        # VLM service
        services["vlm_service"] = VLMService(
            provider=settings.vlm.vlm_provider,
            model_name=settings.vlm.vlm_model,
            device=settings.vlm.vlm_device,
            max_tokens=settings.vlm.vlm_max_tokens,
            temperature=settings.vlm.vlm_temperature,
            api_key=settings.vlm.openai_api_key,
        )

        # Audio processor for voice input
        services["audio_processor"] = AudioProcessor(
            model_size=settings.media_processing.audio_model,
            device=settings.media_processing.audio_device,
            compute_type=settings.media_processing.audio_compute_type,
        )

        # RAG pipeline
        services["rag_pipeline"] = RAGPipeline(
            embedding_service=services["embedding_service"],
            vector_store=services["vector_store"],
            hybrid_search=services["hybrid_search"],
            reranker=services["reranker"],
            memory_service=services["memory_service"],
            vlm_service=services["vlm_service"],
            collection_name=settings.milvus.milvus_collection,
        )

        logger.info("All services initialized successfully")

    except Exception as e:
        logger.error("Failed to initialize services", error=str(e))
        raise


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "app": settings.app.app_name,
        "version": settings.app.app_version,
        "timestamp": datetime.now().isoformat(),
    }


@app.post("/documents/upload", response_model=DocumentUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    metadata: Optional[str] = None,
    api_key: bool = Depends(verify_api_key),
):
    """
    Upload and process a document.

    Args:
        file: Document file (PDF, image, audio, video, text)
        metadata: Optional JSON metadata
        api_key: API key validation

    Returns:
        Document upload response with doc_id and processing stats
    """
    logger.info("Document upload started", filename=file.filename)

    tmp_path = None
    try:
        # Save uploaded file temporarily
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = Path(tmp.name)

        # Process document - add source to metadata
        processor = services["document_processor"]
        processed_doc = processor.process_document(tmp_path)

        # Add source field to metadata
        if "source" not in processed_doc.metadata:
            processed_doc.metadata["source"] = file.filename

        # Chunk document
        chunker = services["chunking_service"]
        chunks = chunker.chunk_document(
            content=processed_doc.content,
            doc_id=processed_doc.doc_id,
            metadata=processed_doc.metadata,
        )

        # Generate embeddings
        embedding_service = services["embedding_service"]
        chunk_texts = [chunk.content for chunk in chunks]
        embeddings = embedding_service.embed_texts(chunk_texts, return_sparse=True)

        # Prepare for insertion
        if not isinstance(embeddings, list):
            embeddings = [embeddings]

        ids = [chunk.chunk_id for chunk in chunks]
        dense_vectors = [emb.dense_embedding for emb in embeddings]
        sparse_vectors = [emb.sparse_embedding for emb in embeddings]
        contents = chunk_texts
        metadata_list = [chunk.metadata for chunk in chunks]

        # Insert into vector store
        vector_store = services["vector_store"]
        vector_store.insert(
            collection_name=settings.milvus.milvus_collection,
            ids=ids,
            dense_vectors=dense_vectors,
            contents=contents,
            metadata=metadata_list,
            sparse_vectors=sparse_vectors,
        )

        # Build/update BM25 index for hybrid search
        hybrid_search = services["hybrid_search"]
        documents_for_bm25 = [
            {"id": chunk_id, "content": content, "metadata": meta}
            for chunk_id, content, meta in zip(ids, contents, metadata_list)
        ]

        # If BM25 index doesn't exist, build it; otherwise rebuild with all documents
        # Note: In production, you'd incrementally update this
        if hybrid_search._bm25_index is None:
            hybrid_search.build_bm25_index(documents_for_bm25)
        else:
            # For now, we'll log that we should rebuild
            # In production, implement incremental index update
            logger.info("BM25 index update needed - consider implementing incremental update")

        logger.info(
            "Document uploaded successfully",
            doc_id=processed_doc.doc_id,
            num_chunks=len(chunks),
        )

        return DocumentUploadResponse(
            doc_id=processed_doc.doc_id,
            filename=file.filename,
            doc_type=processed_doc.doc_type.value,
            num_chunks=len(chunks),
            message="Document processed and indexed successfully",
        )

    except Exception as e:
        logger.error("Document upload failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        # Cleanup temporary file
        if tmp_path and tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception as cleanup_error:
                logger.warning(f"Failed to cleanup temp file: {cleanup_error}")


@app.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    api_key: bool = Depends(verify_api_key),
):
    """
    Hybrid search endpoint.

    Args:
        request: Search request
        api_key: API key validation

    Returns:
        Search results
    """
    logger.info("Search request", query=request.query[:100])

    try:
        hybrid_search = services["hybrid_search"]
        results = hybrid_search.search(
            query=request.query,
            top_k=request.top_k,
            filter_expr=request.filter_expr,
        )

        search_results = [
            {
                "id": r.id,
                "score": r.score,
                "content": r.content,
                "metadata": r.metadata,
                "method_scores": r.method_scores,
            }
            for r in results
        ]

        return SearchResponse(
            results=search_results,
            num_results=len(search_results),
            query=request.query,
        )

    except Exception as e:
        logger.error("Search failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    api_key: bool = Depends(verify_api_key),
):
    """
    RAG chat endpoint with memory and citations.

    Args:
        request: Chat request
        api_key: API key validation

    Returns:
        Chat response with answer and citations
    """
    logger.info(
        "Chat request",
        query=request.query[:100],
        user_id=request.user_id,
        session_id=request.session_id,
    )

    try:
        rag_pipeline = services["rag_pipeline"]
        response = rag_pipeline.query(
            query=request.query,
            user_id=request.user_id,
            session_id=request.session_id,
            top_k=request.top_k,
            use_memory=request.use_memory,
            use_reranking=request.use_reranking,
        )

        return ChatResponse(
            answer=response.answer,
            citations=response.citations,
            metadata=response.metadata,
        )

    except Exception as e:
        logger.error("Chat failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(
    file: UploadFile = File(...),
    api_key: bool = Depends(verify_api_key),
):
    """
    Transcribe audio file to text for voice input.

    Args:
        file: Audio file (mp3, wav, m4a, webm, ogg, etc.)
        api_key: API key validation

    Returns:
        Transcription response with text and metadata
    """
    return await transcribe_audio_endpoint(
        file=file,
        api_key=api_key,
        audio_processor=services["audio_processor"],
    )


@app.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    api_key: bool = Depends(verify_api_key),
):
    """
    Delete a document and its chunks.

    Args:
        doc_id: Document identifier
        api_key: API key validation

    Returns:
        Deletion status
    """
    logger.info("Deleting document", doc_id=doc_id)

    try:
        vector_store = services["vector_store"]

        # In production, you'd track chunk IDs per document in a separate metadata store
        # For now, we use a naming convention: doc_id is prefix of chunk_ids
        # This is a limitation - in production, maintain a document->chunks mapping

        # Query to find all chunks with this doc_id as prefix
        # Note: Milvus doesn't support wildcard deletion easily
        # This is a placeholder - in production, maintain a document registry

        logger.warning(
            "Document deletion: Limited implementation. "
            "Consider maintaining document-to-chunks mapping for full deletion support."
        )

        return {
            "status": "partial",
            "doc_id": doc_id,
            "message": "Document deletion initiated. Note: Full deletion requires document-chunks mapping.",
            "recommendation": "Implement document registry for production use",
        }

    except Exception as e:
        logger.error("Document deletion failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/metrics")
async def metrics():
    """
    Prometheus metrics endpoint.

    Returns:
        Metrics in Prometheus format
    """
    # TODO: Implement Prometheus metrics
    return {"message": "Metrics endpoint - implement Prometheus integration"}


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.app.api_host,
        port=settings.app.api_port,
        workers=settings.app.api_workers,
        reload=settings.app.environment == "development",
    )
