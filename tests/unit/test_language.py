import unicodedata

import pytest
from ag_language import (
    AI_INFERENCE,
    ORIGINAL_DISPLAY,
    SIMILARITY,
    SIMILARITY_ACCENT_FOLDED,
    count_words,
    identify_language,
    normalize,
    profile_language,
    segment_sentences,
    tokenize,
)

from tests.fixtures.builders import ENGLISH_PARAGRAPHS, GREEK_PARAGRAPHS, POLYTONIC

# ----------------------------------------------------------------------------- normalization


def _check_roundtrip(original: str, profile) -> None:
    """Every normalized character must map to an original span whose own normalization
    contains that character."""
    n = normalize(original, profile)
    assert len(n.orig_starts) == len(n.text) == len(n.orig_ends)
    for i, ch in enumerate(n.text):
        s, e = n.orig_starts[i], n.orig_ends[i]
        assert 0 <= s < e <= len(original)
        if ch != " ":
            assert ch in normalize(original[s:e], profile).text
    assert n.orig_starts == sorted(n.orig_starts)


def test_original_display_is_identity():
    text = "Ἐν ἀρχῇ ﬁ é"
    n = normalize(text, ORIGINAL_DISPLAY)
    assert n.text == text
    assert n.to_original(2, 5) == (2, 5)


def test_combining_characters_many_to_one():
    text = "café ok"  # e + COMBINING ACUTE
    n = normalize(text, SIMILARITY)
    assert n.text == "café ok"
    i = n.text.index("é")
    assert n.to_original(i, i + 1) == (3, 5)  # both original code points
    _check_roundtrip(text, SIMILARITY)


def test_ligature_one_to_many():
    text = "ﬁnal"
    n = normalize(text, SIMILARITY)
    assert n.text == "final"
    assert n.to_original(0, 1) == (0, 1)
    assert n.to_original(1, 2) == (0, 1)  # 'i' also comes from the ligature
    assert n.to_original(0, 5) == (0, 4)


def test_greek_accents_and_final_sigma():
    text = "ΣΟΦΊΑ σοφίας Άλφα"
    folded = normalize(text, SIMILARITY_ACCENT_FOLDED)
    assert folded.text == "σοφια σοφιασ αλφα"
    kept = normalize(text, SIMILARITY)
    assert kept.text == "σοφία σοφίασ άλφα"
    # the folded 'α' of "σοφίας" maps back to exactly the accented 'ί'... position check:
    j = folded.text.index("σοφιασ")
    s, e = folded.to_original(j, j + 6)
    assert text[s:e] == "σοφίας"
    _check_roundtrip(text, SIMILARITY_ACCENT_FOLDED)


def test_decomposed_greek_accent_maps_to_both_code_points():
    text = unicodedata.normalize("NFD", "ά")  # α + U+0301
    assert len(text) == 2
    n = normalize(text, SIMILARITY_ACCENT_FOLDED)
    assert n.text == "α"
    assert n.to_original(0, 1) == (0, 2)


def test_polytonic_greek():
    n = normalize(POLYTONIC, SIMILARITY_ACCENT_FOLDED)
    # iota subscript removed with the other diacritics; final sigma case-folds to σ
    assert n.text == "εν αρχη ην ο λογοσ, και ο λογοσ ην προσ τον θεον."
    _check_roundtrip(POLYTONIC, SIMILARITY_ACCENT_FOLDED)
    _check_roundtrip(POLYTONIC, AI_INFERENCE)


def test_whitespace_collapsing_and_format_chars():
    text = "a  \t\n b​c­d\r\ne"
    n = normalize(text, SIMILARITY)
    assert n.text == "a bcd e"
    assert n.to_original(1, 2) == (1, 6)  # the single space covers the whole whitespace run
    assert text[n.to_original(3, 4)[0]] == "c"
    _check_roundtrip(text, SIMILARITY)


def test_ai_inference_profile_is_non_destructive():
    text = "Η «Έρευνα» δείχνει; Yes—CASE kept.\r\nNext"
    n = normalize(text, AI_INFERENCE)
    assert n.text == "Η «Έρευνα» δείχνει; Yes—CASE kept.\nNext"
    assert n.to_original(n.text.index("\n"), n.text.index("\n") + 1) == (text.index("\r"), text.index("\r") + 2)


