"""Unit tests for the AI-writing engine (pure; no database).

Models used here are TEST FIXTURES (tests/fixtures/ai_models.py): they react only to an
artificial marker token and say nothing about real AI-generated text."""

from __future__ import annotations

import gzip
import json

import pytest
from ag_ai_detection import engine_status
from ag_ai_detection.engine import LIMITATIONS, analyze, not_analyzable
from ag_ai_detection.features import FeatureConfig, canonical_text, extract
from ag_ai_detection.model import ModelLoadError, clear_cache, get_model, load_artifact
from ag_ai_detection.windows import Unit, WindowConfig, build_windows, units_from_text

from tests.fixtures.ai_models import build_fixture_artifact, marker_paragraph
from tests.fixtures.builders import prose_words

GREEK = ("Η τεχνητή νοημοσύνη αλλάζει τον τρόπο με τον οποίο γράφουμε. Οι φοιτητές χρησιμοποιούν νέα εργαλεία, "
         "ενώ οι διδάσκοντες αναζητούν δίκαιους τρόπους αξιολόγησης. ")


@pytest.fixture
def fx_model(tmp_path):
    p = tmp_path / "fx.json.gz"
    sha = build_fixture_artifact(p)
    return load_artifact(p, sha)


# ----------------------------------------------------------------------------- preprocessing / features


def test_canonical_text_normalises_case_digits_and_tokenisation_artefacts():
    assert canonical_text("It 's  2024 , OK .") == canonical_text("it's 2024, ok.")
    assert "0000" in canonical_text("Year 2024")
    # Greek: case-insensitive (casefold maps final sigma to σ), accents kept, NFC applied
    assert canonical_text("ΟΔΟΣ") == canonical_text("οδος") == canonical_text("οδοσ")
    assert canonical_text("Άρθρο") != canonical_text("Αρθρο")
    assert canonical_text("é") == canonical_text("é")


def test_features_are_deterministic_l2_normalised_and_bounded():
    cfg = FeatureConfig()
    a, b = extract(prose_words(120), cfg), extract(prose_words(120), cfg)
    assert a == b
    assert abs(sum(v * v for v in a.values()) - 1.0) < 1e-9
    assert all(0 <= k < cfg.dim for k in a)
    assert extract("", cfg) == {}
    g = extract(GREEK, cfg)
    assert g and abs(sum(v * v for v in g.values()) - 1.0) < 1e-9


# ----------------------------------------------------------------------------- windows


def test_windows_respect_sentence_boundaries_and_sizes():
    text = prose_words(1000)
    units = units_from_text(text, "en")
    ws = build_windows(units, WindowConfig())
    assert ws and all(text[w.start:w.end].strip() for w in ws)
    assert sum(w.words for w in ws) == sum(u.words for u in units)
    assert all(w.words <= 300 for w in ws)
    starts = {u.start for u in units}
    assert all(w.start in starts for w in ws)
    for a, b in zip(ws, ws[1:], strict=False):
        assert a.end <= b.start


def test_short_trailing_window_is_merged():
    units = [Unit(i * 10, i * 10 + 9, 50, "en") for i in range(5)]  # 250 words
    ws = build_windows(units, WindowConfig(200, 300, 100))
    assert len(ws) == 1 and ws[0].words == 250


# ----------------------------------------------------------------------------- model loading


def test_checksum_mismatch_and_missing_and_invalid(tmp_path):
    p = tmp_path / "m.json.gz"
    build_fixture_artifact(p)
    with pytest.raises(ModelLoadError) as e:
        load_artifact(p, "0" * 64)
    assert e.value.code == "MODEL_ARTIFACT_CHECKSUM_MISMATCH"
    with pytest.raises(ModelLoadError) as e:
        load_artifact(tmp_path / "missing.json.gz")
    assert e.value.code == "MODEL_ARTIFACT_MISSING"
    bad = tmp_path / "bad.json.gz"
    bad.write_bytes(b"not gzip")
    with pytest.raises(ModelLoadError) as e:
        load_artifact(bad)
    assert e.value.code == "MODEL_ARTIFACT_INVALID"
    wrong = tmp_path / "wrong.json.gz"
    wrong.write_bytes(gzip.compress(json.dumps({"format": "other"}).encode()))
    with pytest.raises(ModelLoadError) as e:
        load_artifact(wrong)
    assert e.value.code == "MODEL_ARTIFACT_INVALID"


def test_model_is_loaded_once_per_process(tmp_path):
    clear_cache()
    p = tmp_path / "m.json.gz"
    sha = build_fixture_artifact(p)
    assert get_model(p, sha) is get_model(p, sha)
    clear_cache()


# ----------------------------------------------------------------------------- engine statuses


def test_no_model_is_model_unavailable_without_numbers():
    text = prose_words(400)
    r = analyze(text, units_from_text(text, "en"), {})
    assert r.status == "model_unavailable" and r.reason_code == "NO_VALIDATED_MODEL"
    assert r.summary is None and r.windows == [] and r.model is None
    r = analyze(text, units_from_text(text, "en"), {}, model_error="MODEL_ARTIFACT_CHECKSUM_MISMATCH")
    assert r.status == "model_unavailable" and r.reason_code == "MODEL_ARTIFACT_CHECKSUM_MISMATCH"


