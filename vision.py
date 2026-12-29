"""Offline rug swatches, visual nearest neighbours and local OCR. No file paths from clients."""

import base64
from functools import lru_cache
from io import BytesIO
from threading import Lock

import numpy as np
from PIL import Image, ImageOps

import storage
import visual_encoder as ve
from copilot import parse_rules

PALETTES = {
    "beige": [(217, 190, 152), (114, 68, 47), (244, 231, 200), (178, 104, 60)],
    "blue": [(88, 130, 153), (26, 55, 83), (223, 221, 196), (178, 118, 77)],
    "grey": [(156, 161, 161), (49, 65, 69), (233, 229, 213), (120, 103, 86)],
}
STYLE = ["菱格", "拱门", "花砖", "条纹", "山形", "棋盘", "波纹", "徽章", "格纹", "圆环"]
LOCK = Lock()


def decode(body):
    try:
        blob = base64.b64decode(body.get("content", ""), validate=True)
    except (ValueError, TypeError):
        raise ValueError("无法解码上传图片。") from None
    if not 0 < len(blob) <= 3 * 1024**2:
        raise ValueError("请上传 3 MB 以内的图片。")
    return blob


def image(blob):
    try:
        with Image.open(BytesIO(blob), formats=["JPEG", "PNG", "WEBP"]) as im:
            if (
                im.width * im.height > 12000000
                or min(im.size) < 24
                or max(im.size) > 12000
                or getattr(im, "n_frames", 1) != 1
            ):
                raise ValueError()
            return ImageOps.exif_transpose(im).convert("RGB")
    except (ValueError, OSError, Image.DecompressionBombError, OverflowError):
        raise ValueError("需要可读的 JPG、PNG 或 WebP 静图，限 1200 万像素。") from None


def jpeg(im):
    buf = BytesIO()
    im.save(buf, format="JPEG", quality=91)
    return buf.getvalue()


@lru_cache(maxsize=128)
def swatch(sku, color):
    """Procedural demonstration weaves. No actual factory design is implied."""
    seed = sum((i + 1) * ord(c) for i, c in enumerate(sku))
    n = int(sku.split("-")[-1])
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[-1:1:432j, -1:1:300j].astype(np.float32)
    u = x * (1.1 + (n % 4) * 0.26)
    v = y * (1.7 + (n % 3) * 0.45)
    a, b = abs((u + 0.5) % 1 - 0.5), abs((v + 0.5) % 1 - 0.5)
    radius = np.hypot(a, b)
    d = np.maximum(abs(x), abs(y))
    wave = np.sin(x * 8 + y * 3)
    z = [
        (a + b) * 3,
        np.hypot(a, np.minimum(v % 1 - 0.5, 0)) * 5,
        radius * 5 + 0.24 * np.cos(8 * np.arctan2(a, b)),
        v * 3,
        (v + a * 0.83) * 2,
        (np.floor(u * 3) + np.floor(v * 3)) * 0.5,
        (v + 0.17 * wave) * 3,
        np.hypot(x, y) * 4 + 0.19 * np.cos(12 * np.arctan2(x, y)),
        np.minimum(a, b) * 4,
        np.hypot(u - 0.5, v + 0.5) * 2.3,
    ][(n - 1) % 10] % 1
    palette = np.array(PALETTES[color], np.float32)
    indices = np.select(
        [z < 0.11, z < 0.21, z < 0.31, z < 0.37, z < 0.51], [1, 2, 0, 3, 2], default=0
    )
    border = np.select(
        [d > 0.99, d > 0.976, d > 0.957, d > 0.94, d > 0.89, d > 0.88],
        [1, 0, 2, 1, np.where(((a + b) * 12) % 1 < 0.45, 2, 3), 1],
        default=0,
    )
    rgb = palette[np.where(d > 0.86, border, indices)]
    pile = (
        rng.normal(0, 9, d.shape)
        + rng.normal(0, 4, (432, 1))
        + rng.normal(0, 4, (1, 300))
        + 6 * np.sin(x * 290)
    )
    return jpeg(
        Image.fromarray(np.clip(rgb + pile[:, :, None], 0, 255).astype(np.uint8))
    )


def gallery():
    with storage.connect() as db:
        custom = {
            r[0]: r[1] for r in db.execute("SELECT sku,image FROM product_images")
        }
    return [
        (p, custom.get(p["sku"]) or swatch(p["sku"], p["color"]), p["sku"] in custom)
        for p in storage.catalog()
    ]


