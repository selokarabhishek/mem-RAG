#!/bin/bash
# Complete setup script for Multimodal RAG system

echo "🔧 Setting up Multimodal RAG System..."
echo ""

# Check Python version
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
REQUIRED_VERSION="3.11"

echo "Checking Python version..."
if ! python3 -c "import sys; exit(0 if sys.version_info >= (3, 11) else 1)"; then
    echo "❌ Python 3.11+ required. Current: $PYTHON_VERSION"
    exit 1
fi
echo "✅ Python version: $PYTHON_VERSION"
echo ""

# Create virtual environment
echo "Creating virtual environment..."
if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "✅ Virtual environment created"
else
    echo "✅ Virtual environment already exists"
fi
echo ""

# Activate virtual environment
echo "Activating virtual environment..."
source venv/bin/activate
echo "✅ Virtual environment activated"
echo ""

# Upgrade pip
echo "Upgrading pip..."
pip install --upgrade pip
echo ""

# Install dependencies
echo "Installing dependencies..."
echo "This may take several minutes..."
pip install -r requirements.txt
echo "✅ Dependencies installed"
echo ""

# Create .env file
echo "Setting up environment configuration..."
if [ ! -f .env ]; then
    cp .env.example .env
    echo "✅ Created .env file"
    echo "⚠️  Please edit .env and configure your settings"
else
    echo "✅ .env file already exists"
fi
echo ""

# Create data directories
echo "Creating data directories..."
mkdir -p data/uploads data/processed data/vectors
echo "✅ Data directories created"
echo ""

# Check Docker
echo "Checking Docker..."
if command -v docker &> /dev/null; then
    echo "✅ Docker found"

    if command -v docker-compose &> /dev/null; then
        echo "✅ Docker Compose found"
        echo ""
        echo "To start infrastructure services, run:"
        echo "  docker-compose up -d"
    else
        echo "⚠️  Docker Compose not found. Please install it."
    fi
else
    echo "⚠️  Docker not found. Please install Docker to run infrastructure."
fi
echo ""

echo "======================================"
echo "✅ Setup completed successfully!"
echo "======================================"
echo ""
echo "Next steps:"
echo "1. Edit .env file with your configuration"
echo "2. Start infrastructure: docker-compose up -d"
echo "3. Start API: ./scripts/start_api.sh"
echo "4. Start UI: ./scripts/start_ui.sh"
echo ""
echo "Documentation: README.md"
echo "API Docs: http://localhost:8000/docs (after starting API)"
echo "UI: http://localhost:8501 (after starting UI)"
