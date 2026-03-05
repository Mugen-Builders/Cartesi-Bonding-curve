# Build Python wheels for linux/riscv64 (e.g. for Cartesi).
# Run with: docker buildx build --platform linux/riscv64 -f build-riscv64-wheels.Dockerfile --output type=local,dest=./wheels-output .
# Requires Docker Buildx with QEMU (docker run --privileged --rm tonistiigi/binfmt --install all).
# Uses the same Cartesi Python base as the dApp so the platform (riscv64) is available.

FROM cartesi/python:3.13.2-slim-noble

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libffi-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Prefer pre-built riscv64 wheels when available (numpy, pandas, etc.)
ENV PIP_EXTRA_INDEX_URL="https://ext.kmtea.eu/simple"

# Build wheels for conding and its dependencies. Retries and timeout help with transient network/DNS in QEMU.
RUN pip wheel --no-cache-dir --retries 5 --timeout 120 \
    "conding==0.1.3" \
    -w /out

# Default: output directory for wheels
VOLUME /out
