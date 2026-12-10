"""Phase 5: document-processing validation with hand-checked expectations.

Every expected word and sentence count below was counted by hand (shown in comments) and is not
taken from the engine. Each case also checks the layer-B invariants: the stored text equals the
uploaded text exactly, and every block and sentence offset slices exactly its own text.

Formats, corrupted, encrypted, scanned, empty and oversized files are covered by
tests/unit/test_docproc.py and tests/integration/test_documents_api.py; this file targets
correctness of what is extracted from successfully parsed documents."""

from __future__ import annotations

import pytest

from tests.integration.test_similarity import submit

pytestmark = pytest.mark.integration

CASES = {
    # 4 + 5 + 5 words; 3 sentences
    "english": ("The river was cold. We waited for the boat! Did anyone see the captain?", 14,
                ["The river was cold.", "We waited for the boat!", "Did anyone see the captain?"]),
    # Greek question mark ';' ends a sentence, ano teleia '·' does not. 4 + 6 + 2 words
    "greek_punctuation": ("Πού είναι το βιβλίο; Το άφησα στο γραφείο· μετά έφυγα. Ευχαριστώ πολύ.", 12,
                          ["Πού είναι το βιβλίο;", "Το άφησα στο γραφείο· μετά έφυγα.", "Ευχαριστώ πολύ."]),
    # abbreviations must not end sentences: Dr|Smith|arrived|at|5|p|m|yesterday|e|g|before|dinner = 12, + 3
    "english_abbreviations": ("Dr. Smith arrived at 5 p.m. yesterday, e.g. before dinner. He left early.", 15,
                              ["Dr. Smith arrived at 5 p.m. yesterday, e.g. before dinner.", "He left early."]),
    # Prof|Ιωάννου|κ|λπ|ήρθε|π|χ|νωρίς = 8, + Τέλος
    "greek_abbreviations": ("Prof. Ιωάννου κ.λπ. ήρθε π.χ. νωρίς. Τέλος.", 9,
                            ["Prof. Ιωάννου κ.λπ. ήρθε π.χ. νωρίς.", "Τέλος."]),
    # unusual Unicode: combining accent (1 word), soft hyphen inside a word (1 word), ZWJ emoji (not a word),
    # mathematical italic x (a letter), RTL marks around Arabic, zero-width space (separates words).
    # 4 + 3 + 2 + 4 + 3 + 3 = 19 words; 6 sentences
    "unusual_unicode": ("Café and café differ. A­B soft hyphen. Emoji \U0001F469‍\U0001F52C works. "
                        "Math \U0001D465 plus y. Arabic ‏مرحبا‏ mark. Zero​width here.", 19,
                        ["Café and café differ.", "A­B soft hyphen.",
                         "Emoji \U0001F469‍\U0001F52C works.", "Math \U0001D465 plus y.",
                         "Arabic ‏مرحبا‏ mark.", "Zero​width here."]),
}


def load(t, doc_id):
    doc = t.get(f"/api/v1/documents/{doc_id}").json()
    raw = t.get(f"/api/v1/documents/{doc_id}/text").json()["text"]
    sents = t.get(f"/api/v1/documents/{doc_id}/sentences?limit=500").json()["items"]
    blocks = t.get(f"/api/v1/documents/{doc_id}/blocks?limit=500").json()["items"]
    return doc, raw, sents, blocks


@pytest.mark.parametrize("name", list(CASES))
def test_hand_checked_counts_sentences_and_offsets(world, make_client, tmp_path, name):
    text, n_words, expected_sentences = CASES[name]
    t = make_client("teacher.a@example.test")
    d = submit(t, tmp_path, text)
    doc, raw, sents, blocks = load(t, d["id"])
    assert raw == text  # layer B is the uploaded text, unchanged
    assert doc["version"]["word_count"] == n_words
    assert [raw[s["start_offset"]:s["end_offset"]] for s in sents] == expected_sentences
    assert sum(s["word_count"] for s in sents) == n_words
    for b in blocks:
        assert raw[b["start_offset"]:b["end_offset"]] == b["text"]


def test_source_code_and_formulae_are_kept_and_code_is_excluded_from_qualifying_text(world, make_client,
                                                                                     tmp_path):
    text = ("Intro sentence here.\n\n    def f(x):\n        return x + 1\n\n"
            "The formula E = mc^2 and x² + y² = z² holds. Final sentence.")
    t = make_client("teacher.a@example.test")
    d = submit(t, tmp_path, text)
    doc, raw, sents, blocks = load(t, d["id"])
    assert raw == text
    assert [b["block_type"] for b in blocks] == ["paragraph", "code_block", "paragraph"]
    code = blocks[1]
    assert code["text"] == "def f(x):\n        return x + 1"  # block starts at the first non-space character
    q = t.get(f"/api/v1/documents/{d['id']}/qualification").json()
    reasons = {s["start_offset"]: s["exclusion_reason"] for s in q["segments"]}
    assert reasons[code["start_offset"]] == "source_code"
    assert "The formula E = mc^2 and x² + y² = z² holds." in [
        raw[s["start_offset"]:s["end_offset"]] for s in sents]


def test_mixed_language_document_reports_both_languages(world, make_client, tmp_path):
    el = "Οι μαθητές διάβασαν προσεκτικά το κείμενο και έγραψαν τις παρατηρήσεις τους στο τετράδιο."  # 13
    en = "The students read the text carefully and wrote their observations in the notebook."  # 13
    text = el + "\n\n" + en
    t = make_client("teacher.a@example.test")
    d = submit(t, tmp_path, text)
    doc, raw, sents, blocks = load(t, d["id"])
    lang = doc["version"]["language"]
    assert doc["version"]["word_count"] == 26
    assert lang["is_mixed"] is True and lang["distribution"] == {"el": 13, "en": 13}
    assert [b["language"] for b in blocks] == ["el", "en"]


def test_bibliography_heading_and_entries_are_classified(world, make_client, tmp_path):
    body = ("This essay discusses coastal erosion and the management of beaches in southern Europe. " * 3).strip()
    text = body + "\n\nReferences\n\nKeeper, A. (2015). Lights of the northern coast. Harbour Press."
    t = make_client("teacher.a@example.test")
    d = submit(t, tmp_path, text)
    _, raw, _, blocks = load(t, d["id"])
    types = [b["block_type"] for b in blocks]
    assert types[0] == "paragraph"
    assert "bibliography_entry" in types
    q = t.get(f"/api/v1/documents/{d['id']}/qualification").json()
    assert "bibliography" in {s["exclusion_reason"] for s in q["segments"]}
