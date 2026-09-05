FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for FAISS
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies (API-safe subset, no Windows packages)
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

# Copy application code
COPY jarvis/ jarvis/
COPY api/ api/
COPY config.json .

# Note: pywin32, PyQt6, keyboard are Windows-only and NOT included.
# The Docker container runs ONLY the FastAPI server.
# The tracker and overlay run natively on Windows.

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
