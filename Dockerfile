# ============================================================
# ScholarShield AI — Production Dockerfile
# ============================================================

FROM python:3.11-slim

WORKDIR /app

# Set environment variables (standardized to port 8000)
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 \
    HOST=0.0.0.0

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy complete project codebase
COPY . .

# Expose standardized server port
EXPOSE 8000

# Start FastAPI server using dynamic PORT environment variable (default 8000)
CMD ["sh", "-c", "python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
