#!/usr/bin/env bash
# Optional local inference on the agent only. The SHA is from the pinned model's LFS metadata.
set -euo pipefail
cd /home/sprite/whodunit
uv pip install --only-binary=:all: --python .venv/bin/python llama-cpp-python==0.3.38 --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
curl -fsSL --max-time 180 --retry 2 https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/23749fefcc72300e3a2ad315e1317431b06b590a/Qwen3-0.6B-Q8_0.gguf -o qwen.part
echo "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031  qwen.part" | sha256sum -c -
mv qwen.part qwen.gguf
