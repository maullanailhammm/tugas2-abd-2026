
# ============================================================
# Global Earthquake Analytics Dashboard
#
# Purpose:
# Local container execution and reproducibility.
# Public deployment uses Streamlit Community Cloud.
# ============================================================

# Pinned multi-platform manifest digest for reproducible Python 3.12 builds.
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

# Working Directory
WORKDIR /app

# Python Environment Configuration
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# System Dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Runtime Dependencies
COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

# Copy Application Source
COPY . .

# Streamlit Port
EXPOSE 8501

# Application Health Check
HEALTHCHECK CMD curl --fail http://localhost:8501/_stcore/health || exit 1

# Application Entry Point
ENTRYPOINT ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
