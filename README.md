# Multimodal RAG System

A production-ready multimodal RAG (Retrieval-Augmented Generation) pipeline capable of handling diverse document types (PDFs, images, audio, video) with hybrid search, intelligent reranking, and conversational memory.

## 🌟 Features

### Document Processing
- **Multi-format support**: PDFs, images, audio, video, and text
- **Docling integration**: Advanced PDF processing with layout analysis (1-3 pages/sec on CPU)
- **Text grounding strategy**: Converts all multimodal content to high-quality text (2x faster, 6x cheaper than multimodal embeddings)
- **Smart chunking**: Page-level, recursive, and parent-child strategies

### Embedding & Search
- **BGE-M3 embeddings**: 1024-dim, 100+ languages, 8K context, supports dense + sparse + ColBERT
- **Three-way hybrid search**: Combines BM25, dense vectors, and sparse vectors
- **Reciprocal Rank Fusion (RRF)**: Intelligent result combination
- **Milvus vector store**: Sub-10ms p50 latency at billions of vectors

### Reranking & Memory
- **Two-stage reranking**: Fast retrieval → cross-encoder reranking
- **BGE-reranker-v2-m3**: 56.51 NDCG@10, self-hosted
- **mem0 integration**: 26% accuracy improvement, 91% faster, 90% lower token usage
- **Conversation tracking**: Session memory + long-term memory + entity tracking

### LLM Integration
- **Primary**: Qwen2.5-VL-7B (self-hosted, Apache 2.0)
- **Fallback**: GPT-4o API
- **Citation support**: Automatic source tracking and formatting
- **Streaming responses**: Real-time answer generation

### API & UI
- **FastAPI backend**: RESTful API with OpenAPI docs
- **Streamlit UI**: User-friendly chat and document upload interface
- **🎤 Voice Input**: Speak your questions with automatic transcription (like ChatGPT)
- **Docker support**: Complete infrastructure with docker-compose
- **Monitoring**: Prometheus metrics ready

## 📋 Prerequisites

- Python 3.11+
- Docker and Docker Compose (for infrastructure)
- CUDA-capable GPU (optional, for Qwen2.5-VL)

## 🚀 Quick Start

### 1. Clone and Setup

```bash
git clone <repository-url>
cd mem-RAG

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your configuration
```

Key configurations:
- `EMBEDDING_MODEL`: Default is `BAAI/bge-m3`
- `VLM_PROVIDER`: Choose `qwen` (self-hosted) or `gpt4o` (API)
- `OPENAI_API_KEY`: Required if using GPT-4o
- `CHUNKING_STRATEGY`: `page` (default), `recursive`, or `parent-child`

### 3. Start Infrastructure

```bash
# Start Milvus, Redis, Elasticsearch, and PostgreSQL
docker-compose up -d

# Wait for services to be healthy
docker-compose ps
```

### 4. Run the API

```bash
# From project root
python -m uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000
```

API will be available at: http://localhost:8000
API docs (Swagger): http://localhost:8000/docs

### 5. Run the UI

**Standard UI:**
```bash
streamlit run src/ui/streamlit_app.py --server.port 8501
```

**Voice-Enabled UI (with microphone support):**
```bash
./scripts/start_voice_ui.sh
# or manually:
streamlit run src/ui/streamlit_voice_app.py --server.port 8501
```

UI will be available at: http://localhost:8501

**🎤 Voice Mode**: Enable in sidebar to speak your questions instead of typing!

## 📚 Usage

### Upload Documents

**Via UI:**
1. Open http://localhost:8501
2. Use sidebar to upload files
3. Click "Process Documents"

**Via API:**
```bash
curl -X POST "http://localhost:8000/documents/upload" \
  -H "X-API-Key: demo-key-123" \
  -F "file=@document.pdf"
```

### Search Documents

**Via API:**
```bash
curl -X POST "http://localhost:8000/search" \
  -H "X-API-Key: demo-key-123" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What is machine learning?",
    "top_k": 10
  }'
```

### Chat (RAG)

**Via UI:**
1. Type your question in the chat input
2. View answer with citations
3. Expand sources to see references

**Via API:**
```bash
curl -X POST "http://localhost:8000/chat" \
  -H "X-API-Key: demo-key-123" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Explain the main concepts from the documents",
    "user_id": "user123",
    "session_id": "session456",
    "top_k": 10,
    "use_memory": true,
    "use_reranking": true
  }'
```

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      User Interface                         │
│                    (Streamlit / API)                        │
└─────────────────────┬───────────────────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────────────────┐
│                    RAG Pipeline                             │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ Query → Memory → Hybrid Search → Rerank → LLM       │  │
│  └──────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
         │            │              │           │
