# SkillScan: the embedding model (as ONNX) and the job index built in; no torch in the image.
# Build:  docker build -t skillscan .
# Run:    docker run -p 8000:8000 -e LLM_PROVIDER=groq -e GROQ_API_KEY=... skillscan
# Keys come only from the host's environment at run time: .env is never copied (.dockerignore),
# and the build fails if one got in.

# 1. Export all-MiniLM-L6-v2 to ONNX. torch is needed for this step only; the stage is thrown away.
FROM python:3.13-slim AS export
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 HF_HUB_DISABLE_TELEMETRY=1
WORKDIR /build
COPY requirements-export.txt .
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
 && pip install -r requirements-export.txt
COPY backend/__init__.py backend/embedder.py backend/
COPY backend/scripts/export_onnx.py backend/scripts/
# Downloads the model from the Hugging Face Hub, exports it and checks it against torch.
RUN python backend/scripts/export_onnx.py --out /models/all-MiniLM-L6-v2-onnx

# 2. The app's own dependencies: ONNX Runtime and tokenizers, no torch.
FROM python:3.13-slim AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt .
RUN pip install -r requirements.txt \
 && ! pip show torch sentence-transformers 2>/dev/null | grep -q Name

FROM python:3.13-slim
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TOKENIZERS_PARALLELISM=false
RUN useradd --create-home --uid 1000 app && mkdir /app && chown app:app /app
WORKDIR /app
COPY --from=deps /opt/venv /opt/venv
COPY --from=export --chown=app:app /models models
COPY --chown=app:app backend backend
COPY --chown=app:app frontend frontend
COPY --chown=app:app mock_data.json .
USER app
# Builds the job index with the ONNX model, from the skills saved with the jobs: no LLM and no
# key. Then makes sure no .env slipped in.
RUN python backend/scripts/seed_jobs.py --skills-from backend/data/indexed_skills.json \
 && test ! -e .env
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/api/health', timeout=4)"
# The app reads the client address itself (TRUSTED_PROXY_HOPS, CLIENT_IP_HEADER), so uvicorn's
# own proxy-header handling is off. Hosts that set PORT get it.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers"]