def test_from_original_inverse_mapping():
    text = "ﬁne café"
    n = normalize(text, SIMILARITY_ACCENT_FOLDED)
    assert n.text == "fine cafe"
    assert n.from_original(0, 1) == (0, 2)  # ligature -> "fi"
    s, e = n.from_original(text.index("café"), len(text))
    assert n.text[s:e] == "cafe"


@pytest.mark.parametrize("profile", [AI_INFERENCE, SIMILARITY, SIMILARITY_ACCENT_FOLDED])
def test_highlight_on_normalized_text_returns_original_words(profile):
    """A match found in normalized text must highlight the right original words."""
    text = "Η ΤΕΧΝΗΤΉ   νοημοσύνη​ αλλάζει την ﬁλοσοφία."
    n = normalize(text, profile)
    target = normalize("νοημοσύνη", profile).text
    i = n.text.index(target)
    s, e = n.to_original(i, i + len(target))
    assert text[s:e] == "νοημοσύνη"


# ----------------------------------------------------------------------------- tokenization


def test_tokenize_offsets_and_kinds():
    text = "Don't stop—state-of-the-art «καλή» 3,14 ΐ!"
    toks = tokenize(text)
    assert [t.text for t in toks if t.kind == "word"] == ["Don't", "stop", "state-of-the-art", "καλή", "ΐ"]
    assert [t.text for t in toks if t.kind == "number"] == ["3,14"]
    for t in toks:
        assert text[t.start:t.end] == t.text


def test_word_count_greek_uppercase_and_decomposed():
    assert count_words("ΚΑΛΗΜΈΡΑ ΣΑΣ, φίλοι!") == 3
    assert count_words(unicodedata.normalize("NFD", "καλημέρα σας")) == 2


# ----------------------------------------------------------------------------- segmentation


def test_greek_question_mark_and_ano_teleia():
    text = "Τι σημαίνει αυτό; Η απάντηση δεν είναι απλή· θα δούμε. Γιατί; Επειδή."
    sents = [s.text for s in segment_sentences(text)]
    assert sents == ["Τι σημαίνει αυτό;", "Η απάντηση δεν είναι απλή· θα δούμε.", "Γιατί;", "Επειδή."]


def test_english_semicolon_does_not_split():
    sents = segment_sentences("We tried; it failed. Then we stopped.")
    assert [s.text for s in sents] == ["We tried; it failed.", "Then we stopped."]


def test_abbreviations_and_initials():
    en = "Dr. Smith wrote it, e.g. on p. 4. It was approved by J. Doe in the U.S. today. Done."
    assert [s.text for s in segment_sentences(en)] == [
        "Dr. Smith wrote it, e.g. on p. 4.", "It was approved by J. Doe in the U.S. today.", "Done."]
    el = "Ο κ. Παπαδόπουλος, π.χ., διδάσκει. Ο Γ. Νικολάου συμφωνεί κλπ. Η έρευνα συνεχίζεται."
    assert [s.text for s in segment_sentences(el)] == [
        "Ο κ. Παπαδόπουλος, π.χ., διδάσκει.", "Ο Γ. Νικολάου συμφωνεί κλπ.", "Η έρευνα συνεχίζεται."]


def test_quotes_closers_and_offsets():
    text = "  Είπε «Ναι.» Μετά έφυγε!  \n\nΝέα παράγραφος χωρίς τελεία"
    sents = segment_sentences(text, base_offset=100)
    assert [s.text for s in sents] == ["Είπε «Ναι.»", "Μετά έφυγε!", "Νέα παράγραφος χωρίς τελεία"]
    for s in sents:
        assert text[s.start - 100:s.end - 100] == s.text


def test_decimal_and_ellipsis():
    sents = segment_sentences("The value is 3.14 today... but tomorrow? Unknown.")
    assert [s.text for s in sents] == ["The value is 3.14 today... but tomorrow?", "Unknown."]