def bind(body):
    with storage.connect() as db:
        p = storage.product(db, body.get("sku"))
        if body.get("restore") is True:
            db.execute("DELETE FROM product_images WHERE sku=?", (p["sku"],))
        else:
            im = image(decode(body))
            im.thumbnail((800, 800))
            db.execute(
                "INSERT OR REPLACE INTO product_images VALUES (?,?)",
                (p["sku"], jpeg(im)),
            )
    return dict(sku=p["sku"])


def photo(sku):
    with storage.connect() as db:
        p = storage.product(db, sku)
        row = db.execute(
            "SELECT image FROM product_images WHERE sku=?", (sku,)
        ).fetchone()
        return row[0] if row else swatch(sku, p["color"])


def descriptor(im):
    import cv2

    if im.width > im.height:
        im = im.transpose(Image.Transpose.ROTATE_90)
    rgb = np.asarray(im.resize((96, 128), Image.Resampling.LANCZOS))
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    # Coarse composition, luminance gradients and global chromatic distribution.
    tiny = cv2.resize(lab, (12, 16), interpolation=cv2.INTER_AREA)
    gray = lab[:, :, 0]
    gx, gy = np.gradient(gray)
    mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
    hist = np.histogram(ang % 180, bins=12, range=(0, 180), weights=mag)[0]
    return lab.mean(axis=(0, 1)), tiny, hist / (hist.sum() + 0.0001)


@lru_cache(maxsize=96)
def indexed(blob):
    return descriptor(ve.subject(image(blob))[0])


def feature_scores(probe, ref):
    mean, tiny, hist = ref
    color = np.linalg.norm((mean - probe[0]) * [0.65, 1.8, 1.8])
    layout = min(np.mean(abs(t - probe[1])) for t in (tiny, tiny[::-1, ::-1]))
    orientation = np.linalg.norm(hist - probe[2])
    return (
        np.exp(
            -np.array(
                [
                    color / 48 + layout / 42 + orientation,
                    color / 48,
                    layout / 42 + orientation,
                ]
            )
        )
        * 100
    )


