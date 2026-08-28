# 🐦 ChirpSieve — container image
# One-command deployment: the named volume in docker-compose.yml persists
# data/chirpsieve.db (search history + saved leads) across restarts/redeploys.

FROM python:3.11-slim

# Never run as root inside the container.
RUN useradd --create-home --uid 1000 chirp
WORKDIR /app

# Install dependencies first (better layer caching).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the app source. `.dockerignore` keeps .env/.venv/data/tests out.
COPY --chown=chirp:chirp . .

# Streamlit must not write usage stats to ~/.streamlit (breaks in read-only
# homes) and must bind to 0.0.0.0 so the port is reachable outside the network.
ENV STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    PYTHONUNBUFFERED=1

USER chirp
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)"

CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", "--server.address=0.0.0.0", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
