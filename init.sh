#!/bin/bash
# Pipeline E2E Validation CLI - Development Setup

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Pipeline E2E Validation CLI ==="
echo "Setting up development environment..."

# Check Python version
python3 --version || { echo "Python 3 is required"; exit 1; }

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Install dependencies
if [ -f "requirements.txt" ]; then
    echo "Installing dependencies..."
    pip install -r requirements.txt -q
fi

# Install package in development mode
if [ -f "setup.py" ] || [ -f "pyproject.toml" ]; then
    echo "Installing package in dev mode..."
    pip install -e . -q
fi

# Create necessary directories
mkdir -p screenshots
mkdir -p data

echo ""
echo "Setup complete! Available commands:"
echo "  python -m src.cli --help"
echo "  python -m src.cli validate --config config/pipeline-example.yml"
echo "  python -m src.cli status"
echo "  python -m src.cli report"
echo ""
echo "Run tests with: pytest tests/"
