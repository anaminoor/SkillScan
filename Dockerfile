# SkillScan: CPU-only torch, the embedding model and the job index built in.
# Build:  docker build -t skillscan .
# Run:    docker run -p 8000:8000 -e LLM_PROVIDER=groq -e GROQ_API_KEY=... skillscan
# Keys come only from the host's environment at run time: .env is never copied (.dockerignore),
# and the build fails if one got in.

FROM python:3.13-slim AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt .
# CPU-only torch first, then pinned, so sentence-transformers cannot pull the CUDA build from PyPI.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
 && echo "torch==2.15.0" > /tmp/constraints.txt \
 && pip install --constraint /tmp/constraints.txt -r requirements.txt

FROM python:3.13-slim
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/app/.cache/huggingface \
    TOKENIZERS_PARALLELISM=false
RUN useradd --create-home --uid 1000 app && mkdir /app && chown app:app /app
WORKDIR /app
COPY --from=deps /opt/venv /opt/venv
COPY --chown=app:app backend backend
COPY --chown=app:app frontend frontend
COPY --chown=app:app mock_data.json .
USER app
# Downloads the embedding model and builds the job index from the skills saved with the jobs:
# no LLM and no key. Then makes sure no .env slipped in.
RUN python backend/scripts/seed_jobs.py --skills-from backend/data/indexed_skills.json \
 && test ! -e .env
# Everything is local now: never reach the Hugging Face Hub at run time.
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/api/health', timeout=4)"
# The app reads the client address itself (TRUSTED_PROXY_HOPS, CLIENT_IP_HEADER), so uvicorn's
# own proxy-header handling is off. Hosts that set PORT get it.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers"]
