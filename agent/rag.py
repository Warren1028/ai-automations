"""Tiny retrieval layer: chunk markdown docs and rank chunks with TF-IDF cosine.

Pure standard library on purpose, so the demo runs anywhere. In production you would swap
`Index.search` for a vector database (pgvector, Pinecone, Qdrant) behind the same interface.
"""
import math
import re
from collections import Counter
from pathlib import Path

_WORD = re.compile(r"[a-z0-9]+")


def tokenize(text):
    return _WORD.findall(text.lower())


def chunk(text, max_words=120):
    """Split on blank lines, then pack paragraphs into chunks of at most max_words."""
    chunks, cur, n = [], [], 0
    for para in re.split(r"\n\s*\n", text.strip()):
        w = len(para.split())
        if cur and n + w > max_words:
            chunks.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(para)
        n += w
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


class Index:
    def __init__(self):
        self.items = []  # (source, text, Counter)
        self.df = Counter()

    def add(self, source, text):
        for c in chunk(text):
            tf = Counter(tokenize(c))
            self.items.append((source, c, tf))
            self.df.update(tf.keys())

    @classmethod
    def from_dir(cls, path):
        idx = cls()
        for p in sorted(Path(path).glob("*.md")):
            idx.add(p.name, p.read_text(encoding="utf-8"))
        return idx

    def _vec(self, tf):
        n = max(len(self.items), 1)
        return {t: c * (math.log((1 + n) / (1 + self.df.get(t, 0))) + 1) for t, c in tf.items()}

    def search(self, query, k=3):
        q = self._vec(Counter(tokenize(query)))
        qn = math.sqrt(sum(v * v for v in q.values())) or 1.0
        scored = []
        for source, text, tf in self.items:
            d = self._vec(tf)
            dn = math.sqrt(sum(v * v for v in d.values())) or 1.0
            dot = sum(q[t] * d.get(t, 0.0) for t in q)
            score = dot / (qn * dn)
            if score > 0:
                scored.append({"source": source, "score": round(score, 4), "text": text})
        scored.sort(key=lambda r: r["score"], reverse=True)
        return scored[:k]