def search(body):
    query = str(body.get("query") or "").strip()
    if len(query) > 120:
        raise ValueError("请使用简短的检索条件。")
    spec = parse_rules(query)
    motifs = [i for i, s in enumerate(STYLE) if s in query]
    if len(motifs) > 1 or "quantity" in spec:
        raise ValueError("请仅指定一种模拟纹样，购买数量请在采购询价时填写。")
    mode = body.get("method", "hybrid")
    if mode not in ("hybrid", "clip", "opencv"):
        raise ValueError("请选择有效检索方式。")
    raw = [body[k] for k in ("content", "content2", "content3") if body.get(k)]
    filtered = list(spec) + (["style"] if motifs else [])
    prompt = ve.description(query)
    semantic = bool(
        prompt
        and not motifs
        and (
            not spec
            or any(w in query for w in list(ve.WORDS)[:10])
            or any(
                w in query.lower().split()
                for w in (
                    "modern",
                    "minimalist",
                    "geometric",
                    "abstract",
                    "vintage",
                    "wavy",
                    "striped",
                    "floral",
                    "bohemian",
                    "scandinavian",
                )
            )
        )
    )
    result = dict(
        matches=[],
        filtered=filtered,
        visual=bool(raw),
        crops=0,
        references=len(raw),
        engine="OpenCV",
        reason="",
    )
    if query and not filtered and not semantic:
        raise ValueError("请按规格、风格或模拟纹样筛选。")
    probes = []
    for data in raw:
        im = image(decode(dict(content=data)))
        if mode != "opencv":
            im, cropped = ve.subject(im)
            result["crops"] += int(cropped)
        probe = descriptor(im)
        if np.std(probe[1], axis=(0, 1)).max() < 2 or not probe[2].any():
            return dict(result, reason="参考图过于单一，请更换清晰的商品正面图。")
        probes.append((im, probe))

    def rank(net):
        vectors = []
        if net:
            result["engine"] = "CLIP" if mode == "clip" else "CLIP + OpenCV"
            for im, _ in probes:
                vector = net.photo(im)
                labels = net.categories() @ vector
                if mode == "hybrid" and max(labels[3:]) - max(labels[:3]) > 0.03:
                    return dict(
                        result, reason="参考图更像文档或非纺织品，请上传地毯主体图。"
                    )
                vectors.append(vector)
        if semantic and not net and not filtered and not probes:
            raise ValueError(
                "自由文本检索需要本地 CLIP 模型，可使用规格、纹样或上传图片。"
            )
        desc = net.prompt(prompt) if net and prompt else None
        if desc is not None and semantic:
            result["filtered"] = filtered + ["semantic"]
        elif semantic and not net:
            result["notice"] = "未启用 CLIP，本次仅按图片特征和目录条件检索。"
        choices = []
        for p, blob, custom in gallery():
            style = None if custom else (int(p["sku"].split("-")[-1]) - 1) % 10
            if motifs and style != motifs[0]:
                continue
            if any(p[k] != v for k, v in spec.items()):
                continue
            score = None
            parts = {}
            if probes:
                visual, color, texture = np.mean(
                    [feature_scores(q, indexed(blob)) for _, q in probes], axis=0
                )
                parts = dict(
                    color=round(float(color), 1), texture=round(float(texture), 1)
                )
                score = visual
                if net:
                    similarity = float(
                        np.mean([net.catalog(blob) @ v for v in vectors])
                    )
                    clip = 100 * np.clip((similarity - 0.48) / 0.52, 0, 1)
                    parts["clip"] = round(float(clip), 1)
                    score = clip if mode == "clip" else 0.52 * visual + 0.48 * clip
                    if mode == "hybrid" and visual < 12 and clip < 55:
                        continue
            if desc is not None and semantic:
                alignment = float(net.catalog(blob) @ desc)
                parts["text"] = round(alignment, 3)
                text_score = 100 * np.clip((alignment - 0.12) / 0.24, 0, 1)
                score = (
                    text_score if score is None else 0.72 * score + 0.28 * text_score
                )
            if score is not None:
                if probes and score < 30:
                    continue
                score = round(float(score), 1)
            choices.append(
                dict(
                    sku=p["sku"],
                    style="本机图片" if custom else STYLE[style],
                    score=score,
                    parts=parts,
                )
            )
        if probes or (net and semantic):
            choices.sort(key=lambda r: -r["score"])
            choices = choices[:5]
        result["matches"] = choices
        if not choices:
            result["reason"] = "未找到合适商品，请检查筛选条件或更换参考图。"
        return result

    if (probes or semantic) and mode != "opencv" and ve.available():
        with ve.LOCK:
            try:
                return rank(ve.model())
            except (RuntimeError, OSError, ImportError):
                result["notice"] = "视觉模型不可用，已切换基础检索。"
                result["engine"] = "OpenCV"
    elif mode == "clip":
        raise ValueError("请先运行 install_vision.py 安装 CLIP。")
    return rank(None)


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def recognize(im, *, review=False):
    im.thumbnail((1800, 1800))
    if min(im.size) < 480 and max(im.size) < 900:
        im = im.resize((im.width * 2, im.height * 2))
    with LOCK:
        result, _ = engine()(np.asarray(im)[:, :, ::-1].copy())
    if not result:
        return ("", []) if review else ""
    uncertain = [s for _, s, score in result if score < 0.9]
    rows = []
    for box, text, score in sorted(result, key=lambda r: np.mean(np.array(r[0])[:, 1])):
        y = np.mean(np.array(box)[:, 1])
        h = max(p[1] for p in box) - min(p[1] for p in box)
        if not rows or abs(rows[-1][0] - y) > 0.48 * h:
            rows.append((y, []))
        rows[-1][1].append((box[0][0], text.strip()))
    text = "\n".join(" ".join(s for _, s in sorted(row)) for _, row in rows)
    return (text, uncertain) if review else text


def scan(blob, index, *, review=False):
    import pypdfium2 as pdfium

    with LOCK:
        with pdfium.PdfDocument(blob) as pdf:
            page = pdf[index]
            w, h = page.get_size()
            if not 1 <= min(w, h) <= max(w, h) <= 12000:
                raise ValueError("扫描页尺寸无效。")
            bitmap = page.render(scale=min(3, 1800 / max(w, h)))
            im = bitmap.to_pil().convert("RGB")
            bitmap.close()
            page.close()
    return recognize(im, review=review)


def screenshot(body):
    text, uncertain = recognize(image(decode(body)), review=True)
    if not text or len(text) > 4000:
        raise ValueError("未识别到清晰的询盘文字或内容超过 4000 字，请裁剪后重试。")
    return dict(text=text, uncertain=uncertain)
