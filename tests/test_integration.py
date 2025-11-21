"""
Integration tests for the Multimodal RAG system.
Tests the complete flow from document upload to chat response.
"""
import sys
import os
from pathlib import Path
import tempfile
import time

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from fastapi.testclient import TestClient

from configs.config import settings
from src.api.main import app, services


@pytest.fixture
def client():
    """Create a test client."""
    return TestClient(app)


@pytest.fixture
def sample_document():
    """Create a sample text document for testing."""
    content = """
    # Sample Document for Testing

    This is a sample document to test the Multimodal RAG system.

    ## Introduction
    The system supports multiple document types including PDFs, images, audio, and video.

    ## Features
    - Document processing with Docling
    - BGE-M3 embeddings
    - Hybrid search (BM25 + dense + sparse)
    - Intelligent reranking
    - Conversation memory

    ## Conclusion
    This is a production-ready RAG pipeline.
    """

    with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        f.write(content)
        tmp_path = Path(f.name)

    yield tmp_path

    # Cleanup
    if tmp_path.exists():
        tmp_path.unlink()


def test_health_check(client):
    """Test health check endpoint."""
    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "app" in data
    assert "version" in data
    assert "timestamp" in data


def test_document_upload(client, sample_document):
    """Test document upload endpoint."""
    # Skip if API key validation is enabled but no key provided
    headers = {}
    if settings.security.api_key_enabled:
        headers["X-API-Key"] = settings.security.api_keys[0]

    with open(sample_document, 'rb') as f:
        files = {"file": (sample_document.name, f, "text/plain")}
        response = client.post("/documents/upload", files=files, headers=headers)

    assert response.status_code == 200
    data = response.json()

    assert "doc_id" in data
    assert "filename" in data
    assert data["filename"] == sample_document.name
    assert "num_chunks" in data
    assert data["num_chunks"] > 0
    assert data["doc_type"] == "text"

    return data["doc_id"]


def test_search(client, sample_document):
    """Test search endpoint."""
    # First upload a document
    headers = {}
    if settings.security.api_key_enabled:
        headers["X-API-Key"] = settings.security.api_keys[0]

    with open(sample_document, 'rb') as f:
        files = {"file": (sample_document.name, f, "text/plain")}
        upload_response = client.post("/documents/upload", files=files, headers=headers)

    assert upload_response.status_code == 200

    # Wait a moment for indexing
    time.sleep(1)

    # Now search
    search_request = {
        "query": "What are the features of the system?",
        "top_k": 5
    }
    response = client.post("/search", json=search_request, headers=headers)

    assert response.status_code == 200
    data = response.json()

    assert "results" in data
    assert "num_results" in data
    assert "query" in data
    assert data["query"] == search_request["query"]
    assert len(data["results"]) <= search_request["top_k"]

    # Check result structure
    if len(data["results"]) > 0:
        result = data["results"][0]
        assert "id" in result
        assert "score" in result
        assert "content" in result
        assert "metadata" in result
        assert "method_scores" in result


def test_chat(client, sample_document):
    """Test chat endpoint."""
    # First upload a document
    headers = {}
    if settings.security.api_key_enabled:
        headers["X-API-Key"] = settings.security.api_keys[0]

    with open(sample_document, 'rb') as f:
        files = {"file": (sample_document.name, f, "text/plain")}
        upload_response = client.post("/documents/upload", files=files, headers=headers)

    assert upload_response.status_code == 200

    # Wait for indexing
    time.sleep(1)

    # Now chat
    chat_request = {
        "query": "What is this document about?",
        "user_id": "test_user",
        "session_id": "test_session",
        "top_k": 5,
        "use_memory": True,
        "use_reranking": True
    }
    response = client.post("/chat", json=chat_request, headers=headers)

    assert response.status_code == 200
    data = response.json()

    assert "answer" in data
    assert "citations" in data
    assert "metadata" in data

    # Check answer is not empty
    assert len(data["answer"]) > 0

    # Check metadata
    assert "elapsed_seconds" in data["metadata"]
    assert "num_results" in data["metadata"]
    assert "used_memory" in data["metadata"]
    assert "used_reranking" in data["metadata"]


def test_end_to_end_flow(client, sample_document):
    """
    Test complete end-to-end flow:
    1. Upload document
    2. Search for content
    3. Ask questions via chat
    4. Verify memory works
    """
    headers = {}
    if settings.security.api_key_enabled:
        headers["X-API-Key"] = settings.security.api_keys[0]

    # Step 1: Upload document
    print("\n=== Step 1: Upload Document ===")
    with open(sample_document, 'rb') as f:
        files = {"file": (sample_document.name, f, "text/plain")}
        upload_response = client.post("/documents/upload", files=files, headers=headers)

    assert upload_response.status_code == 200
    doc_data = upload_response.json()
    print(f"Uploaded document: {doc_data['doc_id']}, Chunks: {doc_data['num_chunks']}")

    time.sleep(1)  # Wait for indexing

    # Step 2: Search
    print("\n=== Step 2: Search ===")
    search_response = client.post(
        "/search",
        json={"query": "features", "top_k": 3},
        headers=headers
    )
    assert search_response.status_code == 200
    search_data = search_response.json()
    print(f"Found {search_data['num_results']} results")

    # Step 3: First chat
    print("\n=== Step 3: First Chat ===")
    chat1_response = client.post(
        "/chat",
        json={
            "query": "What features does the system have?",
            "user_id": "integration_test_user",
            "session_id": "integration_test_session",
            "top_k": 3,
            "use_memory": True,
            "use_reranking": True
        },
        headers=headers
    )
    assert chat1_response.status_code == 200
    chat1_data = chat1_response.json()
    print(f"Answer 1: {chat1_data['answer'][:100]}...")
    print(f"Citations: {len(chat1_data['citations'])}")

    # Step 4: Second chat with memory
    print("\n=== Step 4: Second Chat (with memory) ===")
    chat2_response = client.post(
        "/chat",
        json={
            "query": "Can you elaborate on the first feature you mentioned?",
            "user_id": "integration_test_user",
            "session_id": "integration_test_session",
            "top_k": 3,
            "use_memory": True,
            "use_reranking": True
        },
        headers=headers
    )
    assert chat2_response.status_code == 200
    chat2_data = chat2_response.json()
    print(f"Answer 2: {chat2_data['answer'][:100]}...")

    # Verify memory was used
    assert chat2_data["metadata"]["used_memory"] == True

    print("\n=== Integration Test Passed ===")


def test_component_integration():
    """
    Test that all components are properly initialized and connected.
    """
    # Check all required services exist
    required_services = [
        "document_processor",
        "chunking_service",
        "embedding_service",
        "vector_store",
        "hybrid_search",
        "reranker",
        "memory_service",
        "vlm_service",
        "rag_pipeline"
    ]

    for service_name in required_services:
        assert service_name in services, f"Service {service_name} not initialized"
        assert services[service_name] is not None, f"Service {service_name} is None"

    print("\n=== Component Integration Check Passed ===")
    print(f"All {len(required_services)} services properly initialized")


if __name__ == "__main__":
    """
    Run integration tests manually.
    Usage: python test_integration.py
    """
    print("Running Multimodal RAG Integration Tests")
    print("=" * 50)

    # Note: You need to start the infrastructure first:
    # docker-compose up -d

    # Run pytest
    pytest.main([__file__, "-v", "-s"])
