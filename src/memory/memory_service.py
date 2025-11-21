"""
Memory service using mem0.
Provides session memory, long-term memory, and entity tracking.
26% accuracy improvement over OpenAI Memory, 91% faster, 90% lower token usage.
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime

from configs.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class Memory:
    """Container for a memory entry."""
    memory_id: str
    content: str
    metadata: Dict[str, Any]
    timestamp: datetime
    user_id: Optional[str] = None
    session_id: Optional[str] = None


class MemoryService:
    """
    Memory service using mem0 for conversational context.

    Features:
    - Session memory: Current conversation context
    - Long-term memory: Facts extracted across sessions
    - Entity tracking: People, projects, preferences
    """

    def __init__(
        self,
        vector_store_config: Optional[Dict[str, Any]] = None,
        graph_store_config: Optional[Dict[str, Any]] = None,
        history_db_config: Optional[Dict[str, Any]] = None,
        enabled: bool = True,
    ):
        """
        Initialize memory service.

        Args:
            vector_store_config: Configuration for vector store (Milvus)
            graph_store_config: Configuration for graph store (Redis)
            history_db_config: Configuration for history database (SQLite)
            enabled: Whether memory is enabled
        """
        self.enabled = enabled
        self.vector_store_config = vector_store_config or {}
        self.graph_store_config = graph_store_config or {}
        self.history_db_config = history_db_config or {}

        self._mem0_client = None
        self._session_cache = {}  # In-memory cache for current sessions

        logger.info(
            "MemoryService initialized",
            enabled=enabled,
        )

    def _initialize_mem0(self):
        """Lazy initialize mem0 client."""
        if not self.enabled:
            return

        if self._mem0_client is not None:
            return

        try:
            from mem0 import Memory as Mem0Memory

            # Configure mem0 with hybrid datastore
            config = {
                "vector_store": {
                    "provider": "milvus",
                    **self.vector_store_config,
                },
                "graph_store": {
                    "provider": "redis",
                    **self.graph_store_config,
                },
                "history_db": {
                    "provider": "sqlite",
                    **self.history_db_config,
                },
            }

            self._mem0_client = Mem0Memory.from_config(config)

            logger.info("mem0 client initialized successfully")

        except ImportError:
            logger.warning("mem0 not installed, using in-memory fallback")
            self._mem0_client = "fallback"
        except Exception as e:
            logger.error("Failed to initialize mem0", error=str(e))
            self._mem0_client = "fallback"

    def add_memory(
        self,
        user_id: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
    ) -> str:
        """
        Add a memory entry.

        Args:
            user_id: User identifier
            content: Memory content (message, fact, etc.)
            metadata: Optional metadata
            session_id: Optional session identifier

        Returns:
            Memory ID
        """
        if not self.enabled:
            return ""

        self._initialize_mem0()

        logger.info(
            "Adding memory",
            user_id=user_id,
            session_id=session_id,
            content_length=len(content),
        )

        try:
            if self._mem0_client == "fallback":
                return self._add_memory_fallback(user_id, content, metadata, session_id)

            # Add memory using mem0
            result = self._mem0_client.add(
                messages=[{"role": "user", "content": content}],
                user_id=user_id,
                metadata={
                    **(metadata or {}),
                    "session_id": session_id,
                    "timestamp": datetime.now().isoformat(),
                },
            )

            memory_id = result.get("id", "")

            logger.info("Memory added", memory_id=memory_id)

            return memory_id

        except Exception as e:
            logger.error("Failed to add memory", error=str(e))
            return ""

    def search_memory(
        self,
        user_id: str,
        query: str,
        top_k: int = 5,
        session_id: Optional[str] = None,
    ) -> List[Memory]:
        """
        Search memories relevant to query.

        Args:
            user_id: User identifier
            query: Search query
            top_k: Number of results to return
            session_id: Optional session filter

        Returns:
            List of relevant memories
        """
        if not self.enabled:
            return []

        self._initialize_mem0()

        logger.info(
            "Searching memory",
            user_id=user_id,
            query=query[:100],
            top_k=top_k,
        )

        try:
            if self._mem0_client == "fallback":
                return self._search_memory_fallback(user_id, query, top_k, session_id)

            # Search using mem0
            results = self._mem0_client.search(
                query=query,
                user_id=user_id,
                limit=top_k,
            )

            # Convert to Memory objects
            memories = []
            for result in results:
                memories.append(
                    Memory(
                        memory_id=result.get("id", ""),
                        content=result.get("memory", ""),
                        metadata=result.get("metadata", {}),
                        timestamp=datetime.fromisoformat(
                            result.get("created_at", datetime.now().isoformat())
                        ),
                        user_id=user_id,
                        session_id=result.get("metadata", {}).get("session_id"),
                    )
                )

            logger.info("Memory search completed", num_results=len(memories))

            return memories

        except Exception as e:
            logger.error("Failed to search memory", error=str(e))
            return []

    def get_session_context(
        self,
        session_id: str,
        user_id: Optional[str] = None,
        max_messages: int = 10,
    ) -> List[Dict[str, Any]]:
        """
        Get conversation context for a session.

        Args:
            session_id: Session identifier
            user_id: Optional user filter
            max_messages: Maximum number of messages to return

        Returns:
            List of message dicts with role and content
        """
        if not self.enabled:
            return []

        self._initialize_mem0()

        logger.info(
            "Getting session context",
            session_id=session_id,
            max_messages=max_messages,
        )

        try:
            if self._mem0_client == "fallback":
                return self._get_session_context_fallback(session_id, max_messages)

            # Get session history from mem0
            history = self._mem0_client.get_all(
                user_id=user_id,
                limit=max_messages * 2,  # Get more to filter by session
            )

            # Filter by session and convert to message format
            messages = []
            for entry in history:
                metadata = entry.get("metadata", {})
                if metadata.get("session_id") == session_id:
                    messages.append({
                        "role": metadata.get("role", "user"),
                        "content": entry.get("memory", ""),
                        "timestamp": entry.get("created_at"),
                    })

            # Sort by timestamp and limit
            messages.sort(key=lambda x: x.get("timestamp", ""))
            messages = messages[-max_messages:]

            logger.info("Session context retrieved", num_messages=len(messages))

            return messages

        except Exception as e:
            logger.error("Failed to get session context", error=str(e))
            return []

    def update_memory(
        self,
        memory_id: str,
        content: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """
        Update an existing memory.

        Args:
            memory_id: Memory identifier
            content: New content (if updating)
            metadata: New metadata (if updating)

        Returns:
            True if successful
        """
        if not self.enabled:
            return False

        self._initialize_mem0()

        try:
            if self._mem0_client == "fallback":
                return self._update_memory_fallback(memory_id, content, metadata)

            # Update using mem0
            self._mem0_client.update(
                memory_id=memory_id,
                data=content,
                metadata=metadata,
            )

            logger.info("Memory updated", memory_id=memory_id)

            return True

        except Exception as e:
            logger.error("Failed to update memory", error=str(e))
            return False

    def delete_memory(
        self,
        memory_id: str,
    ) -> bool:
        """
        Delete a memory.

        Args:
            memory_id: Memory identifier

        Returns:
            True if successful
        """
        if not self.enabled:
            return False

        self._initialize_mem0()

        try:
            if self._mem0_client == "fallback":
                return self._delete_memory_fallback(memory_id)

            # Delete using mem0
            self._mem0_client.delete(memory_id=memory_id)

            logger.info("Memory deleted", memory_id=memory_id)

            return True

        except Exception as e:
            logger.error("Failed to delete memory", error=str(e))
            return False

    # Fallback methods for in-memory storage

    def _add_memory_fallback(
        self,
        user_id: str,
        content: str,
        metadata: Optional[Dict[str, Any]],
        session_id: Optional[str],
    ) -> str:
        """Fallback: add memory to in-memory cache."""
        import uuid

        memory_id = str(uuid.uuid4())[:16]
        session_key = session_id or "default"

        if session_key not in self._session_cache:
            self._session_cache[session_key] = []

        self._session_cache[session_key].append({
            "id": memory_id,
            "user_id": user_id,
            "content": content,
            "metadata": metadata or {},
            "timestamp": datetime.now().isoformat(),
        })

        return memory_id

    def _search_memory_fallback(
        self,
        user_id: str,
        query: str,
        top_k: int,
        session_id: Optional[str],
    ) -> List[Memory]:
        """Fallback: simple keyword search in cache."""
        session_key = session_id or "default"
        entries = self._session_cache.get(session_key, [])

        # Simple keyword matching
        query_lower = query.lower()
        scored = []

        for entry in entries:
            content_lower = entry["content"].lower()
            score = sum(1 for word in query_lower.split() if word in content_lower)
            if score > 0:
                scored.append((score, entry))

        # Sort and return top-k
        scored.sort(key=lambda x: x[0], reverse=True)
        results = []

        for score, entry in scored[:top_k]:
            results.append(
                Memory(
                    memory_id=entry["id"],
                    content=entry["content"],
                    metadata=entry["metadata"],
                    timestamp=datetime.fromisoformat(entry["timestamp"]),
                    user_id=entry["user_id"],
                    session_id=session_id,
                )
            )

        return results

    def _get_session_context_fallback(
        self,
        session_id: str,
        max_messages: int,
    ) -> List[Dict[str, Any]]:
        """Fallback: get session context from cache."""
        entries = self._session_cache.get(session_id, [])

        messages = [
            {
                "role": entry.get("metadata", {}).get("role", "user"),
                "content": entry["content"],
                "timestamp": entry["timestamp"],
            }
            for entry in entries[-max_messages:]
        ]

        return messages

    def _update_memory_fallback(
        self,
        memory_id: str,
        content: Optional[str],
        metadata: Optional[Dict[str, Any]],
    ) -> bool:
        """Fallback: update memory in cache."""
        for session_key in self._session_cache:
            for entry in self._session_cache[session_key]:
                if entry["id"] == memory_id:
                    if content:
                        entry["content"] = content
                    if metadata:
                        entry["metadata"].update(metadata)
                    return True
        return False

    def _delete_memory_fallback(self, memory_id: str) -> bool:
        """Fallback: delete memory from cache."""
        for session_key in self._session_cache:
            self._session_cache[session_key] = [
                entry
                for entry in self._session_cache[session_key]
                if entry["id"] != memory_id
            ]
        return True
