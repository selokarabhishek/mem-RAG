"""
Chunking service with multiple strategies for optimal retrieval.
Supports page-level, recursive, and parent-child chunking.
"""
import re
from typing import List, Dict, Any, Optional, Literal
from dataclasses import dataclass
from enum import Enum

from configs.logging_config import get_logger

logger = get_logger(__name__)


class ChunkingStrategy(str, Enum):
    """Available chunking strategies."""
    PAGE = "page"  # Best for PDFs with tables/figures (0.648 accuracy)
    RECURSIVE = "recursive"  # Fallback for general text
    PARENT_CHILD = "parent-child"  # Advanced: precise matching with context


@dataclass
class Chunk:
    """Container for a text chunk with metadata."""
    chunk_id: str
    content: str
    metadata: Dict[str, Any]
    parent_id: Optional[str] = None  # For parent-child strategy


class ChunkingService:
    """
    Service for chunking documents with multiple strategies.
    """

    def __init__(
        self,
        strategy: ChunkingStrategy = ChunkingStrategy.PAGE,
        chunk_size: int = 512,
        chunk_overlap: int = 100,
        child_chunk_size: int = 250,  # For parent-child
        parent_chunk_size: int = 1000,  # For parent-child
    ):
        """
        Initialize chunking service.

        Args:
            strategy: Chunking strategy to use
            chunk_size: Target chunk size in tokens (for recursive)
            chunk_overlap: Overlap between chunks in tokens
            child_chunk_size: Size for child chunks (parent-child strategy)
            parent_chunk_size: Size for parent chunks (parent-child strategy)
        """
        self.strategy = strategy
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.child_chunk_size = child_chunk_size
        self.parent_chunk_size = parent_chunk_size

        # Rough approximation: 1 token ~= 4 characters
        self.char_chunk_size = chunk_size * 4
        self.char_overlap = chunk_overlap * 4

        logger.info(
            "ChunkingService initialized",
            strategy=strategy.value,
            chunk_size=chunk_size,
            overlap=chunk_overlap,
        )

    def chunk_document(
        self,
        content: str,
        doc_id: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> List[Chunk]:
        """
        Chunk document using configured strategy.

        Args:
            content: Document content (markdown)
            doc_id: Document identifier
            metadata: Optional metadata to propagate

        Returns:
            List of chunks
        """
        logger.info(
            "Chunking document",
            doc_id=doc_id,
            strategy=self.strategy.value,
            content_length=len(content),
        )

        if self.strategy == ChunkingStrategy.PAGE:
            chunks = self._chunk_by_page(content, doc_id, metadata)
        elif self.strategy == ChunkingStrategy.RECURSIVE:
            chunks = self._chunk_recursive(content, doc_id, metadata)
        elif self.strategy == ChunkingStrategy.PARENT_CHILD:
            chunks = self._chunk_parent_child(content, doc_id, metadata)
        else:
            raise ValueError(f"Unknown chunking strategy: {self.strategy}")

        logger.info(
            "Document chunked",
            doc_id=doc_id,
            num_chunks=len(chunks),
            strategy=self.strategy.value,
        )

        return chunks

    def _chunk_by_page(
        self,
        content: str,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> List[Chunk]:
        """
        Page-level chunking - preserves visual layouts.
        Best for PDFs with tables and figures (0.648 accuracy, lowest variance).
        """
        chunks = []

        # Split by markdown page headers (## Page N)
        page_pattern = r"##\s+Page\s+(\d+)"
        pages = re.split(page_pattern, content)

        # First element is content before first page (if any)
        if pages[0].strip():
            chunk_id = f"{doc_id}_intro"
            meta = (metadata or {}).copy()
            meta.update({"page": 0, "chunk_index": 0})

            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    content=pages[0].strip(),
                    metadata=meta,
                )
            )

        # Process pages (alternating page numbers and content)
        for i in range(1, len(pages), 2):
            if i + 1 < len(pages):
                page_num = int(pages[i])
                page_content = pages[i + 1].strip()

                if page_content:
                    chunk_id = f"{doc_id}_page_{page_num}"
                    meta = (metadata or {}).copy()
                    meta.update({"page": page_num, "chunk_index": len(chunks)})

                    chunks.append(
                        Chunk(
                            chunk_id=chunk_id,
                            content=page_content,
                            metadata=meta,
                        )
                    )

        # Fallback: if no page markers found, treat whole document as one chunk
        if not chunks:
            chunk_id = f"{doc_id}_full"
            meta = (metadata or {}).copy()
            meta.update({"page": 1, "chunk_index": 0})

            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    content=content.strip(),
                    metadata=meta,
                )
            )

        return chunks

    def _chunk_recursive(
        self,
        content: str,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> List[Chunk]:
        """
        Recursive character splitting with hierarchy.
        Split order: paragraphs → sentences → words → characters.
        """
        chunks = []

        # Separators in order of preference
        separators = [
            "\n\n",  # Paragraphs
            "\n",  # Lines
            ". ",  # Sentences
            " ",  # Words
            "",  # Characters
        ]

        text_chunks = self._recursive_split(content, separators, self.char_chunk_size)

        for i, chunk_text in enumerate(text_chunks):
            chunk_id = f"{doc_id}_chunk_{i}"
            meta = (metadata or {}).copy()
            meta.update({"chunk_index": i, "chunking_method": "recursive"})

            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    content=chunk_text.strip(),
                    metadata=meta,
                )
            )

        return chunks

    def _recursive_split(
        self,
        text: str,
        separators: List[str],
        chunk_size: int,
    ) -> List[str]:
        """
        Recursively split text using hierarchical separators.
        """
        if not separators:
            # Base case: split by characters
            return self._split_by_characters(text, chunk_size)

        separator = separators[0]
        remaining_separators = separators[1:]

        # Split by current separator
        splits = text.split(separator)

        chunks = []
        current_chunk = ""

        for split in splits:
            # Try to add to current chunk
            test_chunk = (
                current_chunk + separator + split if current_chunk else split
            )

            if len(test_chunk) <= chunk_size:
                current_chunk = test_chunk
            else:
                # Current chunk is full
                if current_chunk:
                    chunks.append(current_chunk)

                # Check if split itself is too large
                if len(split) > chunk_size:
                    # Recursively split with next separator
                    sub_chunks = self._recursive_split(
                        split, remaining_separators, chunk_size
                    )
                    chunks.extend(sub_chunks)
                    current_chunk = ""
                else:
                    current_chunk = split

        # Add remaining chunk
        if current_chunk:
            chunks.append(current_chunk)

        # Apply overlap
        if self.char_overlap > 0 and len(chunks) > 1:
            chunks = self._apply_overlap(chunks, self.char_overlap)

        return chunks

    def _split_by_characters(self, text: str, chunk_size: int) -> List[str]:
        """Split text into character-sized chunks."""
        return [
            text[i : i + chunk_size] for i in range(0, len(text), chunk_size)
        ]

    def _apply_overlap(self, chunks: List[str], overlap: int) -> List[str]:
        """Apply overlap between consecutive chunks."""
        if not chunks or overlap <= 0:
            return chunks

        overlapped = [chunks[0]]

        for i in range(1, len(chunks)):
            prev_chunk = chunks[i - 1]
            current_chunk = chunks[i]

            # Get last 'overlap' characters from previous chunk
            if len(prev_chunk) >= overlap:
                overlap_text = prev_chunk[-overlap:]
                overlapped.append(overlap_text + " " + current_chunk)
            else:
                overlapped.append(current_chunk)

        return overlapped

    def _chunk_parent_child(
        self,
        content: str,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> List[Chunk]:
        """
        Parent-child chunking for precise matching with context.
        Creates small child chunks for search, large parent chunks for context.
        """
        chunks = []

        # First create parent chunks
        parent_char_size = self.parent_chunk_size * 4
        parent_texts = self._recursive_split(
            content,
            ["\n\n", "\n", ". ", " ", ""],
            parent_char_size,
        )

        # For each parent, create child chunks
        child_idx = 0
        for parent_idx, parent_text in enumerate(parent_texts):
            parent_id = f"{doc_id}_parent_{parent_idx}"

            # Create parent chunk
            parent_meta = (metadata or {}).copy()
            parent_meta.update({
                "chunk_index": parent_idx,
                "chunk_type": "parent",
                "chunking_method": "parent-child",
            })

            parent_chunk = Chunk(
                chunk_id=parent_id,
                content=parent_text.strip(),
                metadata=parent_meta,
            )
            chunks.append(parent_chunk)

            # Create child chunks from this parent
            child_char_size = self.child_chunk_size * 4
            child_texts = self._recursive_split(
                parent_text,
                ["\n\n", "\n", ". ", " ", ""],
                child_char_size,
            )

            for child_text in child_texts:
                child_id = f"{doc_id}_child_{child_idx}"
                child_meta = (metadata or {}).copy()
                child_meta.update({
                    "chunk_index": child_idx,
                    "chunk_type": "child",
                    "parent_chunk_id": parent_id,
                    "chunking_method": "parent-child",
                })

                child_chunk = Chunk(
                    chunk_id=child_id,
                    content=child_text.strip(),
                    metadata=child_meta,
                    parent_id=parent_id,
                )
                chunks.append(child_chunk)
                child_idx += 1

        return chunks
