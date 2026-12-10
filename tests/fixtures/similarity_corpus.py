"""TEST FIXTURES — hand-written passages for similarity tests and the Phase 2 benchmark.

These texts were written for this repository; they are not copied from any publication.
They avoid hyphens, apostrophes and digits so that whitespace splitting and Unicode word
segmentation agree, which lets ground truth be computed BY CONSTRUCTION (character spans of
inserted passages) instead of from the detector's own output.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

EN = {
    "rivers": (
        "Rivers that flow through lowland forests carry fallen leaves, branches and fine sediment toward the sea. "
        "Along the way, slow bends create quiet pools where insects lay their eggs and young fish shelter from "
        "strong currents. When engineers straighten such channels to move water faster, the pools vanish and the "
        "food web becomes simpler. Restoration projects therefore try to return wood to the channel, reconnect old "
        "side arms and allow seasonal floods to spread across the meadows. Monitoring teams count invertebrates "
        "every spring, because their numbers respond quickly when the structure of the riverbed changes."),
    "printing": (
        "Early printers worked with movable letters cast from a soft alloy that melted at a low temperature. "
        "A skilled compositor could assemble a page by hand, lock it inside an iron frame and pass it to the press "
        "crew, who inked the surface with leather balls. The paper was dampened the night before so that it would "
        "accept the ink evenly. Errors were common, and many surviving books contain corrections pasted over the "
        "original lines. Historians compare these variants to reconstruct how a workshop organised its labour and "
        "how quickly a popular title could be reprinted for eager readers."),
    "gardens": (
        "Community gardens on abandoned city lots often begin with a handful of neighbours and a few borrowed tools. "
        "Before planting, volunteers test the soil for lead and other metals left behind by old buildings, and many "
        "groups build raised beds filled with clean compost. Over time the garden becomes a meeting place where "
        "recipes, seeds and advice are exchanged across generations. City councils have noticed that streets near "
        "active gardens report fewer complaints about litter. Securing long leases remains difficult, because "
        "developers frequently offer higher prices for the same land once the area becomes attractive."),
    "volcanoes": (
        "A volcano that has been silent for centuries can still hold a reservoir of molten rock several kilometres "
        "below the surface. Scientists watch for small earthquakes, changes in the shape of the ground and rising "
        "emissions of sulphur gases, since these signals may indicate that magma is moving upward. Satellite radar "
        "measures swelling of the flanks with remarkable precision, even through cloud. Local authorities rely on "
        "these observations to prepare evacuation plans, yet forecasting the exact day of an eruption remains "
        "beyond current methods, so warnings are expressed as changing levels of alert."),
    "chess": (
        "Chess players spend years studying the opening phase, memorising sequences that lead to balanced or "
        "promising positions. Yet strong coaches warn that memory without understanding is fragile, because an "
        "opponent who leaves the familiar path can expose a player who only remembers moves. Good preparation "
        "explains the purpose behind each move, such as controlling the centre, developing pieces quickly and "
        "keeping the king safe. Computer engines have changed this preparation dramatically, revealing surprising "
        "resources in positions that were once considered lost for one side."),
    "sleep": (
        "Laboratory studies suggest that sleep helps the brain stabilise memories formed during the day. During deep "
        "sleep, patterns of activity recorded while learning appear to be replayed, strengthening the connections "
        "that support recall. Students who sleep after studying vocabulary often remember more words the following "
        "morning than students who stay awake for the same period. Researchers caution, however, that many "
        "experiments use short lists in artificial settings, and the benefits for complex skills learned over "
        "weeks are harder to measure with confidence."),
}

EL = {
    "nautilia": (
        "Η ελληνική ναυτιλία αναπτύχθηκε σε νησιά με λίγους φυσικούς πόρους, όπου η θάλασσα ήταν ο κύριος δρόμος "
        "επικοινωνίας και εμπορίου. Οι οικογένειες των καπεταναίων συνεργάζονταν στενά, μοιράζονταν πληροφορίες για "
        "λιμάνια και τιμές και χρηματοδοτούσαν από κοινού την αγορά νέων πλοίων. Τα ναυτικά σχολεία εκπαίδευαν "
        "νέους αξιωματικούς στη ναυσιπλοΐα, στη μετεωρολογία και στη διαχείριση φορτίων. Σήμερα οι ερευνητές "
        "μελετούν παλιά ημερολόγια πλοίων για να κατανοήσουν πώς οι ναυτικοί αντιμετώπιζαν τις καταιγίδες και τις "
        "μακρές περιόδους μακριά από το σπίτι."),
    "elies": (
        "Η καλλιέργεια της ελιάς απαιτεί υπομονή, γιατί ένα νέο δέντρο χρειάζεται αρκετά χρόνια για να δώσει "
        "σταθερή παραγωγή. Οι παραγωγοί κλαδεύουν τα δέντρα τον χειμώνα ώστε να μπαίνει φως στο εσωτερικό της "
        "κόμης και να μειώνονται οι ασθένειες. Η συγκομιδή γίνεται συνήθως με δίχτυα που απλώνονται κάτω από τα "
        "κλαδιά, ενώ ο καρπός μεταφέρεται γρήγορα στο ελαιοτριβείο για να διατηρηθεί η ποιότητα του λαδιού. Οι "
        "συνεταιρισμοί βοηθούν τους μικρούς παραγωγούς να πιστοποιήσουν την προέλευση και να βρουν αγορές στο "
        "εξωτερικό."),
    "vyzantio": (
        "Οι βυζαντινοί ναοί συνδυάζουν τον τρούλο με κάτοψη σε σχήμα σταυρού, δημιουργώντας έναν χώρο που "
        "φωτίζεται από ψηλά. Οι τεχνίτες χρησιμοποιούσαν πλίνθους και κονίαμα σε εναλλασσόμενες στρώσεις, "
        "γεγονός που έδινε στους τοίχους αντοχή αλλά και διακοσμητικό χαρακτήρα. Στο εσωτερικό, τα ψηφιδωτά και οι "
        "τοιχογραφίες ακολουθούσαν αυστηρό εικονογραφικό πρόγραμμα, με τον Παντοκράτορα στο κέντρο του τρούλου. Οι "
        "αναστηλώσεις του περασμένου αιώνα έφεραν στο φως φάσεις κατασκευής που είχαν καλυφθεί από μεταγενέστερες "
        "επεμβάσεις."),
    "kairos": (
        "Η πρόγνωση του καιρού βασίζεται σε μετρήσεις θερμοκρασίας, πίεσης και υγρασίας από σταθμούς εδάφους, "
        "μετεωρολογικά μπαλόνια και δορυφόρους. Τα αριθμητικά μοντέλα χωρίζουν την ατμόσφαιρα σε κελιά και "
        "υπολογίζουν πώς θα εξελιχθούν οι συνθήκες σε κάθε κελί μέσα στις επόμενες ώρες. Επειδή μικρά σφάλματα στις "
        "αρχικές μετρήσεις μεγαλώνουν με τον χρόνο, οι μετεωρολόγοι εκτελούν πολλές παραλλαγές του ίδιου μοντέλου "
        "και εξετάζουν το εύρος των αποτελεσμάτων. Έτσι η πρόγνωση εκφράζεται ως πιθανότητα και όχι ως βεβαιότητα."),
}

# Neutral filler used around inserted passages; topics do not overlap with the sources above.
FILLER_EN = (
    "The committee met on a cold morning to review the proposal for a new public library. Several members asked "
    "whether the building could include study rooms that stay open late, while others worried about the cost of "
    "heating such a large hall. After a long discussion they agreed to collect more opinions from residents and to "
    "visit two towns that had recently completed similar projects. The secretary promised to circulate a summary "
    "before the next meeting, together with a short list of architects willing to present their ideas in person. "
    "Most people left the room feeling that the plan was ambitious but achievable if the timetable stayed flexible.")
FILLER_EL = (
    "Η επιτροπή του δήμου συναντήθηκε για να συζητήσει την ανακαίνιση της κεντρικής πλατείας. Αρκετοί κάτοικοι "
    "ζήτησαν περισσότερα δέντρα και παγκάκια, ενώ οι καταστηματάρχες ανησυχούσαν για τη στάθμευση κατά τη διάρκεια "
    "των εργασιών. Ο αντιδήμαρχος υποσχέθηκε να παρουσιάσει νέα σχέδια μέσα στον επόμενο μήνα και να οργανώσει μια "
    "ανοιχτή ημέρα διαλόγου. Στο τέλος της συνάντησης οι περισσότεροι συμμετέχοντες δήλωσαν ικανοποιημένοι, αν και "
    "ορισμένοι επέμειναν ότι το χρονοδιάγραμμα ήταν υπερβολικά αισιόδοξο για ένα τόσο σύνθετο έργο.")


def words(text: str) -> list[str]:
    return text.split()


def span_of_words(ws: list[str], start: int, end: int) -> tuple[int, int, str]:
    """Character span of ws[start:end] inside ' '.join(ws). Returns (start, end, text)."""
    s = sum(len(w) + 1 for w in ws[:start])
    text = " ".join(ws[start:end])
    return s, s + len(text), text


@dataclass
class Case:
    """A constructed submission and its ground truth."""

    name: str
    text: str
    truth: list[dict] = field(default_factory=list)  # {"source": key, "char": (s, e), "words": n, "kind": ...}
    note: str = ""


def insert_passage(filler: str, source_text: str, src_start: int, src_len: int, at_word: int,
                   transform=None) -> tuple[str, tuple[int, int], int]:
    """Insert source words [src_start, src_start+src_len) into the filler at word index ``at_word``.
    Returns (text, char span of the inserted passage in the result, number of inserted words)."""
    fw = words(filler)
    sw = words(source_text)[src_start:src_start + src_len]
    if transform is not None:
        sw = transform(list(sw))
    out = fw[:at_word] + sw + fw[at_word:]
    s, e, _ = span_of_words(out, at_word, at_word + len(sw))
    return " ".join(out), (s, e), len(sw)


def substitute_every(n: int, replacement: str):
    """Replace every n-th word (1-based positions n, 2n, ...) with ``replacement``."""

    def f(ws: list[str]) -> list[str]:
        return [replacement if (i + 1) % n == 0 else w for i, w in enumerate(ws)]

    return f


def strip_accents_lower(ws: list[str]) -> list[str]:
    import unicodedata

    out = []
    for w in ws:
        d = unicodedata.normalize("NFD", w)
        out.append(unicodedata.normalize("NFC", "".join(c for c in d if unicodedata.category(c) != "Mn")).upper())
    return out


def shuffled_sentences(text: str, seed: int) -> str:
    parts = [p.strip() for p in text.split(". ") if p.strip()]
    rng = random.Random(seed)
    rng.shuffle(parts)
    return ". ".join(p.rstrip(".") for p in parts) + "."
