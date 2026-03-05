# Building RISC-V 64-bit wheels for conding

The Cartesi dApp image runs on **linux/riscv64**. PyPI does not publish riscv64 wheels for **conding** or some of its dependencies (e.g. **param**, **numpy**, **pandas**). Without wheels, `pip install conding` in the image fails or tries to build from source and can timeout or fail.

This directory provides a way to **build** linux/riscv64 wheels yourself and drop them into the image so the backend can use the conding library instead of the in-dapp Bancor fallback.

## Prerequisites

- **Docker** and **Docker Buildx**
- **QEMU** support for riscv64 so Buildx can run a linux/riscv64 build. One-time setup:
  ```bash
  docker run --privileged --rm tonistiigi/binfmt --install all
  ```

## Steps

1. **Build the wheels** (from this directory, `v2.0/bonding-curve-demo/`):
   ```bash
   chmod +x build-wheels.sh   # if needed
   ./build-wheels.sh
   ```
   - The script runs a Docker build with `--platform linux/riscv64` using `build-riscv64-wheels.Dockerfile`.
   - It uses the [KumaTea riscv64 wheel index](https://github.com/KumaTea/riscv-wheels) when possible so packages like numpy/pandas may be downloaded instead of built.
   - Build time can be long (QEMU emulation; any packages not available as wheels are built from source).

2. **Result**  
   Wheel files are written into `./wheels/`. The main `Dockerfile` copies `wheels/` into the image and runs `pip install ./wheels/*.whl` when building the dApp. So after a successful wheel build, run:
   ```bash
   cartesi build
   ```
   and the resulting image will use conding at runtime (no “Conding not available” fallback).

## If the wheel build fails

- **Out of memory / timeout:** The build runs under QEMU and can take **50+ minutes**. Increase Docker memory or run on a machine with more RAM.
- **Network / DNS errors** (e.g. "No address associated with hostname" when fetching from PyPI): The build uses pip with retries. If it still fails, retry when your network is stable, or run the build in an environment where Docker has reliable DNS (e.g. not a restricted sandbox).
- **Missing dependency / build error:** conding pulls in param, panel, pandas, numpy, hvplot, holoviews. If a dependency has no riscv64 wheel and fails to build from source, you may need to patch the wheel Dockerfile or skip conding and rely on the in-dapp Bancor math (default).

## No wheels present

If `wheels/` is empty (or only contains `.gitkeep`), the main Dockerfile does not install conding. The app uses the built-in Bancor implementation, which matches conding’s formulas; behavior is the same, only the library used differs.
