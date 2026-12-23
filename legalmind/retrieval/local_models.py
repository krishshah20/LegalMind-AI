"""Embedding and reranking models. They run on the CPU through ONNX, without PyTorch."""

import os
import threading
from collections.abc import Sequence
from typing import Any

# The hub's newer transfer protocol can hang without an error. Plain HTTPS does not.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")


class FastEmbedder:
    """Loads on first use, because loading takes seconds and memory."""

    def __init__(self, model_name: str, cache_dir: str):
        self._name = model_name
        self._cache_dir = cache_dir
        self._model: Any = None
        self._lock = threading.Lock()

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                self._model = TextEmbedding(self._name, cache_dir=self._cache_dir)
        return [vector.tolist() for vector in self._model.embed(list(texts), batch_size=32)]


class CrossEncoderReranker:
    """Reads the question and a passage together, which is slower and more precise."""

    def __init__(self, model_name: str, cache_dir: str):
        self._name = model_name
        self._cache_dir = cache_dir
        self._model: Any = None
        self._lock = threading.Lock()

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        with self._lock:
            if self._model is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                self._model = TextCrossEncoder(self._name, cache_dir=self._cache_dir)
        return [float(score) for score in self._model.rerank(query, list(texts))]
