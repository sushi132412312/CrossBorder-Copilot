"""Small bilingual corpus, exact cosine search and a visible keyword fallback."""

from threading import Lock

from copilot import ROOT
from local_model import LOCAL


class Knowledge:
    def __init__(self, vectors=True):
        self.docs = []
        for section in (
            (ROOT / "data/knowledge.md").read_text(encoding="utf8").split("\n## ")[1:]
        ):
            header, content = section.strip().split("\n", 1)
            key, title, keywords = header.split(" | ")
            self.docs.append(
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
            self.vectors = self.embed(
                [d["title"] + " " + d["keywords"] + " " + d["text"] for d in self.docs]
            )
            self.engine = "MiniLM"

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
        sims = [0.0] * len(self.docs)
        if self.engine == "MiniLM":
            with self.lock:
                sims = self.vectors @ self.embed([query])[0]
        found = []
        for doc, sim in zip(self.docs, sims):
            hits = sum(word.lower() in query for word in doc["keywords"].split())
            if not hits and sim < 0.48:
                continue
            score = float(sim) + min(3, hits) * 0.21
            found.append({**doc, "score": round(score, 3)})
        return sorted(found, key=lambda d: -d["score"])[:3]
