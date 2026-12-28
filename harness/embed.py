"""用 numpy 直接运行本机缓存的 bge-m3 句向量模型（XLM-RoBERTa，CLS 池化），不需要 torch。
它是旧方案 Sentence-BERT 思路的替代品：原项目实际用的模型没有找到。"""
import glob, os, re
import numpy as np
from safetensors import safe_open
from tokenizers import Tokenizer

HUB = os.path.expanduser("~/.cache/huggingface/hub/models--BAAI--bge-m3/snapshots/")


def _erf(x):  # Abramowitz-Stegun 7.1.26，误差小于 1.5e-7
    t = 1 / (1 + 0.3275911 * np.abs(x))
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(-x * x)
    return np.sign(x) * y


class Embedder:
    def __init__(self):
        self.tok = Tokenizer.from_file(glob.glob(HUB + "*/tokenizer.json")[0])
        self.w = safe_open(glob.glob(HUB + "*/model.safetensors")[0], "np")
        self.words = self.w.get_slice("embeddings.word_embeddings.weight")
        g = self.w.get_tensor
        self.pos, self.typ = g("embeddings.position_embeddings.weight"), g("embeddings.token_type_embeddings.weight")[0]
        self.ln = g("embeddings.LayerNorm.weight"), g("embeddings.LayerNorm.bias")
        self.layers = []
        for i in range(24):
            p = f"encoder.layer.{i}."
            self.layers.append({n: (g(p + n + ".weight"), g(p + n + ".bias")) for n in (
                "attention.self.query", "attention.self.key", "attention.self.value", "attention.output.dense",
                "attention.output.LayerNorm", "intermediate.dense", "output.dense", "output.LayerNorm")})
        self.cache = {}

    @staticmethod
    def _norm(x, ln):
        m = x.mean(-1, keepdims=True)
        return (x - m) / np.sqrt(((x - m) ** 2).mean(-1, keepdims=True) + 1e-5) * ln[0] + ln[1]

    def __call__(self, text):
        if text in self.cache:
            return self.cache[text]
        ids = self.tok.encode(text).ids
        n = len(ids)
        x = np.stack([self.words[i:i + 1][0] for i in ids]) + self.pos[2:2 + n] + self.typ
        x = self._norm(x, self.ln)
        lin = lambda x, wb: x @ wb[0].T + wb[1]
        for L in self.layers:
            q, k, v = (lin(x, L["attention.self." + s]).reshape(n, 16, 64).transpose(1, 0, 2) for s in ("query", "key", "value"))
            a = q @ k.transpose(0, 2, 1) / 8.0
            a = np.exp(a - a.max(-1, keepdims=True))
            h = (a / a.sum(-1, keepdims=True) @ v).transpose(1, 0, 2).reshape(n, 1024)
            x = self._norm(x + lin(h, L["attention.output.dense"]), L["attention.output.LayerNorm"])
            h = lin(x, L["intermediate.dense"])
            h = h * 0.5 * (1 + _erf(h / np.sqrt(2)))
            x = self._norm(x + lin(h, L["output.dense"]), L["output.LayerNorm"])
        v = x[0] / np.linalg.norm(x[0])
        self.cache[text] = v
        return v


def windows(text):
    """整句、逗号短句以及相邻短句的组合，给相似度方案最有利的对齐方式。"""
    c = [s for s in re.split(r"[，。；！？、]", text) if s.strip()]
    return ["，".join(c[i:j]) for i in range(len(c)) for j in range(i + 1, min(len(c), i + 4) + 1)]


def point_scores(emb, case):
    return [round(max(float(emb(p["ref"]) @ emb(w)) for w in windows(case["retell"])), 4) for p in case["points"]]
