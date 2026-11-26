"""Model registry: the contract behind GET /api/v1/models.

Every model that can touch a run is listed here with version, task, licence, cost and *measured* latency.
Latencies are recorded live by `timed()` around every call, so p95 is what actually happened on this machine.
"""
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from .config import ANTHROPIC_API_KEY, LLM_JUDGE_MODEL, ROOT

_lat = {}
_lock = threading.Lock()


def record(model_id, ms):
    with _lock:
        lst = _lat.setdefault(model_id, [])
        lst.append(ms)
        if len(lst) > 5000:
            del lst[: len(lst) - 5000]


@contextmanager
def timed(model_id):
    t0 = time.perf_counter()
    try:
        yield
    finally:
        record(model_id, (time.perf_counter() - t0) * 1000)


def _stats(mid):
    with _lock:
        v = list(_lat.get(mid, []))
    if not v:
        return {"calls": 0, "p50_latency_ms": None, "p95_latency_ms": None}
    return {"calls": len(v), "p50_latency_ms": round(float(np.percentile(v, 50)), 3),
            "p95_latency_ms": round(float(np.percentile(v, 95)), 3)}


def _llm_available():
    if not ANTHROPIC_API_KEY:
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


MODELS = [
    {"id": "layout-parser-pymupdf", "task": "document_parsing", "version": "pymupdf-1.x", "licence": "AGPL-3.0",
     "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "layout-parser-pymupdf.md"},
    {"id": "rapidocr-onnx-ppocrv4", "task": "ocr", "version": "PP-OCRv4 (rapidocr 1.3)", "licence": "Apache-2.0",
     "runtime": "local/onnx", "cost_per_1k_calls_usd": 0.0, "card": "rapidocr-onnx-ppocrv4.md"},
    {"id": "skill-ner-ontology-v1", "task": "ner_skill_normalisation", "version": "1.0", "licence": "MIT (project)",
     "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "skill-ner-ontology-v1.md"},
    {"id": "bm25-okapi", "task": "lexical_retrieval", "version": "k1=1.5,b=0.75", "licence": "MIT (project)",
     "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "bm25-okapi.md"},
    {"id": "lsa-tfidf-svd-local", "task": "embedding", "version": "1.0", "dimensions": 192, "licence": "MIT (project)",
     "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "lsa-tfidf-svd-local.md",
     "upgrade_path": "bge-m3 via ATS_DENSE_MODEL when sentence-transformers is installed"},
    {"id": "rrf-fusion", "task": "rank_fusion", "version": "k=60", "licence": "MIT (project)", "runtime": "local",
     "cost_per_1k_calls_usd": 0.0, "card": "rrf-fusion.md"},
    {"id": "evidence-cross-scorer-v1", "task": "reranker", "version": "1.0", "licence": "MIT (project)",
     "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "evidence-cross-scorer-v1.md"},
    {"id": "platt-calibrator-v1", "task": "score_calibration", "version": "1.0", "licence": "MIT (project)",
     "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "platt-calibrator-v1.md"},
    {"id": LLM_JUDGE_MODEL, "task": "rubric_judge", "version": "2026", "licence": "Anthropic commercial terms",
     "runtime": "hosted", "cost_per_1k_tokens_usd": {"input": 0.0001, "output": 0.0005},
     "fallback": "rubric-judge-local-v1", "card": "llm-rubric-judge.md", "optional": True},
    {"id": "rubric-judge-local-v1", "task": "rubric_judge", "version": "1.0", "licence": "MIT (project)",
     "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "rubric-judge-local-v1.md"},
    {"id": "compliance-rules-v1", "task": "pii_sensitive_injection_detection", "version": "1.0",
     "licence": "MIT (project)", "runtime": "local", "cost_per_1k_calls_usd": 0.0, "card": "compliance-rules-v1.md"},
]


def list_models():
    out = []
    for m in MODELS:
        d = dict(m)
        d.update(_stats(m["id"]))
        if m["id"] == LLM_JUDGE_MODEL:
            d["available"] = _llm_available()
        else:
            d["available"] = True
        d["owner"] = "Agentic ATS team"
        out.append(d)
    return out


def get_card(model_id):
    m = next((m for m in MODELS if m["id"] == model_id), None)
    if not m:
        return None
    p = Path(ROOT) / "docs" / "model_cards" / m["card"]
    return {"model": m, "card_markdown": p.read_text(encoding="utf-8") if p.exists() else ""}
