#!/bin/bash
# Start the Streamlit UI with voice input support

echo "Starting Multimodal RAG UI with Voice Input..."

# Check if virtual environment is activated
if [ -z "$VIRTUAL_ENV" ]; then
    echo "⚠️  Virtual environment not activated. Please run:"
    echo "   source venv/bin/activate"
    exit 1
fi

# Start Streamlit with voice-enabled app
echo "🚀 Starting UI with voice input on http://localhost:8501"
echo "🎤 Voice mode can be enabled in the sidebar"

streamlit run src/ui/streamlit_voice_app.py \
    --server.port 8501 \
    --server.address 0.0.0.0 \
    --server.headless true
