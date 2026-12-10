"""TEST FIXTURE models for the AI-writing plumbing. NOT detectors.

A fixture model reacts only to an artificial marker token: windows containing it score high,
others score ``sigmoid(bias)``. It exercises loading, checksums, windowing, labelling, storage,
API and authorization without any claim about real text. Evaluation reports built here are
labelled ``TEST FIXTURE`` and are used only to test the registry's validation gate."""

from __future__ import annotations

import base64
import gzip
import json
from array import array
from pathlib import Path

from ag_ai_detection.features import FeatureConfig, extract
from ag_ai_detection.model import ARTIFACT_FORMAT, file_sha256
from ag_ai_detection.windows import WindowConfig

MARKER = "zqxjmarker"  # an artificial token that never occurs in natural text
FIXTURE_CFG = FeatureConfig(bits=12, char_ns=(), word_ns=(1,))


def build_fixture_artifact(path: Path, *, name: str = "TEST-FIXTURE-aidetect", version: str = "0.0.1-test",
                           languages: tuple[str, ...] = ("en",), bias: float = -4.0, marker_weight: float = 40.0,
                           thresholds: tuple[float, float] = (0.9, 0.2), declare_fixture: bool = True) -> str:
    """``declare_fixture=False`` omits the TEST FIXTURE marker from the artefact's training note; it is
    used only to test that the registry gate re-checks report values for non-fixture artefacts."""
    weights = array("f", [0.0] * FIXTURE_CFG.dim)
    for k in extract(MARKER, FIXTURE_CFG):
        weights[k] = marker_weight
    doc = {"format": ARTIFACT_FORMAT, "name": name, "version": version, "languages": list(languages),
           "task": "ai_writing_detection", "feature_config": FIXTURE_CFG.to_dict(),
           "window_config": WindowConfig().to_dict(), "bias": bias,
           "weights_f32_b64": base64.b64encode(weights.tobytes()).decode("ascii"),
           "calibration": {"method": "identity (TEST FIXTURE)", "a": 1.0, "b": 0.0},
           "thresholds": {"ai": thresholds[0], "low": thresholds[1]},
           "training": {"note": "TEST FIXTURE - not trained, not a detector" if declare_fixture
                        else "registry-gate test artefact (tests only); not trained, not a detector"}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(doc, sort_keys=True).encode("utf-8"), mtime=0))
    return file_sha256(path)


def fixture_report(path: Path, *, name: str = "TEST-FIXTURE-aidetect", version: str = "0.0.1-test",
                   languages: tuple[str, ...] = ("en",), passed: bool = True) -> dict:
    """A TEST FIXTURE evaluation report with the structure ml/pipeline/evaluate.py writes. Its
    values are placeholders for testing the registry gate, not measurements."""
    return {"note": "TEST FIXTURE - not a measurement", "criteria": "criteria-aidetect-1",
            "model": {"name": name, "version": version, "sha256": file_sha256(path)},
            "criteria_checks": {"fixture_check": {"value": None, "pass": passed}},
            "validated": passed, "validated_languages": list(languages) if passed else []}


def marker_paragraph(n_words: int) -> str:
    """A paragraph in which the marker token dominates (fixture model scores it high)."""
    fillers = ("the", "and", "of", "is", "to", "in", "that", "with")  # keeps the paragraph identifiable as English
    words = [MARKER if i % 2 == 0 else fillers[(i // 2) % len(fillers)] for i in range(n_words)]
    return " ".join(" ".join(words[i:i + 10]) + "." for i in range(0, n_words, 10))
