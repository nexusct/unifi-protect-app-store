# Nexus Vision AI runtime image.
# CUDA base for GPU inference; CPU profile uses the same image (torch picks device).
# Ubuntu 24.04 supplies Python 3.12, which the patched Pillow, filelock, and dnspython releases require.
FROM nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04@sha256:8aef630a54bc5c5146ae5ce68e6af5caa3df0fb690bb91544175c91f307e4356

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv \
    ca-certificates ffmpeg gosu libgl1 libglib2.0-0 libsm6 libxext6 \
    && ln -sf /usr/bin/python3 /usr/bin/python \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements.lock ./
# Ubuntu 24.04's distro pip is outside the pinned application set.
RUN python -m pip install --upgrade "pip==26.2.1" "wheel==0.48.0" "setuptools==84.0.0"
# Install the CUDA 12.6 PyTorch pair only from the matching official index.
# cu121 stops at torch 2.5.1, which is still affected by GHSA-53q9-r3pm-6pq6 and GHSA-63cw-57p8-fm3p.
# Then resolve all remaining application packages from normal PyPI.
RUN python -m pip install --index-url https://download.pytorch.org/whl/cu126 \
    "torch==2.13.0" "torchvision==0.28.0"
RUN python -m pip install -r requirements.lock

COPY src/ ./src/
COPY config/ ./config/
COPY assets/ ./assets/
COPY scripts/ ./scripts/
COPY landing/ ./landing/
COPY storefront/ ./storefront/
COPY guide/ ./guide/
COPY setup/ ./setup/
COPY docker/entrypoint.sh /app/docker/entrypoint.sh

# Keep manifests, public catalog data, and module artwork synchronized.
RUN python scripts/build_marketplace_catalog.py \
    && python scripts/generate_marketplace_icons.py

ENV PYTHONPATH=/app/src \
    VISION_CONFIG=/config/sites.yaml \
    VISION_RUNTIME_SETTINGS=/config/runtime-settings.json \
    VISION_DATA=/data \
    VISION_MODELS=/models \
    VISION_EVIDENCE=/evidence

RUN chmod 0755 /app/docker/entrypoint.sh \
    && chmod -R a+rX /app/assets /app/landing /app/storefront /app/guide /app/setup \
    && mkdir -p /config /data /models /evidence
EXPOSE 8090

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/health', timeout=3).read()" || exit 1

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["python", "src/main.py"]
