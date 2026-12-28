"""Install just the multilingual vector index dependencies, independently of Qwen."""

import shutil
import urllib.request

from local_model import LOCAL, digest

BASE = (
    "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/"
    "resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900/"
)
FILES = {
    "onnx/model_quantized.onnx": "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc",
    "tokenizer.json": "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
}

if __name__ == "__main__":
    LOCAL.mkdir(exist_ok=True)
    for filename, expected in FILES.items():
        dest = LOCAL / filename.split("/")[-1]
        if dest.exists() and digest(dest) == expected:
            continue
        part = dest.with_suffix(".partial")
        print("Downloading", filename, flush=True)
        with (
            urllib.request.urlopen(BASE + filename, timeout=180) as response,
            part.open("wb") as output,
        ):
            shutil.copyfileobj(response, output, 1024 * 1024)
        if digest(part) != expected:
            raise SystemExit("Checksum mismatch: " + filename)
        part.replace(dest)
    print("Search files verified.")
