"""TEST FIXTURES for the Phase 5 independent similarity validation (tests/integration/
test_independent_similarity_validation.py).

Written for Phase 5, separately from the Phase 2 corpus (tests/fixtures/similarity_corpus.py), so the
validation does not reuse the original implementation's fixtures. No text is copied from a publication.
Passages contain no digits, hyphens or apostrophes, so the expected word counts are computed with a plain
``str.split()`` — independently of the engine's tokenizer — and checked by hand in the test comments."""

from __future__ import annotations

# Passages that will be "copied" (each one sentence; word counts in comments, counted by hand).
P = {
    "lighthouse": ("The keeper climbed the narrow stairs each evening to polish the great lens and trim the wick "
                   "before the fog rolled in from the open sea."),  # 26 words
    "bees": ("Honey bees communicate the direction of distant flowers through a looping dance performed on the "
             "vertical comb inside the dark hive."),  # 21 words
    "glacier": ("Meltwater from the retreating glacier now carries pale silt into the valley lake and changes the "
                "colour of the water every summer."),  # 22 words
    "bridge": ("The old stone bridge survived three centuries of floods because its builders shaped each pier to "
               "split the current like the bow of a ship."),  # 25 words
    "market": ("Traders at the weekly market arranged their baskets of figs and olives in careful rows while "
               "children carried messages between the stalls."),  # 22 words
}

# Original (never copied) sentences used as filler in submissions.
FILLER = [
    "Our class visited the regional archive and read letters written by farmers during a long drought.",
    "The librarian explained how fragile maps are stored in drawers that keep out light and moisture.",
    "Several students compared handwriting styles and noticed that spelling changed from one decade to another.",
    "Afterwards we discussed why ordinary documents can reveal more about daily life than official chronicles.",
    "Next month the group will present a short exhibition in the school hall for parents and neighbours.",
    "Each poster will combine a photograph of a letter with a transcription and a brief commentary.",
]

# Source documents: unrelated padding around the passages (all original).
PAD_A = ("Coastal villages depended on reliable signals at night, and every community kept records of storms. ")
PAD_B = ("Field notes from naturalists describe insects, plants and weather with patient attention to detail. ")
PAD_C = ("Engineers studying historic structures measure erosion, settlement and the strength of mortar joints. ")

# Six common academic phrases (6 words each) that must not count with min_match_words = 8.
COMMON = "the results of this study show"  # 6 words
COMMON_SOURCE = (f"In many reports {COMMON} clear differences between groups. "
                 "Further work on sampling and measurement is planned by the authors in later years.")

# Greek passages (accented, with final sigma). Counted by hand.
EL = {
    "limani": ("Οι ψαράδες του νησιού επέστρεφαν στο λιμάνι πριν από τη δύση του ήλιου και άπλωναν τα δίχτυα "
               "τους στον μόλο για να στεγνώσουν."),  # 23 words
    "vivlio": ("Η δημοτική βιβλιοθήκη οργάνωσε φέτος έναν κύκλο αναγνώσεων για παιδιά και γονείς με θέμα τους "
               "μύθους της αρχαίας Ελλάδας."),  # 19 words
}
EL_FILLER = [
    "Οι μαθητές της τάξης μας κατέγραψαν τις παρατηρήσεις τους σε ένα κοινό ημερολόγιο.",
    "Στο τέλος της εβδομάδας συζητήσαμε τι μάθαμε από την επίσκεψη στο μουσείο.",
    "Η δασκάλα ζήτησε από κάθε ομάδα να γράψει μια σύντομη περίληψη της εργασίας της.",
]
EL_PAD = "Τα αρχεία της κοινότητας περιγράφουν τις αλλαγές του τοπίου μέσα στους αιώνες. "


def words(text: str) -> int:
    """Independent word count: whitespace split (valid because the fixtures contain no digits,
    hyphens or apostrophes)."""
    return len(text.split())


def strip_greek_accents_upper(text: str) -> str:
    """Uppercase without tonos/dialytika, as typed on a keyboard without accents (independent of the
    engine's normalizer: an explicit character table)."""
    table = str.maketrans("άέήίόύώϊϋΐΰ", "αεηιουωιυιυ")
    return text.translate(table).upper()
