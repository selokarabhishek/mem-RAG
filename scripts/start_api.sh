#!/bin/bash
# Start the FastAPI backend

echo "Starting Multimodal RAG API..."

# Check if .env exists
if [ ! -f .env ]; then
    echo "⚠️  .env file not found. Copying from .env.example..."
    cp .env.example .env
    echo "✅ Created .env file. Please configure it before running."
    exit 1
fi

# Check if virtual environment is activated
if [ -z "$VIRTUAL_ENV" ]; then
    echo "⚠️  Virtual environment not activated. Please run:"
    echo "   source venv/bin/activate"
    exit 1
fi

# Start API
echo "🚀 Starting API server on http://localhost:8000"
echo "📚 API docs available at http://localhost:8000/docs"

python -m uvicorn src.api.main:app \
    --reload \
    --host 0.0.0.0 \
    --port 8000 \
    --log-level info
