"""Small bilingual corpus, exact cosine search and a visible keyword fallback."""

import re
from threading import Lock

from copilot import ROOT
from local_model import LOCAL


def supplier_scope(query, docs):
    """Resolve structured requests before semantic ranking. Never use a different supplier."""
    skus = set(re.findall(r"[a-z]+-\d+", query))
    offers = [d for d in docs if d.get("kind") == "offers"]
    rest = re.sub(r"[a-z]+-\d+", " ", query)
    names = set()
    for name in sorted({d["supplier"].lower() for d in offers}, key=len, reverse=True):
        pattern = r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])"
        if re.search(pattern, rest):
            names.add(name)
            rest = re.sub(pattern, " ", rest)
    terms = set(re.findall(r"[a-z]+", rest)) - set(
        "what is the are an a and of for to from how much price costs cost quote quotation delivery lead time days moq sku supplier vendor factory pdf show find document check please unit usd per rug".split()
    )
    if (
        (skus or names)
        and terms
        or re.search(
            r"供应商|厂家|supplier\b|vendor\b|报价|交期|单价|price\b|quote\b", query
        )
        and not names
        and terms
    ):
        return []
    if (
        not names
        and skus
        and not re.search(r"报价|交期|厂家|供应商|quote|supplier|price|moq", query)
    ):
        if any(
            d.get("kind") == "notes"
            and any(re.search(r"\b" + w + r"\b", d["text"].lower()) for w in skus)
            for d in docs
        ):
            return None
    if skus or names:
        residue = re.sub(
            r"查文档|查资料|知识库|请|查询|查|这款|商品|导入|最新|历史|记录|采购|供应商|厂家|工厂|报价|单价|价格|成本|起订量|交期|生产|时间|天数|多少|什么时候|是|的|有|哪些|资料|文档|规格|尺寸|颜色|材质|有效期|编号",
            "",
            rest,
        )
        if re.search(r"[\u4e00-\u9fff]{2,}", residue):
            return []
    if not names and not skus:
        return None
    candidates = []
    seen = set()
    for d in sorted(offers, key=lambda d: d.get("status") != "approved"):
        pair = (d["supplier"].lower(), d["sku"].lower())
        if (
            (names and pair[0] not in names)
            or (skus and pair[1] not in skus)
            or pair in seen
        ):
            continue
        if d.get("status") in ("disabled", "expired"):
            continue
        seen.add(pair)
        candidates.append(d)
    if not names and not re.search(
        r"报价|厂家|供应商|交期|quote|supplier|lead time", query
    ):
        candidates = [
            d for d in docs if d.get("kind") == "products" and d["sku"].lower() in skus
        ] + candidates
    return [dict(d, score=1.0) for d in candidates[:3]]


class Knowledge:
    def __init__(self, vectors=True, imports=None):
        self.imports = imports
        self.handbook = []
        for section in (
            (ROOT / "data/knowledge.md").read_text(encoding="utf8").split("\n## ")[1:]
        ):
            header, content = section.strip().split("\n", 1)
            key, title, keywords = header.split(" | ")
            self.handbook.append(
                dict(
                    id=key,
                    title=title,
                    keywords=keywords,
                    text=content,
                    source=f"data/knowledge.md § {key}",
                )
            )
        self.engine = "keywords"
        self.lock = Lock()
        if vectors and all(
            (LOCAL / f).exists() for f in ("model_quantized.onnx", "tokenizer.json")
        ):
            import onnxruntime as ort
            from tokenizers import Tokenizer

            self.tokenizer = Tokenizer.from_file(str(LOCAL / "tokenizer.json"))
            self.tokenizer.enable_truncation(max_length=128)
            self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            self.model = ort.InferenceSession(
                str(LOCAL / "model_quantized.onnx"),
                opts,
                providers=["CPUExecutionProvider"],
            )
            self.vectors = {}
            self.index(self.handbook)
            self.engine = "MiniLM"

    @property
    def docs(self):
        return self.handbook + (self.imports() if self.imports else [])

    def index(self, docs):
        missing = [d for d in docs if d["id"] not in self.vectors]
        for start in range(0, len(missing), 16):
            batch = missing[start : start + 16]
            vectors = self.embed(
                [d["title"] + " " + d["keywords"] + " " + d["text"] for d in batch]
            )
            self.vectors.update((d["id"], v) for d, v in zip(batch, vectors))

    def embed(self, texts):
        import numpy as np

        batch = self.tokenizer.encode_batch(texts)
        ids = np.array([b.ids for b in batch], dtype=np.int64)
        mask = np.array([b.attention_mask for b in batch], dtype=np.int64)
        args = {
            "input_ids": ids,
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(ids),
        }
        output = self.model.run(
            None, {i.name: args[i.name] for i in self.model.get_inputs()}
        )[0]
        pooled = (output * mask[:, :, None]).sum(1) / mask.sum(1, keepdims=True)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)

    def search(self, query):
        query = query.lower()
        docs = self.docs
        scoped = supplier_scope(query, docs)
        if scoped is not None:
            return scoped
        docs = [d for d in docs if d.get("kind") != "offers"]
        skus = set(re.findall(r"[a-z]+-\d+", query))
        if skus:
            docs = [
                d
                for d in docs
                if d.get("imported")
                and any(
                    re.search(r"\b" + w + r"\b", (d["title"] + " " + d["text"]).lower())
                    for w in skus
                )
            ]
        sims = [0.0] * len(docs)
        if self.engine == "MiniLM":
            with self.lock:
                self.index(docs)
                vector = self.embed([query])[0]
                sims = [self.vectors[d["id"]] @ vector for d in docs]
        found = []
        words = set(re.findall(r"[a-z]+-\d+|[a-z]{3,}|[\u4e00-\u9fff]{2,}", query))
        for doc, sim in zip(docs, sims):
            hits = sum(word.lower() in query for word in doc["keywords"].split())
            if doc.get("imported"):
                haystack = (doc["title"] + " " + doc["text"]).lower()
                hits = sum(
                    w in haystack
                    for w in words
                    if w not in {"the", "for", "what", "and"}
                )
                if not hits and (sim < 0.68 or doc["kind"] != "notes"):
                    continue
            if not hits and sim < 0.48:
                continue
            score = float(sim) + min(3, hits) * 0.21
            found.append({**doc, "score": round(score, 3)})
        return sorted(found, key=lambda d: -d["score"])[:3]
