"""
Citation-designator guard on the cross-pass semantic dedup.

Distinct citations embed nearly identically ('BER Case 62-21' ~ 'BER Case
62-7' at cos 0.994), so a cosine merge alone would collapse distinct cited
precedents (two of the four of case 143). Labels whose designator sets (case
numbers, provision codes) differ are never merged; designator-free labels
merge by cosine.
"""
from unittest.mock import MagicMock, patch

import app.services.entity.rdf_storage_service as rss


def test_label_designators_extraction():
    f = rss._label_designators
    assert f("BER Case 62-21") == frozenset({"62-21"})
    assert f("Cases 65-9 and 73-9 cited") == frozenset({"65-9", "73-9"})
    assert f("NSPE Code II.3.a") == frozenset({"II.3.A"})
    assert f("Public Welfare Obligation") == frozenset()


def _match(label, cand_label, sim=0.99):
    cand = MagicMock()
    cand.entity_label = cand_label
    cand.entity_definition = ""
    query = MagicMock()
    query.filter.return_value.all.return_value = [cand]
    with patch.object(rss, "TemporaryRDFStorage") as storage, \
         patch.object(rss, "_embed_text", return_value=(1.0, 0.0)):
        storage.query = query
        with patch("app.services.embedding.similarity_utils.cosine_similarity_list",
                   return_value=sim):
            return rss._find_semantic_match(143, label, "", "Resources")


def test_different_case_numbers_never_merge():
    assert _match("BER Case 62-21", "BER Case 62-7") is None
    assert _match("BER Case 63-5", "BER Case 62-7") is None


def test_designator_bearing_never_merges_with_designator_free():
    assert _match("BER Case 62-7", "Prior board precedent") is None


def test_same_designator_and_free_labels_still_merge():
    assert _match("BER Case 62-7 Precedent", "BER Case 62-7") is not None
    assert _match("Public Welfare Duty", "Paramount Public Welfare Duty") is not None


def test_case_24_1_precedent_pair_never_merges():
    """Case 24-1 (ProEthica case 8) review: before the guard, the resource "BER Case
    20-4" was folded into "BER Case 22-5" (identical composed definitions apart from
    the case number). NSPE case numbers are two-digit year, hyphen, sequence."""
    assert rss._label_designators("BER Case 20-4") == frozenset({"20-4"})
    assert rss._label_designators("BER Case 22-5") == frozenset({"22-5"})
    assert rss._label_designators("NSPE Case 97-13") == frozenset({"97-13"})
    assert rss._label_designators("Case No. 00-5") == frozenset({"00-5"})
    assert _match("BER Case 20-4", "BER Case 22-5", sim=1.0) is None
    assert _match("NSPE Case 24-1", "NSPE Case 24-2", sim=1.0) is None
