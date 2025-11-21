"""
RAG Pipeline orchestrating all components:
- Query preprocessing
- Memory retrieval
- Hybrid search
- Reranking
- Context assembly
- LLM generation with citations
"""
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime
import asyncio

from configs.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class RAGResponse:
    """Container for RAG response."""
    answer: str
    citations: List[Dict[str, Any]]
    retrieved_chunks: List[Dict[str, Any]]
    metadata: Dict[str, Any]


class RAGPipeline:
    """
    Main RAG pipeline coordinating all components.
    """

    def __init__(
        self,
        embedding_service: Any,
        vector_store: Any,
        hybrid_search: Any,
        reranker: Any,
        memory_service: Any,
        vlm_service: Any,
        collection_name: str = "documents",
    ):
        """
        Initialize RAG pipeline.

        Args:
            embedding_service: Embedding service instance
            vector_store: Vector store instance
            hybrid_search: Hybrid search service instance
            reranker: Reranker service instance
            memory_service: Memory service instance
            vlm_service: VLM service instance
            collection_name: Collection to search
        """
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        self.hybrid_search = hybrid_search
        self.reranker = reranker
        self.memory_service = memory_service
        self.vlm_service = vlm_service
        self.collection_name = collection_name

        logger.info("RAGPipeline initialized")

    def query(
        self,
        query: str,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        top_k: int = 10,
        top_k_retrieval: int = 100,
        use_memory: bool = True,
        use_reranking: bool = True,
        filter_expr: Optional[str] = None,
        system_prompt: Optional[str] = None,
    ) -> RAGResponse:
        """
        Execute RAG query pipeline.

        Args:
            query: User query
            user_id: User identifier
            session_id: Session identifier
            top_k: Number of final results
            top_k_retrieval: Number of candidates for reranking
            use_memory: Whether to use memory
            use_reranking: Whether to use reranking
            filter_expr: Optional filter expression
            system_prompt: Optional system prompt override

        Returns:
            RAG response with answer and citations
        """
        start_time = datetime.now()

        logger.info(
            "RAG query started",
            query=query[:100],
            user_id=user_id,
            session_id=session_id,
        )

        # 1. Query preprocessing
        processed_query, query_variations = self._preprocess_query(query)

        # 2. Memory retrieval
        memory_context = []
        if use_memory and user_id:
            memory_context = self._retrieve_memory(
                user_id=user_id,
                query=processed_query,
                session_id=session_id,
            )

        # 3. Hybrid search
        search_results = self.hybrid_search.search(
            query=processed_query,
            top_k=top_k_retrieval,
            top_k_retrieval=top_k_retrieval,
            filter_expr=filter_expr,
            query_variations=query_variations,
        )

        # 4. Reranking (optional)
        if use_reranking and search_results:
            candidates = [
                {
                    "id": r.id,
                    "content": r.content,
                    "score": r.score,
                    "metadata": r.metadata,
                }
                for r in search_results
            ]

            reranked_results = self.reranker.rerank(
                query=processed_query,
                candidates=candidates,
                top_k=top_k,
            )
        else:
            # Use top-k from search
            reranked_results = search_results[:top_k]

        # 5. Context assembly
        context_text, citations = self._assemble_context(
            reranked_results,
            memory_context,
        )

        # 6. LLM generation
        answer = self._generate_answer(
            query=processed_query,
            context=context_text,
            system_prompt=system_prompt,
        )

        # 7. Store in memory (if enabled)
        if use_memory and user_id:
            self._store_interaction(
                user_id=user_id,
                session_id=session_id,
                query=query,
                answer=answer,
            )

        elapsed = (datetime.now() - start_time).total_seconds()

        logger.info(
            "RAG query completed",
            elapsed_seconds=elapsed,
            num_citations=len(citations),
        )

        return RAGResponse(
            answer=answer,
            citations=citations,
            retrieved_chunks=[
                {
                    "id": r.id if hasattr(r, "id") else r.get("id"),
                    "content": r.content if hasattr(r, "content") else r.get("content"),
                    "score": r.score if hasattr(r, "score") else r.get("score"),
                    "metadata": r.metadata if hasattr(r, "metadata") else r.get("metadata", {}),
                }
                for r in (reranked_results if use_reranking else search_results[:top_k])
            ],
            metadata={
                "elapsed_seconds": elapsed,
                "num_results": len(reranked_results) if use_reranking else len(search_results),
                "used_memory": use_memory,
                "used_reranking": use_reranking,
            },
        )

    def _preprocess_query(
        self,
        query: str,
    ) -> Tuple[str, List[str]]:
        """
        Preprocess query with optional expansion.

        Args:
            query: Original query

        Returns:
            Tuple of (processed_query, query_variations)
        """
        # For now, simple preprocessing
        processed = query.strip()

        # TODO: Implement query expansion using LLM
        # Generate 3-5 variations for better recall
        variations = []

        return processed, variations

    def _retrieve_memory(
        self,
        user_id: str,
        query: str,
        session_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve relevant memories."""
        try:
            # Get session context
            session_messages = self.memory_service.get_session_context(
                session_id=session_id,
                user_id=user_id,
                max_messages=10,
            )

            # Search long-term memory
            memories = self.memory_service.search_memory(
                user_id=user_id,
                query=query,
                top_k=5,
                session_id=session_id,
            )

            # Combine
            context = []

            if session_messages:
                context.append({
                    "type": "session",
                    "content": session_messages,
                })

            if memories:
                context.append({
                    "type": "long_term",
                    "content": [
                        {
                            "content": m.content,
                            "metadata": m.metadata,
                        }
                        for m in memories
                    ],
                })

            return context

        except Exception as e:
            logger.error("Memory retrieval failed", error=str(e))
            return []

    def _assemble_context(
        self,
        search_results: List[Any],
        memory_context: List[Dict[str, Any]],
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Assemble context from search results and memory.

        Args:
            search_results: Reranked search results
            memory_context: Memory context

        Returns:
            Tuple of (context_text, citations)
        """
        parts = []
        citations = []

        # Add memory context
        if memory_context:
            parts.append("## Conversation History\n")

            for ctx in memory_context:
                if ctx["type"] == "session":
                    # Recent session messages
                    for msg in ctx["content"][-5:]:  # Last 5 messages
                        role = msg.get("role", "user")
                        content = msg.get("content", "")
                        parts.append(f"**{role.capitalize()}:** {content}\n")

                elif ctx["type"] == "long_term":
                    # Long-term memories
                    parts.append("\n## Relevant Background\n")
                    for mem in ctx["content"]:
                        parts.append(f"- {mem['content']}\n")

            parts.append("\n")

        # Add retrieved documents
        parts.append("## Retrieved Documents\n\n")

        for i, result in enumerate(search_results):
            # Extract data based on type
            if hasattr(result, "content"):
                content = result.content
                metadata = result.metadata
                doc_id = result.id
            else:
                content = result.get("content", "")
                metadata = result.get("metadata", {})
                doc_id = result.get("id", f"doc_{i}")

            # Add to context
            source = metadata.get("source", "Unknown")
            page = metadata.get("page", "")
            page_info = f", Page {page}" if page else ""

            parts.append(f"**[{i+1}] Source: {source}{page_info}**\n")
            parts.append(f"{content}\n\n")

            # Build citation
            citations.append({
                "index": i + 1,
                "id": doc_id,
                "source": source,
                "page": page,
                "content_preview": content[:200] + "..." if len(content) > 200 else content,
            })

        context_text = "".join(parts)

        return context_text, citations

    def _generate_answer(
        self,
        query: str,
        context: str,
        system_prompt: Optional[str] = None,
    ) -> str:
        """
        Generate answer using VLM service.

        Args:
            query: User query
            context: Assembled context
            system_prompt: Optional system prompt

        Returns:
            Generated answer
        """
        default_system_prompt = """You are a helpful AI assistant. Answer the user's question based on the provided context.

Guidelines:
- Provide accurate, comprehensive answers
- Cite sources using [1], [2], etc. notation
- If the answer isn't in the context, say so
- Be concise but thorough
- Maintain conversation history when relevant
"""

        effective_system_prompt = system_prompt or default_system_prompt

        # Build full prompt
        full_prompt = f"""Context:
{context}

Question: {query}

Answer (with citations):"""

        try:
            answer = self.vlm_service.generate_text(
                prompt=full_prompt,
                system_prompt=effective_system_prompt,
            )

            return answer

        except Exception as e:
            logger.error("Answer generation failed", error=str(e))
            return f"I encountered an error generating the answer: {str(e)}"

    def _store_interaction(
        self,
        user_id: str,
        session_id: Optional[str],
        query: str,
        answer: str,
    ):
        """Store query and answer in memory."""
        try:
            # Store user query
            self.memory_service.add_memory(
                user_id=user_id,
                content=query,
                metadata={"role": "user"},
                session_id=session_id,
            )

            # Store assistant answer
            self.memory_service.add_memory(
                user_id=user_id,
                content=answer,
                metadata={"role": "assistant"},
                session_id=session_id,
            )

        except Exception as e:
            logger.error("Failed to store interaction", error=str(e))

    async def query_async(
        self,
        query: str,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        top_k: int = 10,
        top_k_retrieval: int = 100,
        use_memory: bool = True,
        use_reranking: bool = True,
        filter_expr: Optional[str] = None,
        system_prompt: Optional[str] = None,
    ) -> RAGResponse:
        """
        Execute RAG query pipeline asynchronously.

        Args:
            query: User query
            user_id: User identifier
            session_id: Session identifier
            top_k: Number of final results
            top_k_retrieval: Number of candidates for reranking
            use_memory: Whether to use memory
            use_reranking: Whether to use reranking
            filter_expr: Optional filter expression
            system_prompt: Optional system prompt override

        Returns:
            RAG response with answer and citations
        """
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.query(
                query,
                user_id,
                session_id,
                top_k,
                top_k_retrieval,
                use_memory,
                use_reranking,
                filter_expr,
                system_prompt,
            ),
        )
