"""Download optional pinned CLIP assets for local inference only."""

from local_model import LOCAL, digest
import shutil
import urllib.request

BASE = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523/"
ROOT = LOCAL / "clip"
FILES = {
    "tokenizer.json": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
    "onnx/vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
    "onnx/text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
}


def path(name):
    return ROOT / name.split("/")[-1]


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    for name, checksum in FILES.items():
        dest = path(name)
        if dest.is_file() and digest(dest) == checksum:
            continue
        print("Downloading", name, flush=True)
        part = dest.with_suffix(".partial")
        with (
            urllib.request.urlopen(BASE + name, timeout=180) as src,
            part.open("wb") as out,
        ):
            shutil.copyfileobj(src, out, 1024**2)
        if digest(part) != checksum:
            raise SystemExit("Checksum mismatch for " + name)
        part.replace(dest)
    print("CLIP assets verified.")
