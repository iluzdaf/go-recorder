# Third-party notices

## Kifu-Sensei

Files in `goreport/kifusensei/` and `tests/kifusensei/` are ported from https://github.com/YianXie/Kifu-Sensei (commit 8e4c662).

```
MIT License

Copyright (c) 2026 Yian Xie

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## KataGo neural networks

The review service downloads and runs KataGo's neural network files at build time (they are not stored in this
repository): the main `kata1` network and the "KataGo Human SL Network" (`b18c384nbt-humanv0`). Both are covered by
the KataGo Neural Network License, https://katagotraining.org/network_license/.

```
KataGo Neural Network License

Copyright 2026 David J Wu ("lightvector").

Permission is hereby granted, free of charge, to any person obtaining a copy of the neural net files or training weight files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## Included in the container image

The image (`Dockerfile`) downloads these at build time; none are stored in this repository.

- KataGo engine (MIT), https://github.com/lightvector/KataGo: the CUDA build from its releases.
- Ollama (MIT), https://github.com/ollama/ollama: copied from the `ollama/ollama` image, with the licences it ships in
  `/usr/lib/ollama`.
- Qwen3 14B (Apache 2.0), https://huggingface.co/Qwen/Qwen3-14B: the model that writes the notes, pulled with Ollama.
- NVIDIA CUDA and cuDNN runtime, from the `nvidia/cuda` base image, under the NVIDIA licences shipped in that image.
