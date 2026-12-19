# Build worker image: Python 3.11 (+ bpy 5.0 as a module), Node 20, git-lfs. Build from the repo root:
#   docker build -f worker/Dockerfile -t walkthrough-worker .
#   docker run --rm -e WORKER_TOKEN=... walkthrough-worker --api https://APP --loop --fast
# GPU (NVIDIA): add --gpus all and -e CYCLES_DEVICE=OPTIX (or CUDA), then pass --gpu instead of relying on the CPU.
FROM python:3.11-slim-bookworm

# libraries bpy needs headless (X/GL stubs, no display), node 20, git-lfs
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl gnupg git git-lfs \
      libxrender1 libxi6 libxkbcommon0 libxxf86vm1 libxfixes3 libsm6 libgl1 libegl1 libgomp1 \
 && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && rm -rf /var/lib/apt/lists/* \
 && git lfs install --system

WORKDIR /app
# two interpreters, as on a laptop: .venv (plan tools) and .venv-bpy (Blender as a Python module)
RUN python -m venv .venv && .venv/bin/pip install --no-cache-dir pillow numpy scipy opencv-python-headless pypdfium2 ezdxf \
 && .venv/bin/pip install --no-cache-dir --no-deps rapidocr-onnxruntime==1.2.3 \
 && .venv/bin/pip install --no-cache-dir onnxruntime pyclipper shapely pyyaml six \
 && python -m venv .venv-bpy && .venv-bpy/bin/pip install --no-cache-dir bpy==5.0.1 numpy
COPY tools/package.json tools/package-lock.json tools/
RUN cd tools && npm ci --no-audit --no-fund
COPY schemas schemas
COPY tools tools
COPY blender blender
COPY worker worker
COPY data/rule_waivers.json data/rule_waivers.json
# procedural textures are the same for every house: make them once at image build time
RUN .venv-bpy/bin/python blender/textures.py

ENV WALK_PY=/app/.venv/bin/python WALK_BPY=/app/.venv-bpy/bin/python PYTHONUNBUFFERED=1
ENTRYPOINT ["/app/.venv/bin/python", "worker/run.py"]
CMD ["--help"]
