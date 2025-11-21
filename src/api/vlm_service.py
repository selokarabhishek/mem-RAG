"""
Vision Language Model service.
Primary: Qwen2.5-VL-7B (self-hosted)
Fallback: GPT-4o API
"""
from typing import List, Dict, Any, Optional, Union, Literal
from pathlib import Path
import base64

from configs.logging_config import get_logger

logger = get_logger(__name__)


class VLMService:
    """
    Vision Language Model service with provider abstraction.
    """

    def __init__(
        self,
        provider: Literal["qwen", "gpt4o"] = "qwen",
        model_name: str = "Qwen/Qwen2.5-VL-7B-Instruct",
        device: str = "cuda",
        max_tokens: int = 2048,
        temperature: float = 0.7,
        api_key: Optional[str] = None,
    ):
        """
        Initialize VLM service.

        Args:
            provider: VLM provider (qwen, gpt4o)
            model_name: Model name/path
            device: Device for local models (cuda, cpu)
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature
            api_key: API key for cloud providers
        """
        self.provider = provider
        self.model_name = model_name
        self.device = device
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.api_key = api_key

        self._model = None
        self._processor = None
        self._client = None

        logger.info(
            "VLMService initialized",
            provider=provider,
            model=model_name,
            device=device,
        )

    def _load_model(self):
        """Lazy load the VLM model."""
        if self._model is not None or self._client is not None:
            return

        try:
            if self.provider == "qwen":
                self._load_qwen_model()
            elif self.provider == "gpt4o":
                self._load_openai_client()
            else:
                raise ValueError(f"Unknown provider: {self.provider}")

        except Exception as e:
            logger.error("Failed to load VLM model", error=str(e))
            raise

    def _load_qwen_model(self):
        """Load Qwen2.5-VL model using transformers."""
        try:
            from transformers import Qwen2VLForConditionalGeneration, AutoProcessor
            import torch

            # Load model
            self._model = Qwen2VLForConditionalGeneration.from_pretrained(
                self.model_name,
                torch_dtype=torch.bfloat16 if self.device == "cuda" else torch.float32,
                device_map="auto" if self.device == "cuda" else None,
            )

            # Load processor
            self._processor = AutoProcessor.from_pretrained(self.model_name)

            if self.device == "cpu":
                self._model = self._model.to(self.device)

            logger.info("Qwen2.5-VL model loaded successfully")

        except ImportError:
            logger.error("transformers not installed or Qwen model not available")
            raise
        except Exception as e:
            logger.error("Failed to load Qwen model", error=str(e))
            raise

    def _load_openai_client(self):
        """Load OpenAI client for GPT-4o."""
        try:
            from openai import OpenAI

            if not self.api_key:
                raise ValueError("OpenAI API key required")

            self._client = OpenAI(api_key=self.api_key)

            logger.info("OpenAI client initialized")

        except ImportError:
            logger.error("openai package not installed")
            raise

    def describe_image(
        self,
        image_path: Union[str, Path],
        prompt: Optional[str] = None,
    ) -> str:
        """
        Generate description for an image.

        Args:
            image_path: Path to image file
            prompt: Optional custom prompt

        Returns:
            Image description
        """
        self._load_model()

        default_prompt = (
            "Describe this image in detail. Include objects, people, actions, "
            "text, colors, and any other relevant information."
        )
        effective_prompt = prompt or default_prompt

        logger.info(
            "Describing image",
            path=str(image_path),
            prompt_length=len(effective_prompt),
        )

        try:
            if self.provider == "qwen":
                return self._describe_image_qwen(image_path, effective_prompt)
            elif self.provider == "gpt4o":
                return self._describe_image_gpt4o(image_path, effective_prompt)
            else:
                return "[Image description not available]"

        except Exception as e:
            logger.error("Image description failed", error=str(e))
            return f"[Error describing image: {str(e)}]"

    def _describe_image_qwen(
        self,
        image_path: Union[str, Path],
        prompt: str,
    ) -> str:
        """Describe image using Qwen2.5-VL."""
        try:
            from PIL import Image
            import torch

            # Load image
            image = Image.open(image_path).convert("RGB")

            # Prepare inputs
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "image": image},
                        {"type": "text", "text": prompt},
                    ],
                }
            ]

            # Prepare for inference
            text = self._processor.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
            )

            inputs = self._processor(
                text=[text],
                images=[image],
                return_tensors="pt",
            )

            if self.device == "cuda":
                inputs = inputs.to(self.device)

            # Generate
            with torch.no_grad():
                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=self.max_tokens,
                    temperature=self.temperature,
                    do_sample=True,
                )

            # Decode
            generated_text = self._processor.batch_decode(
                outputs,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            )[0]

            # Extract response (after prompt)
            response = generated_text.split("assistant\n")[-1].strip()

            return response

        except Exception as e:
            logger.error("Qwen image description failed", error=str(e))
            return "[Qwen processing failed]"

    def _describe_image_gpt4o(
        self,
        image_path: Union[str, Path],
        prompt: str,
    ) -> str:
        """Describe image using GPT-4o."""
        try:
            # Encode image to base64
            with open(image_path, "rb") as f:
                image_data = base64.b64encode(f.read()).decode("utf-8")

            # Determine mime type
            suffix = Path(image_path).suffix.lower()
            mime_types = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".gif": "image/gif",
                ".webp": "image/webp",
            }
            mime_type = mime_types.get(suffix, "image/jpeg")

            # Call GPT-4o
            response = self._client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{image_data}",
                                },
                            },
                        ],
                    }
                ],
                max_tokens=self.max_tokens,
                temperature=self.temperature,
            )

            return response.choices[0].message.content

        except Exception as e:
            logger.error("GPT-4o image description failed", error=str(e))
            return "[GPT-4o processing failed]"

    def analyze_document(
        self,
        image_path: Union[str, Path],
        prompt: Optional[str] = None,
    ) -> str:
        """
        Analyze a document image (e.g., scanned PDF page).

        Args:
            image_path: Path to document image
            prompt: Optional custom prompt

        Returns:
            Document analysis
        """
        default_prompt = (
            "Extract and describe all text, tables, figures, and other content "
            "from this document. Preserve structure and formatting."
        )
        effective_prompt = prompt or default_prompt

        return self.describe_image(image_path, effective_prompt)

    def generate_text(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
    ) -> str:
        """
        Generate text without image (pure LLM).

        Args:
            prompt: User prompt
            system_prompt: Optional system prompt

        Returns:
            Generated text
        """
        self._load_model()

        logger.info("Generating text", prompt_length=len(prompt))

        try:
            if self.provider == "gpt4o":
                messages = []
                if system_prompt:
                    messages.append({"role": "system", "content": system_prompt})
                messages.append({"role": "user", "content": prompt})

                response = self._client.chat.completions.create(
                    model="gpt-4o",
                    messages=messages,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                )

                return response.choices[0].message.content

            else:
                # Qwen can also do text-only
                logger.warning("Text generation not optimized for Qwen-VL, using GPT-4o fallback recommended")
                return "[Text generation requires GPT-4o provider]"

        except Exception as e:
            logger.error("Text generation failed", error=str(e))
            return f"[Error generating text: {str(e)}]"
