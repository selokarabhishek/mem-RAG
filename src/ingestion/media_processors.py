"""
Media processors for audio and video files.
Uses faster-whisper for transcription and OpenCV for video frame extraction.
"""
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import tempfile
import shutil

from configs.logging_config import get_logger

logger = get_logger(__name__)


class AudioProcessor:
    """
    Audio processor using faster-whisper.
    4x faster than vanilla Whisper with same accuracy.
    """

    def __init__(
        self,
        model_size: str = "large-v3",
        device: str = "cpu",
        compute_type: str = "int8",
    ):
        """
        Initialize audio processor.

        Args:
            model_size: Whisper model size (tiny, base, small, medium, large-v3)
            device: Device to use (cpu, cuda)
            compute_type: Computation type (int8, float16, float32)
        """
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None

        logger.info(
            "AudioProcessor initialized",
            model=model_size,
            device=device,
            compute_type=compute_type,
        )

    def _load_model(self):
        """Lazy load the Whisper model."""
        if self._model is None:
            try:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self.model_size,
                    device=self.device,
                    compute_type=self.compute_type,
                )
                logger.info("Whisper model loaded successfully")
            except ImportError:
                logger.warning("faster-whisper not installed, using placeholder")
                self._model = "placeholder"

    def transcribe_audio(
        self,
        audio_path: Path,
        language: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Transcribe audio file to text.

        Args:
            audio_path: Path to audio file
            language: Optional language code (e.g., 'en', 'es')

        Returns:
            Dictionary with transcription and metadata
        """
        self._load_model()

        if self._model == "placeholder":
            logger.warning("Using placeholder transcription")
            return {
                "text": f"[Transcription placeholder for {audio_path.name}]",
                "segments": [],
                "language": language or "unknown",
            }

        try:
            segments, info = self._model.transcribe(
                str(audio_path),
                language=language,
                beam_size=5,
                vad_filter=True,  # Voice activity detection
            )

            # Collect segments
            segment_list = []
            full_text_parts = []

            for segment in segments:
                segment_list.append({
                    "start": segment.start,
                    "end": segment.end,
                    "text": segment.text,
                })
                full_text_parts.append(segment.text)

            full_text = " ".join(full_text_parts)

            logger.info(
                "Audio transcribed",
                file=audio_path.name,
                duration=segment_list[-1]["end"] if segment_list else 0,
                language=info.language,
            )

            return {
                "text": full_text,
                "segments": segment_list,
                "language": info.language,
                "duration": segment_list[-1]["end"] if segment_list else 0,
            }

        except Exception as e:
            logger.error("Audio transcription failed", error=str(e))
            raise


class VideoProcessor:
    """
    Video processor that:
    1. Samples frames at regular intervals
    2. Extracts audio and transcribes it
    3. Combines frame descriptions with transcription
    """

    def __init__(
        self,
        frame_sample_rate: int = 15,  # seconds
        max_frames: int = 50,
        audio_processor: Optional[AudioProcessor] = None,
    ):
        """
        Initialize video processor.

        Args:
            frame_sample_rate: Sample one frame every N seconds
            max_frames: Maximum number of frames to extract
            audio_processor: AudioProcessor instance for transcription
        """
        self.frame_sample_rate = frame_sample_rate
        self.max_frames = max_frames
        self.audio_processor = audio_processor or AudioProcessor()

        logger.info(
            "VideoProcessor initialized",
            frame_rate=frame_sample_rate,
            max_frames=max_frames,
        )

    def process_video(
        self,
        video_path: Path,
        vlm_service: Optional[Any] = None,  # VLM service for frame description
    ) -> Dict[str, Any]:
        """
        Process video file: extract frames and transcribe audio.

        Args:
            video_path: Path to video file
            vlm_service: Optional VLM service for generating frame descriptions

        Returns:
            Dictionary with frames, transcription, and combined text
        """
        logger.info("Processing video", path=str(video_path))

        # Extract frames
        frames = self._extract_frames(video_path)

        # Extract and transcribe audio
        audio_transcription = self._extract_audio_and_transcribe(video_path)

        # Generate frame descriptions (if VLM available)
        frame_descriptions = []
        if vlm_service:
            for frame_data in frames:
                # This will be implemented when VLM service is ready
                description = vlm_service.describe_image(frame_data["path"])
                frame_descriptions.append({
                    "timestamp": frame_data["timestamp"],
                    "description": description,
                })
        else:
            # Placeholder descriptions
            for frame_data in frames:
                frame_descriptions.append({
                    "timestamp": frame_data["timestamp"],
                    "description": f"[Frame at {frame_data['timestamp']:.1f}s]",
                })

        # Combine into unified text representation
        combined_text = self._combine_frame_and_audio(
            frame_descriptions,
            audio_transcription,
        )

        logger.info(
            "Video processed",
            num_frames=len(frames),
            transcription_length=len(audio_transcription.get("text", "")),
        )

        return {
            "frames": frame_descriptions,
            "transcription": audio_transcription,
            "combined_text": combined_text,
        }

    def _extract_frames(self, video_path: Path) -> List[Dict[str, Any]]:
        """Extract frames from video at regular intervals."""
        try:
            import cv2

            video = cv2.VideoCapture(str(video_path))
            fps = video.get(cv2.CAP_PROP_FPS)
            total_frames = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = total_frames / fps if fps > 0 else 0

            frames = []
            frame_interval = int(fps * self.frame_sample_rate)

            with tempfile.TemporaryDirectory() as tmp_dir:
                frame_count = 0
                current_frame = 0

                while current_frame < total_frames and frame_count < self.max_frames:
                    video.set(cv2.CAP_PROP_POS_FRAMES, current_frame)
                    success, frame = video.read()

                    if success:
                        timestamp = current_frame / fps
                        frame_path = Path(tmp_dir) / f"frame_{frame_count:04d}.jpg"
                        cv2.imwrite(str(frame_path), frame)

                        frames.append({
                            "frame_number": current_frame,
                            "timestamp": timestamp,
                            "path": str(frame_path),
                        })

                        frame_count += 1

                    current_frame += frame_interval

            video.release()

            logger.info(
                "Frames extracted",
                num_frames=len(frames),
                duration=duration,
            )

            return frames

        except ImportError:
            logger.warning("OpenCV not available, using placeholder")
            return [
                {
                    "frame_number": 0,
                    "timestamp": 0.0,
                    "path": "placeholder",
                }
            ]
        except Exception as e:
            logger.error("Frame extraction failed", error=str(e))
            return []

    def _extract_audio_and_transcribe(
        self,
        video_path: Path,
    ) -> Dict[str, Any]:
        """Extract audio from video and transcribe it."""
        try:
            import ffmpeg

            # Create temporary audio file
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_audio:
                audio_path = Path(tmp_audio.name)

            try:
                # Extract audio using ffmpeg
                (
                    ffmpeg
                    .input(str(video_path))
                    .output(str(audio_path), acodec="pcm_s16le", ac=1, ar="16k")
                    .overwrite_output()
                    .run(quiet=True)
                )

                # Transcribe audio
                transcription = self.audio_processor.transcribe_audio(audio_path)

                return transcription

            finally:
                # Cleanup temporary audio file
                if audio_path.exists():
                    audio_path.unlink()

        except ImportError:
            logger.warning("ffmpeg-python not available, using placeholder")
            return {
                "text": "[Audio transcription placeholder]",
                "segments": [],
                "language": "unknown",
            }
        except Exception as e:
            logger.error("Audio extraction failed", error=str(e))
            return {
                "text": "[Audio extraction failed]",
                "segments": [],
                "language": "unknown",
            }

    def _combine_frame_and_audio(
        self,
        frame_descriptions: List[Dict[str, Any]],
        audio_transcription: Dict[str, Any],
    ) -> str:
        """
        Combine frame descriptions and audio transcription into unified text.
        """
        parts = []

        # Add transcription first
        if audio_transcription.get("text"):
            parts.append("## Audio Transcription\n")
            parts.append(audio_transcription["text"])
            parts.append("\n\n")

        # Add frame descriptions with timestamps
        if frame_descriptions:
            parts.append("## Visual Content\n")
            for frame in frame_descriptions:
                timestamp = frame["timestamp"]
                description = frame["description"]
                parts.append(f"\n**[{timestamp:.1f}s]** {description}")

        return "".join(parts)
