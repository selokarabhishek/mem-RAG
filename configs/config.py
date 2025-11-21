"""
Configuration management using pydantic-settings.
Loads from environment variables and .env file.
"""
from typing import List, Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseSettings):
    """Application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

    # Application
    app_name: str = "MultimodalRAG"
    app_version: str = "1.0.0"
    environment: Literal["development", "staging", "production"] = "development"
    log_level: str = "INFO"

    # API Configuration
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_workers: int = 4

    # Streamlit UI
    streamlit_port: int = 8501


class MilvusConfig(BaseSettings):
    """Milvus vector database configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    milvus_host: str = "localhost"
    milvus_port: int = 19530
    milvus_user: str = "root"
    milvus_password: str = "Milvus"
    milvus_collection: str = "documents"
    milvus_index_type: str = "HNSW"
    milvus_metric_type: str = "COSINE"


class RedisConfig(BaseSettings):
    """Redis configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str = ""


class EmbeddingConfig(BaseSettings):
    """Embedding service configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    embedding_model: str = "BAAI/bge-m3"
    embedding_device: str = "cpu"
    embedding_batch_size: int = 32
    embedding_dim: int = 1024
    embedding_cache_enabled: bool = True


class DocumentProcessingConfig(BaseSettings):
    """Document processing configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    doc_processor: Literal["docling", "llamaparse"] = "docling"
    docling_dpi: int = 72
    max_file_size_mb: int = 100
    chunk_size: int = 512
    chunk_overlap: int = 100
    chunking_strategy: Literal["page", "recursive", "parent-child"] = "page"

    # LlamaParse
    llama_parse_api_key: str = ""


class RetrievalConfig(BaseSettings):
    """Retrieval and search configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    top_k_retrieval: int = 100
    top_k_final: int = 10
    hybrid_fusion_k: int = 60
    dense_weight: float = 0.4
    sparse_weight: float = 0.2
    colbert_weight: float = 0.4
    min_score_threshold: float = 0.3


class RerankerConfig(BaseSettings):
    """Reranking configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_top_k: int = 10
    cohere_api_key: str = ""
    jina_api_key: str = ""


class MemoryConfig(BaseSettings):
    """Memory service configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    mem0_enabled: bool = True
    mem0_vector_store: str = "milvus"
    mem0_graph_store: str = "redis"
    mem0_history_db: str = "sqlite"


class VLMConfig(BaseSettings):
    """Vision Language Model configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    vlm_provider: Literal["qwen", "gpt4o"] = "qwen"
    vlm_model: str = "Qwen/Qwen2.5-VL-7B-Instruct"
    vlm_device: str = "cuda"
    vlm_max_tokens: int = 2048
    vlm_temperature: float = 0.7

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"

    # Anthropic
    anthropic_api_key: str = ""


class MediaProcessingConfig(BaseSettings):
    """Media processing configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    # Video
    video_frame_sample_rate: int = 15  # seconds
    video_max_frames: int = 50

    # Audio
    audio_model: str = "large-v3"
    audio_device: str = "cpu"
    audio_compute_type: str = "int8"


class CeleryConfig(BaseSettings):
    """Celery task queue configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"


class MonitoringConfig(BaseSettings):
    """Monitoring and metrics configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    prometheus_port: int = 9090
    metrics_enabled: bool = True


class SecurityConfig(BaseSettings):
    """Security and rate limiting configuration."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    rate_limit_per_minute: int = 60
    api_key_enabled: bool = True
    api_keys: List[str] = Field(default_factory=lambda: ["demo-key-123"])


class Settings:
    """Main settings container."""

    def __init__(self):
        self.app = AppConfig()
        self.milvus = MilvusConfig()
        self.redis = RedisConfig()
        self.embedding = EmbeddingConfig()
        self.document_processing = DocumentProcessingConfig()
        self.retrieval = RetrievalConfig()
        self.reranker = RerankerConfig()
        self.memory = MemoryConfig()
        self.vlm = VLMConfig()
        self.media_processing = MediaProcessingConfig()
        self.celery = CeleryConfig()
        self.monitoring = MonitoringConfig()
        self.security = SecurityConfig()


# Global settings instance
settings = Settings()
