#!/bin/sh
# KataGo with the libraries its release bundles, and cuBLAS from Ollama's CUDA 12 folder, so the image carries one copy.
LD_LIBRARY_PATH="/opt/katago/lib:/usr/lib/ollama/cuda_v12${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" exec /opt/katago/bin/katago "$@"
