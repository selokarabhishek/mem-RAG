"""
Audio transcription endpoint for voice input.
Accepts audio files, transcribes them using faster-whisper, and returns text.
"""
from fastapi import UploadFile
from pydantic import BaseModel
import tempfile
from pathlib import Path

from configs.logging_config import get_logger

logger = get_logger(__name__)


class TranscriptionResponse(BaseModel):
    """Response for audio transcription."""
    text: str
    language: str
    duration: float
    segments: list


async def transcribe_audio_endpoint(
    file: UploadFile,
    api_key: bool,
    audio_processor,
) -> TranscriptionResponse:
    """
    Transcribe audio file to text.

    Args:
        file: Audio file (mp3, wav, m4a, etc.)
        api_key: API key validation
        audio_processor: AudioProcessor instance

    Returns:
        Transcription response with text and metadata
    """
    logger.info("Audio transcription started", filename=file.filename)

    tmp_path = None
    try:
        # Save uploaded audio file temporarily
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = Path(tmp.name)

        # Transcribe audio
        result = audio_processor.transcribe_audio(tmp_path)

        logger.info(
            "Audio transcribed successfully",
            duration=result.get("duration", 0),
            language=result.get("language", "unknown"),
        )

        return TranscriptionResponse(
            text=result["text"],
            language=result.get("language", "unknown"),
            duration=result.get("duration", 0.0),
            segments=result.get("segments", []),
        )

    except Exception as e:
        logger.error("Audio transcription failed", error=str(e))
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        # Cleanup temporary file
        if tmp_path and tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception as cleanup_error:
                logger.warning(f"Failed to cleanup temp audio file: {cleanup_error}")
