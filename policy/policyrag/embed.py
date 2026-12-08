"""The local embedding model: BAAI/bge-small-en-v1.5 through fastembed (ONNX Runtime on CPU, no PyTorch).

The model lives in policy/models/ (gitignored, about 65 MB). fetch_model.py downloads it once per
machine; after that, load() reads it from disk with network access switched off, so the service
never reaches the internet at query time. If the model or fastembed is missing, load() returns
None and the index runs BM25-only.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

import numpy as np

log = logging.getLogger(__name__)

POLICY_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = Path(os.environ.get("POLICY_MODELS") or POLICY_DIR / "models")
MODEL_NAME = os.environ.get("POLICY_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
# bge models expect this prefix on short queries (not on the passages)
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder:
    def __init__(self, model, model_name: str, query_prefix: str = QUERY_PREFIX):
        self.model, self.model_name, self.query_prefix = model, model_name, query_prefix

    def embed_docs(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        return _unit(np.array(list(self.model.embed(texts, batch_size=batch_size)), dtype=np.float32))

    def embed_query(self, text: str) -> np.ndarray:
        return _unit(np.array(list(self.model.embed([self.query_prefix + text])), dtype=np.float32))[0]


def _unit(m: np.ndarray) -> np.ndarray:
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)


def _open(model_name: str, models_dir: Path, offline: bool):
    from fastembed import TextEmbedding
    if offline:
        os.environ["HF_HUB_OFFLINE"] = "1"      # belt and braces: no hub calls from this process
    return TextEmbedding(model_name, cache_dir=str(models_dir), local_files_only=offline)


def load(model_name: str = MODEL_NAME, models_dir: Path = MODELS_DIR) -> tuple[Optional[Embedder], str]:
    """(embedder, "") when the model is on disk, else (None, why)."""
    try:
        import fastembed  # noqa: F401
    except ImportError:
        return None, "fastembed is not installed"
    if not models_dir.is_dir() or not any(models_dir.iterdir()):
        return None, f"no model in {models_dir} (run fetch_model.py)"
    try:
        return Embedder(_open(model_name, models_dir, offline=True), model_name), ""
    except Exception as e:  # noqa: BLE001 - any load failure means BM25-only, never a crash
        log.warning("Embedding model %s not loaded from %s: %s", model_name, models_dir, e)
        return None, f"model {model_name} not found in {models_dir} (run fetch_model.py)"


def fetch(model_name: str = MODEL_NAME, models_dir: Path = MODELS_DIR) -> Embedder:
    """Download the model into models_dir (needs network once), then check it loads offline."""
    models_dir.mkdir(parents=True, exist_ok=True)
    _open(model_name, models_dir, offline=False)
    emb, why = load(model_name, models_dir)
    if emb is None:
        raise RuntimeError(f"Downloaded {model_name}, but it doesn't load offline: {why}")
    return emb