def test_short_text_is_not_classified(fx_model):
    text = prose_words(120)
    r = analyze(text, units_from_text(text, "en"), {"en": fx_model})
    assert r.status == "text_too_short" and r.summary is None and r.windows == []


def test_human_like_text_not_flagged_and_marker_passage_flagged(fx_model):
    text = prose_words(400) + "\n\n" + marker_paragraph(200) + "\n\n" + prose_words(200)
    r = analyze(text, units_from_text(text, "en"), {"en": fx_model})
    assert r.status == "available"
    labels = [w.label for w in r.windows]
    assert labels.count("ai_consistent") == 1
    flagged = next(w for w in r.windows if w.label == "ai_consistent")
    assert "zqxjmarker" in text[flagged.start:flagged.end]
    assert r.summary["document_indication"] == "ai_consistent_passages_found"
    assert all(0.0 <= w.probability <= 1.0 for w in r.windows)
    assert r.limitations == list(LIMITATIONS)


def test_no_flag_wording_never_asserts_human_authorship(fx_model):
    text = prose_words(600)
    r = analyze(text, units_from_text(text, "en"), {"en": fx_model})
    assert r.status == "available" and r.summary["document_indication"] == "no_ai_consistent_passages"
    assert "does not establish" in r.explanation
    for s in (r.explanation, *r.limitations):
        assert "written by a human" not in s.lower() and "is ai-generated" not in s.lower()


def test_mostly_inconclusive_is_inconclusive(tmp_path):
    p = tmp_path / "mid.json.gz"
    m = load_artifact(p, build_fixture_artifact(p, bias=0.0))  # every window p = 0.5
    text = prose_words(600)
    r = analyze(text, units_from_text(text, "en"), {"en": m})
    assert r.status == "inconclusive" and r.summary["document_indication"] is None


def test_greek_without_validated_model_is_insufficient_data(fx_model):
    text = GREEK * 30
    r = analyze(text, units_from_text(text, "el"), {"en": fx_model})
    assert r.status == "insufficient_data" and r.reason_code == "LANGUAGE_NOT_VALIDATED"
    assert r.summary is None and r.model is None
    assert all(w.label == "excluded" and w.excluded_reason == "language_not_validated" for w in r.windows)
    assert all(w.probability is None for w in r.windows)


def test_unsupported_language_windows(fx_model):
    text = "Le texte français est analysé ici avec soin et attention. " * 60
    r = analyze(text, units_from_text(text, "fr"), {"en": fx_model})
    assert r.status == "unsupported_language" and r.summary is None


def test_mixed_greek_english_analyses_only_the_validated_language(fx_model):
    en = prose_words(400)
    el = GREEK * 15
    text = en + "\n\n" + el
    units = units_from_text(en, "en") + [Unit(u.start + len(en) + 2, u.end + len(en) + 2, u.words, "el")
                                         for u in units_from_text(el, "el")]
    r = analyze(text, units, {"en": fx_model})
    assert r.status == "available"
    assert any(w.excluded_reason == "language_not_validated" for w in r.windows)
    assert r.analyzed_words == sum(w.words for w in r.windows if w.label != "excluded")
    assert r.summary["windows_excluded"] >= 1


def test_mixed_with_too_little_validated_language_is_too_short(fx_model):
    en = prose_words(150)
    el = GREEK * 20
    text = en + "\n\n" + el
    units = units_from_text(en, "en") + [Unit(u.start + len(en) + 2, u.end + len(en) + 2, u.words, "el")
                                         for u in units_from_text(el, "el")]
    r = analyze(text, units, {"en": fx_model})
    assert r.status == "text_too_short" and r.reason_code == "TOO_FEW_ANALYSABLE_WORDS" and r.summary is None


def test_not_analyzable_results_carry_no_numbers():
    r = not_analyzable("insufficient_data", "POOR_EXTRACTION_QUALITY", language="en", qualifying_words=10)
    assert r.summary is None and r.windows == [] and r.model is None
    with pytest.raises(ValueError):
        not_analyzable("available", "X", language="en", qualifying_words=0)


def test_offsets_index_the_original_text(fx_model):
    text = "  Intro.\n\n" + prose_words(500) + "\n\n" + GREEK
    units = [u for u in units_from_text(text, "en") if u.words]
    r = analyze(text, units, {"en": fx_model})
    for w in r.windows:
        assert 0 <= w.start < w.end <= len(text)
        span = text[w.start:w.end]
        assert span and not span[0].isspace() and not span[-1].isspace()


# ----------------------------------------------------------------------------- engine status


def test_engine_status_requires_validated_entries():
    assert engine_status([]).available is False
    assert engine_status([{"status": "registered", "languages": ["en"]}]).available is False
    st = engine_status([{"status": "validated", "languages": ["en"]}])
    assert st.available is True and st.code == "AI_WRITING_AVAILABLE"
    assert "el" in st.reason and "insufficient" in st.reason
    assert engine_status([{"status": "withdrawn", "languages": ["en", "el"]}]).available is False
