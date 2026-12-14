# The review service: FastAPI + goreport, KataGo on the GPU, Ollama writing the notes, in one image for Cloud Run (L4).
# Python: uv installs the version in .python-version (3.14), the same as on a Mac and in CI.

ARG OLLAMA_VERSION=0.40.22
FROM ollama/ollama:${OLLAMA_VERSION} AS ollama
# The CUDA 13 libraries need a newer driver than the L4's; leaving them out saves about 3 GB.
RUN rm -rf /usr/lib/ollama/cuda_v13 /usr/lib/ollama/mlx_cuda_v13 /usr/lib/ollama/vulkan /usr/lib/ollama/include

FROM ubuntu:22.04 AS katago
ARG KATAGO_VERSION=v1.18.2
ARG KATAGO_ZIP=katago-v1.18.2-cuda12.1-cudnn8.9.7-linux-x64.zip
ARG KATAGO_ZIP_SHA256=16c69f42291fe8c6d196d722d92299a5b04de852611d6c022a0dd9e0e83b5688
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip squashfs-tools
WORKDIR /tmp/k
# The AppImage's squashfs starts where the ELF runner ends: section header offset + count x 64 bytes.
RUN curl -fsSL -o katago.zip "https://github.com/lightvector/KataGo/releases/download/${KATAGO_VERSION}/${KATAGO_ZIP}" \
    && echo "${KATAGO_ZIP_SHA256}  katago.zip" | sha256sum -c - \
    && unzip -q katago.zip katago analysis_example.cfg \
    && shoff=$(od -An -j40 -N8 -tu8 katago | tr -d ' ') && n=$(od -An -j60 -N2 -tu2 katago | tr -d ' ') \
    && unsquashfs -q -o $((shoff + n * 64)) -d app katago \
    && mkdir -p /opt/katago/bin && mv app/usr/bin/katago /opt/katago/bin/ && mv app/usr/lib analysis_example.cfg /opt/katago/

# Cloud Run's L4 driver is 535 (CUDA 12.2), so the CUDA runtime and KataGo's build stay at or below 12.2.
# The base image has only NVIDIA's apt repository; just the libraries KataGo links are installed below
# (NVRTC, cuDNN 8), not the whole CUDA runtime. cuBLAS comes from Ollama's copy (see katago.sh).
FROM nvidia/cuda:12.2.2-base-ubuntu22.04

ARG KATAGO_NET=kata1-b18c384nbt-s9996604416-d4316597426.bin.gz
ARG KATAGO_NET_SHA256=9d7a6afed8ff5b74894727e156f04f0cd36060a24824892008fbb6e0cba51f1d
ARG HUMAN_NET_SHA256=637746e44f0efe00ad1245a50aa9bbf0716efe364c43965ead97bd6835d84ab5
# The note writer, pulled into the image so a cold start doesn't download it. Empty: no model (CI's build check).
ARG LLM_MODEL=qwen3:14b

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
        cuda-nvrtc-12-2 libcudnn8=8.9.*+cuda12.2 \
    && rm -rf /var/lib/apt/lists/* /usr/lib/x86_64-linux-gnu/libcudnn_*train* /usr/local/cuda-12.2/targets/x86_64-linux/lib/*.a

# KataGo and its two networks (KataGo Neural Network License; see THIRD_PARTY_NOTICES.md), checked by hash.
# The release binary is an AppImage, which needs FUSE to run; it is unpacked in the katago stage instead.
COPY --from=katago /opt/katago /opt/katago
COPY katago.sh /opt/katago/katago
WORKDIR /opt/katago
RUN curl -fsSL -o "${KATAGO_NET}" "https://media.katagotraining.org/uploaded/networks/models/kata1/${KATAGO_NET}" \
    && echo "${KATAGO_NET_SHA256}  ${KATAGO_NET}" | sha256sum -c - \
    && curl -fsSL -o b18c384nbt-humanv0.bin.gz "https://github.com/lightvector/KataGo/releases/download/v1.15.0/b18c384nbt-humanv0.bin.gz" \
    && echo "${HUMAN_NET_SHA256}  b18c384nbt-humanv0.bin.gz" | sha256sum -c -

# Ollama and the note-writing model.
COPY --from=ollama /usr/bin/ollama /usr/bin/ollama
COPY --from=ollama /usr/lib/ollama /usr/lib/ollama
ENV OLLAMA_MODELS=/opt/ollama/models \
    OLLAMA_HOST=127.0.0.1:11434 \
    GOREPORT_LLM_MODEL=${LLM_MODEL}
RUN if [ -n "${LLM_MODEL}" ]; then \
        (ollama serve >/tmp/ollama.log 2>&1 &) \
        && for i in $(seq 1 30); do curl -sf http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done \
        && ollama pull "${LLM_MODEL}"; \
    fi

# Python and the locked packages, with uv.
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev
COPY goreport ./goreport
COPY app ./app
COPY docker-start.sh ./

ENV KATAGO_BINARY=/opt/katago/katago \
    KATAGO_CONFIG=/opt/katago/analysis_example.cfg \
    KATAGO_MODEL=/opt/katago/${KATAGO_NET} \
    KATAGO_HUMAN_MODEL=/opt/katago/b18c384nbt-humanv0.bin.gz \
    GOREPORT_DATA_DIR=/tmp/review \
    PORT=8080
EXPOSE 8080

# Starts Ollama, waits for it, then serves the API (Cloud Run sets $PORT).
CMD ["/app/docker-start.sh"]
