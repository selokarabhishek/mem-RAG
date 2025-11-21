#!/bin/bash
# Start the Streamlit UI

echo "Starting Multimodal RAG UI..."

# Check if virtual environment is activated
if [ -z "$VIRTUAL_ENV" ]; then
    echo "⚠️  Virtual environment not activated. Please run:"
    echo "   source venv/bin/activate"
    exit 1
fi

# Start Streamlit
echo "🚀 Starting UI on http://localhost:8501"

streamlit run src/ui/streamlit_app.py \
    --server.port 8501 \
    --server.address 0.0.0.0 \
    --server.headless true