def test_uppercase_greek_sentences():
    sents = segment_sentences("ΣΥΜΠΕΡΑΣΜΑΤΑ: Η ΈΡΕΥΝΑ ΣΥΝΕΧΊΖΕΤΑΙ. ΤΕΛΟΣ.")
    assert len(sents) == 2


# ----------------------------------------------------------------------------- language identification


def test_identify_greek_and_english():
    el = identify_language(" ".join(GREEK_PARAGRAPHS))
    en = identify_language(" ".join(ENGLISH_PARAGRAPHS))
    assert el.language == "el" and el.confidence > 0.8 and not el.insufficient_text
    assert en.language == "en" and en.confidence > 0.8


def test_polytonic_identified_as_greek():
    assert identify_language(POLYTONIC + " " + POLYTONIC).language == "el"


def test_greeklish_not_classified_as_greek_prose():
    r = identify_language("Kalimera, ti kaneis? Egw eimai kala kai thelw na pame sto sinema avrio giati einai Savvato.")
    assert r.language == "el-Latn"
    assert r.script == "Latin"


def test_insufficient_text():
    r = identify_language("Γεια σου")
    assert r.insufficient_text and r.language == "und" and r.confidence == 0.0


def test_other_latin_language_is_undetermined():
    r = identify_language("Der schnelle braune Fuchs springt über den faulen Hund und läuft dann weiter nach Hause.")
    assert r.language == "und" and r.script == "Latin"


def test_mixed_language_profile():
    text = " ".join(GREEK_PARAGRAPHS) + " " + " ".join(ENGLISH_PARAGRAPHS)
    p = profile_language(text)
    assert p.is_mixed
    assert set(p.distribution) >= {"el", "en"}
    single = profile_language(" ".join(GREEK_PARAGRAPHS))
    assert not single.is_mixed and single.primary_language == "el"


def test_language_confidence_is_independent_field():
    r = identify_language(" ".join(ENGLISH_PARAGRAPHS)).to_dict()
    assert set(r) >= {"language", "confidence", "method"}
    assert "ai" not in " ".join(r).lower()


def test_soft_hyphen_inside_a_word_does_not_split_it():
    """Phase 5 audit: 'A\\u00adB' was counted as two words."""
    from ag_language.tokenize import count_words, iter_words

    assert count_words("Hyphen­ation is invisible.") == 3
    assert [w for _, _, w in iter_words("σύγ­χρονη τέχνη")] == ["σύγ­χρονη", "τέχνη"]
    assert count_words("­ alone ­") == 1


def test_bounded_lookback_segmentation_is_identical_and_linear(monkeypatch):
    """Phase 5 benchmark: segmentation was quadratic (look-behind regexes scanned from offset 0).
    The bounded window must give exactly the same sentences as an unbounded search."""
    import random
    import time

    from ag_language import segmentation as seg

    parts = ["Dr. Smith arrived at 5 p.m. yesterday, e.g. before dinner.", "He left early!",
             "Πού είναι το βιβλίο; Το άφησα στο γραφείο· μετά έφυγα.", "Ο κ. Παπαδόπουλος ήρθε π.χ. νωρίς.",
             "Version 3.14 is out... Really?", "J. R. R. Tolkien wrote books.", "«Ναι;» ρώτησε.",
             "See www.example.org for details.", "U.S.A. is a country. It is large."]
    rnd = random.Random(7)
    text = " ".join(rnd.choice(parts) for _ in range(600))
    fast = seg.segment_sentences(text)
    monkeypatch.setattr(seg, "_LOOKBACK", 10**9)
    reference = seg.segment_sentences(text)
    assert fast == reference
    monkeypatch.setattr(seg, "_LOOKBACK", 256)
    small, big = " ".join(parts) * 50, " ".join(parts) * 400
    t0 = time.perf_counter()
    seg.segment_sentences(small)
    t_small = time.perf_counter() - t0
    t0 = time.perf_counter()
    seg.segment_sentences(big)
    t_big = time.perf_counter() - t0
    assert t_big < t_small * 8 * 3  # 8x the text: linear (with slack), not 64x
