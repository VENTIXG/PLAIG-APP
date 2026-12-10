"""AI-writing analysis of one document (pure; no database, no web framework).

Input: the layer-B text and its eligible units (sentences inside qualifying segments, with their
language), plus the validated models available per language. Output: an ``AnalysisResult`` with
one of six statuses:

* ``available``            — windows were analysed with a validated, calibrated model;
* ``inconclusive``         — analysed, but most analysed text falls in the inconclusive band, so
                             no document-level indication is given;
* ``unsupported_language`` — the text is in a language the engine does not handle at all;
* ``text_too_short``       — fewer analysable words than the minimum;
* ``insufficient_data``    — the language is in scope (Greek, English) but no model for it passed
                             validation, because the available evaluation data are insufficient;
* ``model_unavailable``    — no validated model exists, or the model could not be loaded.

What a result means: each analysed window gets the calibrated probability that it belongs to the
model's AI-generated TRAINING CLASS, and a label (``ai_consistent`` / ``inconclusive`` /
``not_flagged``) from thresholds fixed on validation data. This is a statistical indication about
linguistic characteristics, not a determination of authorship, and never a finding of misconduct.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .model import LinearModel
from .windows import Unit, build_windows

ENGINE_VERSION = "aidetect-engine-1"
IN_SCOPE_LANGUAGES = ("el", "en")
INCONCLUSIVE_SHARE = 0.5  # more than half the analysed words inconclusive -> document inconclusive

LIMITATIONS = (
    "The result is a statistical estimate about linguistic characteristics of the text. It does not identify "
    "who wrote the text or which tool, if any, was used.",
    "Human writing can be classified as AI-like, especially formulaic, highly edited or non-native writing, and "
    "text in genres not represented in the evaluation data.",
    "AI-generated text that was paraphrased, translated or edited by a person is often not recognised.",
    "The result must not be used on its own for any decision about a student. It requires human review and "
    "consideration of other evidence.",
)


@dataclass
class WindowResult:
    seq: int
    start: int
    end: int
    words: int
    language: str
    probability: float | None
    label: str  # ai_consistent | inconclusive | not_flagged | excluded
    excluded_reason: str | None = None


@dataclass
class AnalysisResult:
    status: str
    engine_version: str
    language: str | None
    qualifying_words: int
    analyzed_words: int
    model: dict | None
    windows: list[WindowResult] = field(default_factory=list)
    summary: dict | None = None
    explanation: str = ""
    limitations: list[str] = field(default_factory=lambda: list(LIMITATIONS))
    reason_code: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _majority_language(units: list[Unit]) -> str:
    by: dict[str, int] = {}
    for u in units:
        by[u.language] = by.get(u.language, 0) + u.words
    return max(by.items(), key=lambda kv: (kv[1], kv[0]))[0] if by else "und"


def not_analyzable(status: str, reason_code: str, *, language: str | None, qualifying_words: int) -> AnalysisResult:
    """A result for a document rejected before analysis by the document-level qualification
    (Phase 1 policy): unsupported language or unreliable extraction. No numbers are produced."""
    explanations = {
        "unsupported_language": f"The document language ({language}) is not supported by the AI-writing analysis.",
        "insufficient_data": "The extracted text is not reliable enough (for example, poor OCR or extraction "
                             "artefacts) to support any estimate.",
        "text_too_short": "The document does not contain enough qualifying text for an estimate.",
    }
    if status not in explanations:
        raise ValueError(f"not a pre-analysis status: {status}")
    return AnalysisResult(status=status, engine_version=ENGINE_VERSION, language=language,
                          qualifying_words=qualifying_words, analyzed_words=0, model=None, reason_code=reason_code,
                          explanation=explanations[status])


def analyze(text: str, units: list[Unit], models: dict[str, LinearModel], *, min_words: int = 300,
            model_error: str | None = None) -> AnalysisResult:
    """``models`` maps a language code to a VALIDATED model for it (the caller checks the registry).
    ``model_error`` is a load-failure code; it yields ``model_unavailable``."""
    qualifying = sum(u.words for u in units)
    language = _majority_language(units) if units else None

    def result(status: str, reason: str, explanation: str, **kw) -> AnalysisResult:
        return AnalysisResult(status=status, engine_version=ENGINE_VERSION, language=language,
                              qualifying_words=qualifying, analyzed_words=kw.pop("analyzed", 0),
                              model=kw.pop("model", None), reason_code=reason, explanation=explanation, **kw)

    if model_error:
        return result("model_unavailable", model_error, "The detection model could not be loaded, so no analysis "
                                                        "was performed.")
    if not models:
        return result("model_unavailable", "NO_VALIDATED_MODEL", "No AI-writing detection model has passed "
                                                                  "validation, so no analysis was performed.")
    if qualifying < min_words:
        return result("text_too_short", "TOO_FEW_QUALIFYING_WORDS",
                      f"The document has {qualifying} qualifying words; at least {min_words} are required for an "
                      "estimate. Short texts do not carry enough evidence.")

    any_model = next(iter(models.values()))
    windows = build_windows(units, any_model.windows)
    out: list[WindowResult] = []
    used: dict[str, LinearModel] = {}
    for w in windows:
        model = models.get(w.language)
        reason = None
        if model is None:
            reason = "language_not_validated" if w.language in IN_SCOPE_LANGUAGES else "unsupported_language"
        elif w.words < model.windows.min_words:
            reason = "window_below_minimum_length"
        if reason:
            out.append(WindowResult(w.seq, w.start, w.end, w.words, w.language, None, "excluded", reason))
            continue
        _raw, p = model.predict_text(text[w.start:w.end])
        used[model.name] = model
        out.append(WindowResult(w.seq, w.start, w.end, w.words, w.language, round(p, 4), model.label(p)))

    analysed = [w for w in out if w.label != "excluded"]
    analyzed_words = sum(w.words for w in analysed)
    model_info = ([{"name": m.name, "version": m.version, "sha256": m.sha256, "languages": list(m.languages),
                    "thresholds": {"ai": m.thresholds.ai, "low": m.thresholds.low}} for m in used.values()]
                  or None)
    if not analysed:
        if language in IN_SCOPE_LANGUAGES:
            return result("insufficient_data", "LANGUAGE_NOT_VALIDATED",
                          f"No detection model has been validated for this language ({language}): the available "
                          "evaluation data are insufficient, so no estimate is given.", windows=out)
        return result("unsupported_language", "UNSUPPORTED_LANGUAGE",
                      f"The text language ({language}) is not supported by the AI-writing analysis.", windows=out)
    if analyzed_words < min_words:
        return result("text_too_short", "TOO_FEW_ANALYSABLE_WORDS",
                      f"Only {analyzed_words} words are in a language with a validated model; at least {min_words} "
                      "are required.", windows=out, analyzed=analyzed_words, model=model_info)

    def share(label: str) -> float:
        return round(sum(w.words for w in analysed if w.label == label) / analyzed_words, 4)

    summary = {
        "windows_total": len(out), "windows_analyzed": len(analysed),
        "windows_excluded": len(out) - len(analysed),
        "ai_consistent_windows": sum(1 for w in analysed if w.label == "ai_consistent"),
        "ai_consistent_word_share": share("ai_consistent"),
        "inconclusive_word_share": share("inconclusive"),
        "not_flagged_word_share": share("not_flagged"),
        "analyzed_word_share_of_qualifying": round(analyzed_words / qualifying, 4) if qualifying else None,
    }
    if summary["inconclusive_word_share"] > INCONCLUSIVE_SHARE:
        summary["document_indication"] = None
        return result("inconclusive", "MOSTLY_INCONCLUSIVE_WINDOWS",
                      "Most of the analysed text falls between the thresholds, so the analysis does not support an "
                      "indication either way.", windows=out, analyzed=analyzed_words, model=model_info,
                      summary=summary)
    n_ai = summary["ai_consistent_windows"]
    summary["document_indication"] = "ai_consistent_passages_found" if n_ai else "no_ai_consistent_passages"
    if n_ai:
        expl = (f"{n_ai} of {len(analysed)} analysed passages ({summary['ai_consistent_word_share']:.0%} of the "
                "analysed words) have characteristics consistent with the model's AI-generated training class. This "
                "is an indication for human review, not evidence of how the text was written.")
    else:
        expl = ("No analysed passage reached the threshold for characteristics consistent with AI-generated text. "
                "This does not establish that the text was written without AI assistance.")
    return result("available", "ANALYZED", expl, windows=out, analyzed=analyzed_words, model=model_info,
                  summary=summary)
