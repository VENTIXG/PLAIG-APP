"""Loading and applying an ``aidetect-linear-1`` model artefact (pure Python).

An artefact is a gzip-compressed JSON document produced by ``ml/pipeline/train.py``:

* the feature and window configurations it was trained with (applied identically here);
* a hashed linear model (bias + float32 weights, base64);
* Platt calibration parameters fitted on the VALIDATION split (never on test data);
* the operating thresholds derived from validation data under the pre-registered rule
  (ml/evaluation/criteria-aidetect-1.json).

The artefact's sha256 must match the value recorded in ``model_registry_entries``; a mismatch is
refused. Whether a model may be USED is decided by the registry status and the evaluation evidence,
not by this module.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import math
import threading
from array import array
from dataclasses import dataclass
from pathlib import Path

from .features import FeatureConfig, extract
from .windows import WindowConfig

ARTIFACT_FORMAT = "aidetect-linear-1"


class ModelLoadError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Thresholds:
    ai: float
    low: float


@dataclass
class LinearModel:
    name: str
    version: str
    languages: tuple[str, ...]
    features: FeatureConfig
    windows: WindowConfig
    bias: float
    weights: array  # float32, length features.dim
    platt_a: float
    platt_b: float
    thresholds: Thresholds
    sha256: str
    metadata: dict

    def raw_score(self, vec: dict[int, float]) -> float:
        w = self.weights
        return self.bias + sum(w[k] * v for k, v in vec.items())

    def calibrated(self, raw: float) -> float:
        z = self.platt_a * raw + self.platt_b
        if z >= 0:
            return 1.0 / (1.0 + math.exp(-z))
        e = math.exp(z)
        return e / (1.0 + e)

    def predict_text(self, text: str) -> tuple[float, float]:
        """(raw decision score, calibrated probability of the AI-generated training class)."""
        raw = self.raw_score(extract(text, self.features))
        return raw, self.calibrated(raw)

    def label(self, p: float) -> str:
        if p >= self.thresholds.ai:
            return "ai_consistent"
        if p < self.thresholds.low:
            return "not_flagged"
        return "inconclusive"


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_artifact(path: Path, expected_sha256: str | None = None) -> LinearModel:
    if not path.is_file():
        raise ModelLoadError("MODEL_ARTIFACT_MISSING", "model artefact not found")
    digest = file_sha256(path)
    if expected_sha256 is not None and digest != expected_sha256:
        raise ModelLoadError("MODEL_ARTIFACT_CHECKSUM_MISMATCH", "model artefact does not match the registry")
    try:
        doc = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ModelLoadError("MODEL_ARTIFACT_INVALID", f"model artefact is unreadable ({type(exc).__name__})") from None
    if doc.get("format") != ARTIFACT_FORMAT:
        raise ModelLoadError("MODEL_ARTIFACT_INVALID", "unsupported model artefact format")
    try:
        fcfg = FeatureConfig.from_dict(doc["feature_config"])
        wcfg = WindowConfig.from_dict(doc["window_config"])
        weights = array("f")
        weights.frombytes(base64.b64decode(doc["weights_f32_b64"]))
        if len(weights) != fcfg.dim:
            raise ValueError("weight vector length does not match the feature dimension")
        return LinearModel(
            name=doc["name"], version=doc["version"], languages=tuple(doc["languages"]), features=fcfg,
            windows=wcfg, bias=float(doc["bias"]), weights=weights, platt_a=float(doc["calibration"]["a"]),
            platt_b=float(doc["calibration"]["b"]),
            thresholds=Thresholds(ai=float(doc["thresholds"]["ai"]), low=float(doc["thresholds"]["low"])),
            sha256=digest, metadata=doc.get("training", {}))
    except (KeyError, TypeError, ValueError) as exc:
        raise ModelLoadError("MODEL_ARTIFACT_INVALID", f"model artefact is malformed ({exc})") from None


_cache: dict[tuple[str, str], LinearModel] = {}
_lock = threading.Lock()


def get_model(path: Path, expected_sha256: str) -> LinearModel:
    """Process-wide cache: a model is loaded and verified once per process and artefact digest."""
    key = (str(path), expected_sha256)
    with _lock:
        m = _cache.get(key)
        if m is None:
            m = load_artifact(path, expected_sha256)
            _cache[key] = m
        return m


def clear_cache() -> None:
    with _lock:
        _cache.clear()
