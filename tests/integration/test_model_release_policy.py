"""Phase 5: model release enforcement.

* TEST FIXTURE artefacts can never be registered or loaded outside tests (or in production at all).
* The registry re-checks reported values against the pre-registered gates instead of trusting the
  report's own ``pass`` flags.
* The real Phase 3 English artefact (when present locally) with its real evaluation report is
  registered as ``registered`` (not validated) and never runs.

All artefacts and reports built here are TEST FIXTURES: they measure nothing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fixtures.ai_models import build_fixture_artifact, fixture_report

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def model_dir(tmp_path, monkeypatch):
    from ag_ai_detection.model import clear_cache
    from ag_core.config import get_settings

    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(get_settings(), "ai_model_dir", str(d))
    clear_cache()
    yield d
    clear_cache()


def gate_values(**over):
    """TEST FIXTURE values with the structure of evaluate.py's criteria_checks (not measurements)."""
    v = {"min_human_test_windows": 5000, "min_ai_test_windows": 5000, "in_distribution_fpr": 0.005,
         "in_distribution_fpr_wilson_upper": 0.01, "roc_auc": 0.95, "ece": 0.02, "ood_human_fpr": 0.02,
         "pseudo_document_fpr": 0.01}
    v.update(over)
    return {k: {"value": x, "pass": True} for k, x in v.items()}


def plain_report(path, **over):
    rep = fixture_report(path, name="aidetect-en", version="9.9.9")
    rep["criteria_checks"] = gate_values(**over)
    return rep


def test_criteria_gates_match_the_preregistered_file():
    from ag_core.services.ai_writing import CRITERIA_GATES, CRITERIA_ID

    crit = json.loads((ROOT / "ml/evaluation/criteria-aidetect-1.json").read_text(encoding="utf-8"))
    req = crit["requirements_per_language"]
    idt = req["in_distribution_test"]
    assert crit["id"] == CRITERIA_ID
    assert CRITERIA_GATES == {
        "min_human_test_windows": (">=", req["min_human_test_windows"]),
        "min_ai_test_windows": (">=", req["min_ai_test_windows"]),
        "in_distribution_fpr": ("<=", idt["false_positive_rate_max"]),
        "in_distribution_fpr_wilson_upper": ("<=", idt["false_positive_rate_wilson95_upper_max"]),
        "roc_auc": (">=", idt["roc_auc_min"]),
        "ece": ("<=", idt["expected_calibration_error_max"]),
        "ood_human_fpr": ("<=", req["out_of_distribution_human_test"]["false_positive_rate_max"]),
        "pseudo_document_fpr": ("<=", req["pseudo_document_test"]["document_false_positive_rate_max"]),
    }


def test_fixture_model_cannot_be_registered_when_fixtures_are_not_allowed(db, model_dir, monkeypatch):
    from ag_core.config import get_settings
    from ag_core.errors import ValidationFailed
    from ag_core.services.ai_writing import register_model

    path = model_dir / "fx.json.gz"
    build_fixture_artifact(path)
    monkeypatch.setattr(get_settings(), "allow_test_fixture_models", False)
    with pytest.raises(ValidationFailed) as e:
        register_model(db, path.name, fixture_report(path))
    assert e.value.code == "MODEL_IS_TEST_FIXTURE"


def test_fixture_model_is_refused_in_production_even_if_the_flag_is_set(db, model_dir, monkeypatch):
    from ag_core.config import get_settings
    from ag_core.errors import ValidationFailed
    from ag_core.services.ai_writing import register_model

    path = model_dir / "fx.json.gz"
    build_fixture_artifact(path)
    monkeypatch.setattr(get_settings(), "allow_test_fixture_models", True)
    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(ValidationFailed) as e:
        register_model(db, path.name, fixture_report(path))
    assert e.value.code == "MODEL_IS_TEST_FIXTURE"


