"""
Document processing pipeline using Docling and other processors.
Handles PDFs, images, audio, and video files with text grounding strategy.
"""
import os
from pathlib import Path
from typing import Dict, List, Optional, Union, Any
from dataclasses import dataclass
from enum import Enum
import hashlib

from configs.logging_config import get_logger

logger = get_logger(__name__)


class DocumentType(str, Enum):
    """Supported document types."""
    PDF = "pdf"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    TEXT = "text"
    UNKNOWN = "unknown"


@dataclass
class ProcessedDocument:
    """Container for processed document data."""
    doc_id: str
    doc_type: DocumentType
    content: str  # Markdown formatted text
    metadata: Dict[str, Any]
    raw_path: Optional[str] = None
    tables: Optional[List[Dict]] = None
    images: Optional[List[Dict]] = None


class DocumentProcessor:
    """
    Main document processor supporting multiple formats.
    Uses text grounding strategy - converts all multimodal content to text.
    """

    def __init__(
        self,
        use_docling: bool = True,
        docling_dpi: int = 72,
        max_file_size_mb: int = 100,
    ):
        """
        Initialize document processor.

        Args:
            use_docling: Whether to use Docling for PDF processing
            docling_dpi: DPI for Docling processing (72 for speed, higher for quality)
            max_file_size_mb: Maximum file size in MB
        """
        self.use_docling = use_docling
        self.docling_dpi = docling_dpi
        self.max_file_size_mb = max_file_size_mb

        logger.info(
            "DocumentProcessor initialized",
            use_docling=use_docling,
            dpi=docling_dpi,
            max_size_mb=max_file_size_mb,
        )

    def process_document(
        self,
        file_path: Union[str, Path],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ProcessedDocument:
        """
        Process a document and extract structured content.

        Args:
            file_path: Path to the document
            metadata: Optional metadata to attach

        Returns:
            ProcessedDocument with extracted content

        Raises:
            ValueError: If file is too large or unsupported type
            FileNotFoundError: If file doesn't exist
        """
        file_path = Path(file_path)

        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # Check file size
        file_size_mb = file_path.stat().st_size / (1024 * 1024)
        if file_size_mb > self.max_file_size_mb:
            raise ValueError(
                f"File too large: {file_size_mb:.2f}MB (max: {self.max_file_size_mb}MB)"
            )

        # Detect document type
        doc_type = self._detect_document_type(file_path)

        # Generate document ID
        doc_id = self._generate_doc_id(file_path)

        logger.info(
            "Processing document",
            doc_id=doc_id,
            doc_type=doc_type.value,
            file_size_mb=f"{file_size_mb:.2f}",
        )

        # Process based on type
        if doc_type == DocumentType.PDF:
            result = self._process_pdf(file_path, doc_id, metadata)
        elif doc_type == DocumentType.IMAGE:
            result = self._process_image(file_path, doc_id, metadata)
        elif doc_type == DocumentType.AUDIO:
            result = self._process_audio(file_path, doc_id, metadata)
        elif doc_type == DocumentType.VIDEO:
            result = self._process_video(file_path, doc_id, metadata)
        elif doc_type == DocumentType.TEXT:
            result = self._process_text(file_path, doc_id, metadata)
        else:
            raise ValueError(f"Unsupported document type: {doc_type}")

        logger.info(
            "Document processed successfully",
            doc_id=doc_id,
            content_length=len(result.content),
        )

        return result

    def _detect_document_type(self, file_path: Path) -> DocumentType:
        """Detect document type from file extension."""
        suffix = file_path.suffix.lower()

        if suffix == ".pdf":
            return DocumentType.PDF
        elif suffix in [".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".webp"]:
            return DocumentType.IMAGE
        elif suffix in [".mp3", ".wav", ".m4a", ".flac", ".ogg"]:
            return DocumentType.AUDIO
        elif suffix in [".mp4", ".avi", ".mov", ".mkv", ".webm"]:
            return DocumentType.VIDEO
        elif suffix in [".txt", ".md", ".rst"]:
            return DocumentType.TEXT
        else:
            return DocumentType.UNKNOWN

    def _generate_doc_id(self, file_path: Path) -> str:
        """Generate unique document ID from file path and content."""
        # Use file path and modification time for ID
        content = f"{file_path.absolute()}:{file_path.stat().st_mtime}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def _process_pdf(
        self,
        file_path: Path,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """Process PDF document using Docling."""
        if self.use_docling:
            return self._process_pdf_with_docling(file_path, doc_id, metadata)
        else:
            return self._process_pdf_with_pypdf(file_path, doc_id, metadata)

    def _process_pdf_with_docling(
        self,
        file_path: Path,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """Process PDF using Docling with layout analysis."""
        try:
            from docling.document_converter import DocumentConverter
            from docling.datamodel.pipeline_options import PdfPipelineOptions

            # Configure pipeline
            pipeline_options = PdfPipelineOptions()
            pipeline_options.images_scale = self.docling_dpi / 72.0
            pipeline_options.generate_page_images = False
            pipeline_options.generate_table_images = True

            # Convert document
            converter = DocumentConverter()
            result = converter.convert(str(file_path), pipeline_options=pipeline_options)

            # Extract markdown content
            content = result.document.export_to_markdown()

            # Extract tables
            tables = []
            if hasattr(result.document, "tables"):
                for table in result.document.tables:
                    tables.append({
                        "content": table.export_to_markdown(),
                        "page": getattr(table, "page", None),
                    })

            # Build metadata
            meta = metadata or {}
            meta.update({
                "doc_type": DocumentType.PDF.value,
                "pages": result.document.num_pages if hasattr(result.document, "num_pages") else None,
                "processor": "docling",
            })

            return ProcessedDocument(
                doc_id=doc_id,
                doc_type=DocumentType.PDF,
                content=content,
                metadata=meta,
                raw_path=str(file_path),
                tables=tables if tables else None,
            )

        except ImportError:
            logger.warning("Docling not available, falling back to pypdf")
            return self._process_pdf_with_pypdf(file_path, doc_id, metadata)
        except Exception as e:
            logger.error("Docling processing failed", error=str(e))
            return self._process_pdf_with_pypdf(file_path, doc_id, metadata)

    def _process_pdf_with_pypdf(
        self,
        file_path: Path,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """Fallback PDF processing using pypdf."""
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(file_path))
            content_parts = []

            for i, page in enumerate(reader.pages):
                text = page.extract_text()
                content_parts.append(f"## Page {i + 1}\n\n{text}\n")

            content = "\n".join(content_parts)

            meta = metadata or {}
            meta.update({
                "doc_type": DocumentType.PDF.value,
                "pages": len(reader.pages),
                "processor": "pypdf",
            })

            return ProcessedDocument(
                doc_id=doc_id,
                doc_type=DocumentType.PDF,
                content=content,
                metadata=meta,
                raw_path=str(file_path),
            )

        except Exception as e:
            logger.error("PDF processing failed", error=str(e))
            raise

    def _process_image(
        self,
        file_path: Path,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """
        Process image using vision LLM to generate text description.
        This implements the text grounding strategy.
        """
        # For now, return a placeholder. Will be implemented with VLM service.
        logger.info("Image processing - using text grounding strategy", path=str(file_path))

        content = f"# Image: {file_path.name}\n\n[Image description will be generated by VLM service]\n"

        meta = metadata or {}
        meta.update({
            "doc_type": DocumentType.IMAGE.value,
            "processor": "vlm_placeholder",
        })

        return ProcessedDocument(
            doc_id=doc_id,
            doc_type=DocumentType.IMAGE,
            content=content,
            metadata=meta,
            raw_path=str(file_path),
        )

    def _process_audio(
        self,
        file_path: Path,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """Process audio using faster-whisper for transcription."""
        logger.info("Audio processing - using faster-whisper", path=str(file_path))

        # Placeholder - will be implemented with faster-whisper
        content = f"# Audio: {file_path.name}\n\n[Audio transcription will be generated by Whisper]\n"

        meta = metadata or {}
        meta.update({
            "doc_type": DocumentType.AUDIO.value,
            "processor": "whisper_placeholder",
        })

        return ProcessedDocument(
            doc_id=doc_id,
            doc_type=DocumentType.AUDIO,
            content=content,
            metadata=meta,
            raw_path=str(file_path),
        )

    def _process_video(
        self,
        file_path: Path,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """
        Process video by:
        1. Sampling frames every N seconds
        2. Generating descriptions for frames using VLM
        3. Transcribing audio using Whisper
        4. Combining into unified text representation
        """
        logger.info("Video processing - frame sampling + transcription", path=str(file_path))

        # Placeholder - will be implemented with OpenCV + VLM + Whisper
        content = f"# Video: {file_path.name}\n\n[Video will be processed: frame descriptions + audio transcription]\n"

        meta = metadata or {}
        meta.update({
            "doc_type": DocumentType.VIDEO.value,
            "processor": "video_placeholder",
        })

        return ProcessedDocument(
            doc_id=doc_id,
            doc_type=DocumentType.VIDEO,
            content=content,
            metadata=meta,
            raw_path=str(file_path),
        )

    def _process_text(
        self,
        file_path: Path,
        doc_id: str,
        metadata: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """Process plain text files."""
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        meta = metadata or {}
        meta.update({
            "doc_type": DocumentType.TEXT.value,
            "processor": "text",
        })

        return ProcessedDocument(
            doc_id=doc_id,
            doc_type=DocumentType.TEXT,
            content=content,
            metadata=meta,
            raw_path=str(file_path),
        )
