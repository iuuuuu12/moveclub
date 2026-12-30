#!/bin/sh
# Local Docker development only. No user images or cloud credentials are used.
set -eu
cd "$(dirname "$0")/.."
dir="$PWD/server/data/meal-model"
mkdir -p "$dir"
fetch_model() {
  file="$dir/${1##*/}"
  if ! test -f "$file" || ! printf '%s  %s\n' "$2" "$file" | shasum -a 256 -c - >/dev/null; then
    curl -fsSL --retry 2 "https://modelscope.cn/models/Xenova/clip-vit-base-patch32/resolve/master/$1" -o "$file.part"
    printf '%s  %s\n' "$2" "$file.part" | shasum -a 256 -c -
    mv "$file.part" "$file"
  fi
}
fetch_model onnx/vision_model_quantized.onnx 583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299
fetch_model onnx/text_model_quantized.onnx 73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a
fetch_model tokenizer.json f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd
docker run --rm -v "$PWD/server:/s:ro" -v "$dir:/s/data/meal-model" python:3.12-slim sh -ec '
  python -m pip install --no-cache-dir --upgrade -t /s/data/meal-model/runtime onnxruntime==1.22.1 pillow==12.2.0 numpy==2.2.6 tokenizers==0.21.4
  python /s/meal_vision.py
'