┌────────▼────┐  ┌───▼────┐  ┌──────▼─────┐  ┌▼────────────┐
│  Document   │  │ Memory │  │   Vector   │  │     VLM     │
│  Processor  │  │ (mem0) │  │   Store    │  │ (Qwen/GPT)  │
│  (Docling)  │  │        │  │  (Milvus)  │  │             │
└─────────────┘  └────────┘  └────────────┘  └─────────────┘
```

## 🔧 Configuration

### Embedding Models

| Model | Dimension | Languages | Context | Cost/M Tokens |
|-------|-----------|-----------|---------|---------------|
| BGE-M3 (default) | 1024 | 100+ | 8K | $0.010 |
| Voyage-3 | 1024 | English | 32K | $0.060 |
| Jina CLIP v2 | 1024 | 89 | 8K | Self-hosted |

### Chunking Strategies

| Strategy | Best For | Accuracy | Variance |
|----------|----------|----------|----------|
| Page (default) | PDFs with tables/figures | 0.648 | Lowest |
| Recursive | General text | Variable | Medium |
| Parent-Child | Complex documents | Highest | Higher |

### Hybrid Search Weights

Default configuration (optimal for BGE-M3):
- Dense: 0.4
- Sparse: 0.2
- BM25: 0.4

Adjust in `.env`:
```
DENSE_WEIGHT=0.4
SPARSE_WEIGHT=0.2
# BM25 weight is calculated as 1.0 - dense - sparse
```

## 📊 Evaluation

Run evaluation suite:

```python
from tests.evaluation import run_evaluation_suite
from src.api.rag_pipeline import RAGPipeline
from src.api.vlm_service import VLMService

# Initialize services
vlm = VLMService(provider="gpt4o", api_key="your-key")
# ... initialize other services

results = run_evaluation_suite(
    rag_pipeline=pipeline,
    vlm_service=vlm,
    test_dataset_path="path/to/test_cases.json"
)

print(f"Hit Rate: {results.hit_rate:.3f}")
print(f"MRR: {results.mrr:.3f}")
print(f"NDCG: {results.ndcg:.3f}")
print(f"Avg Latency: {results.avg_latency:.3f}s")
```

## 🐛 Troubleshooting

### Milvus Connection Issues

```bash
# Check if Milvus is running
docker-compose ps milvus

# View logs
docker-compose logs milvus

# Restart services
docker-compose restart
```

### Out of Memory Errors

Reduce batch size in `.env`:
```
EMBEDDING_BATCH_SIZE=8  # Default is 32
```

### Slow Processing

For faster PDF processing:
- Reduce DPI: `DOCLING_DPI=72` (default)
- Use GPU for embeddings: `EMBEDDING_DEVICE=cuda`
- Enable caching: `EMBEDDING_CACHE_ENABLED=true`

## 🔒 Security

### API Keys

Set custom API keys in `.env`:
```
API_KEYS=["your-secret-key-1", "your-secret-key-2"]
```

Use in requests:
```bash
curl -H "X-API-Key: your-secret-key-1" ...
```

### Rate Limiting

Configure in `.env`:
```
RATE_LIMIT_PER_MINUTE=60
```

## 📈 Performance

### Benchmarks (on typical hardware)

| Operation | Latency | Throughput |
|-----------|---------|------------|
| PDF Processing (Docling) | 300-1000ms/page | 1-3 pages/sec |
| Embedding (BGE-M3, CPU) | 50-100ms/batch | 320-640 docs/sec |
| Hybrid Search (100K docs) | 50-200ms | - |
| Reranking (100→10) | 200-500ms | - |
| Full RAG Query | 1-3s | - |

### Optimization Tips

1. **Use GPU**: Set `EMBEDDING_DEVICE=cuda` and `VLM_DEVICE=cuda`
2. **Enable caching**: `EMBEDDING_CACHE_ENABLED=true`
3. **Adjust retrieval**: Lower `TOP_K_RETRIEVAL` for faster searches
4. **Batch uploads**: Process multiple documents in parallel

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Submit a pull request

## 📝 License

[Add your license here]

## 🙏 Acknowledgments

Built with:
- [Docling](https://github.com/DS4SD/docling) - Document processing
- [FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding) - BGE-M3 embeddings
- [Milvus](https://milvus.io/) - Vector database
- [mem0](https://github.com/mem0ai/mem0) - Conversation memory
- [FastAPI](https://fastapi.tiangolo.com/) - API framework
- [Streamlit](https://streamlit.io/) - UI framework

## 📞 Support

For issues and questions:
- Create an issue in the repository
- Check existing documentation
- Review API docs at http://localhost:8000/docs

---

**Note**: This is a production-ready system, but always test thoroughly with your specific use case before deploying to production.