def test_renamed_fixture_is_still_detected_by_its_declaration(db, model_dir, monkeypatch):
    """A file name such as 'detector-final' does not make an artefact a model."""
    from ag_core.config import get_settings
    from ag_core.errors import ValidationFailed
    from ag_core.services.ai_writing import register_model

    path = model_dir / "aidetect-en-final-trained.json.gz"
    build_fixture_artifact(path, name="aidetect-en", version="2.0.0")  # still declares TEST FIXTURE inside
    monkeypatch.setattr(get_settings(), "allow_test_fixture_models", False)
    with pytest.raises(ValidationFailed) as e:
        register_model(db, path.name, fixture_report(path, name="aidetect-en", version="2.0.0"))
    assert e.value.code == "MODEL_IS_TEST_FIXTURE"


def test_already_validated_fixture_is_not_loaded_once_fixtures_are_disallowed(world, make_client, tmp_path, db,
                                                                            model_dir, monkeypatch):
    """Defence in depth: a fixture row left in a production database does not run."""
    from ag_core.config import get_settings
    from ag_core.services.ai_writing import load_validated_models, register_model

    path = model_dir / "fx.json.gz"
    build_fixture_artifact(path)
    entry = register_model(db, path.name, fixture_report(path))
    db.commit()
    assert entry.status == "validated"
    monkeypatch.setattr(get_settings(), "allow_test_fixture_models", False)
    models, _, err = load_validated_models(db)
    assert models == {} and err == "MODEL_IS_TEST_FIXTURE"


def test_report_claiming_pass_with_failing_values_is_refused(db, model_dir):
    from ag_core.errors import ValidationFailed
    from ag_core.services.ai_writing import register_model

    path = model_dir / "plain.json.gz"
    build_fixture_artifact(path, name="aidetect-en", version="9.9.9", declare_fixture=False)
    for over in ({"ood_human_fpr": 0.0726}, {"roc_auc": 0.5}, {"min_human_test_windows": 10},
                 {"ece": None}, {"pseudo_document_fpr": True}):
        with pytest.raises(ValidationFailed) as e:
            register_model(db, path.name, plain_report(path, **over))
        assert e.value.code == "EVALUATION_CRITERIA_NOT_MET", over
    rep = plain_report(path)
    del rep["criteria_checks"]["ece"]
    with pytest.raises(ValidationFailed) as e:
        register_model(db, path.name, rep)
    assert e.value.code == "EVALUATION_CRITERIA_NOT_MET"


def test_report_whose_values_meet_every_gate_validates_only_its_languages(db, model_dir):
    from ag_core.services.ai_writing import register_model

    path = model_dir / "plain.json.gz"
    build_fixture_artifact(path, name="aidetect-en", version="9.9.9", declare_fixture=False)
    rep = plain_report(path)
    rep["validated_languages"] = ["en", "el"]  # the artefact declares only en: el must not be widened
    entry = register_model(db, path.name, rep)
    assert entry.status == "validated" and entry.languages == ["en"]


def test_real_phase3_english_model_is_registered_but_never_validated(db, model_dir):
    """The real Phase 3 artefact with its real evaluation report (OOD human FPR 7.26 % > 5 %)."""
    import shutil

    from ag_core.services.ai_writing import load_validated_models, register_model

    src = ROOT / "ml/models/aidetect-en-1.0.0.json.gz"
    if not src.is_file():
        pytest.skip("ml/models/aidetect-en-1.0.0.json.gz is a git-ignored local artefact (see ml/README.md)")
    shutil.copy(src, model_dir / src.name)
    report = json.loads((ROOT / "ml/evaluation/reports/evaluate-en.json").read_text(encoding="utf-8"))
    entry = register_model(db, src.name, report)
    db.flush()
    assert entry.status == "registered" and entry.validated_at is None
    assert report["criteria_checks"]["ood_human_fpr"] == {"pass": False, "value": 0.0726}
    models, _, err = load_validated_models(db)
    assert models == {} and err is None
