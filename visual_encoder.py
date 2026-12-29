"""Optional offline CLIP, with bounded caches for catalog assets only."""

from functools import lru_cache
from threading import Lock
import numpy as np
from PIL import Image
from install_vision import FILES, path
from local_model import digest

LOCK = Lock()


@lru_cache(maxsize=1)
def available():
    return all(path(k).is_file() and digest(path(k)) == v for k, v in FILES.items())


def unit(vector):
    return vector / max(np.linalg.norm(vector), 1e-9)


class Clip:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.image_net, self.text_net = [
            ort.InferenceSession(
                str(path("onnx/" + kind + "_model_quantized.onnx")),
                opts,
                providers=["CPUExecutionProvider"],
            )
            for kind in ("vision", "text")
        ]
        self.tokenizer = Tokenizer.from_file(str(path("tokenizer.json")))
        self.tokenizer.enable_truncation(max_length=77)

    def photo(self, im):
        # Keep the vertical border of a rug in the square input.
        im = im.resize((224, 224), Image.Resampling.BICUBIC)
        px = np.asarray(im, dtype=np.float32) / 255
        px = (px - [0.48145466, 0.4578275, 0.40821073]) / [
            0.26862954,
            0.26130258,
            0.27577711,
        ]
        return unit(
            self.image_net.run(
                None, {"pixel_values": px.transpose(2, 0, 1)[None].astype("float32")}
            )[0][0]
        )

    @lru_cache(maxsize=256)
    def catalog(self, blob):
        from vision import image

        return self.photo(subject(image(blob))[0])

    def prompt(self, text):
        ids = np.array([self.tokenizer.encode(text).ids], np.int64)
        return unit(self.text_net.run(None, {"input_ids": ids})[0][0])

    @lru_cache(maxsize=1)
    def categories(self):
        return np.stack(
            [
                self.prompt(phrase)
                for phrase in (
                    "a photograph of a patterned area rug",
                    "a decorative carpet with woven texture",
                    "a close up photo of patterned textile fabric",
                    "a screenshot of a website with text",
                    "a scanned document with text and numbers",
                    "a photo of food",
                    "a portrait of a person",
                    "a photo of a car",
                )
            ]
        )


@lru_cache(maxsize=1)
def model():
    return Clip()


def subject(im):
    """Trim near-uniform external margins only when a substantial interior remains."""
    rgb = np.asarray(im)
    corners = rgb[[0, 0, -1, -1], [0, -1, 0, -1]].astype("int16")
    if np.ptp(corners, axis=0).max() > 16:
        return im, False
    bg = np.median(corners, axis=0).astype("int16")
    mask = np.max(np.abs(rgb.astype("int16") - bg), axis=2) > 25
    ys = np.flatnonzero(mask.mean(axis=1) > 0.06)
    xs = np.flatnonzero(mask.mean(axis=0) > 0.06)
    if len(ys) < im.height * 0.25 or len(xs) < im.width * 0.25:
        return im, False
    box = (int(xs[0]), int(ys[0]), int(xs[-1] + 1), int(ys[-1] + 1))
    if (box[2] - box[0]) * (box[3] - box[1]) > 0.965 * im.width * im.height:
        return im, False
    return im.crop(box), True


WORDS = {
    "简约": "minimalist",
    "现代": "modern",
    "北欧": "Scandinavian",
    "复古": "vintage",
    "波西米亚": "bohemian",
    "几何": "geometric",
    "抽象": "abstract",
    "暖色": "warm tones",
    "冷色": "cool tones",
    "菱格": "diamond pattern",
    "拱门": "arch pattern",
    "花砖": "floral tiles",
    "条纹": "striped",
    "山形": "chevron",
    "棋盘": "checkerboard",
    "波纹": "wavy",
    "徽章": "medallion",
    "格纹": "plaid",
    "圆环": "circles",
    "米色": "beige",
    "蓝色": "blue",
    "灰色": "gray",
    "客厅": "living room",
    "卧室": "bedroom",
}


def description(text):
    import re

    words = [v for k, v in WORDS.items() if k in text]
    words += re.findall(r"\b[a-z]{3,}\b", text.lower())
    return "a photo of a " + " ".join(words) + " area rug" if words else ""
