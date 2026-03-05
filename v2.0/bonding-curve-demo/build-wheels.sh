#!/usr/bin/env bash
# Build linux/riscv64 Python wheels for conding and dependencies.
# Prerequisites: Docker Buildx, QEMU for riscv64 (e.g. docker run --privileged --rm tonistiigi/binfmt --install all).
# Output: ./wheels/*.whl (used by the main Dockerfile when building the dApp image).
# This can take a long time (QEMU emulation; some packages may build from source).

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "Building riscv64 wheels (conding and deps). This may take a long time..."
docker buildx build --platform linux/riscv64 \
  -f build-riscv64-wheels.Dockerfile \
  --output type=local,dest=./wheels-output \
  .

mkdir -p wheels
# buildx type=local exports the image root; wheels are in /out
if [ -d "wheels-output/out" ] && [ -n "$(ls wheels-output/out/*.whl 2>/dev/null)" ]; then
  cp -v wheels-output/out/*.whl wheels/
  echo "Wheels copied to ./wheels/"
  rm -rf wheels-output
else
  echo "No wheels in wheels-output/out; build may have failed. Check the build log."
  exit 1
fi
