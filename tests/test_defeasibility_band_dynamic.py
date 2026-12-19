"""Dynamic cross-case defeasibility band: pairwise ranking and selection.

These cover get_cross_case_band_dynamic with the DB index and embedding service
mocked, so the pairwise scoring (0.7 * mean of winner/loser label cosines +
0.3 * joined-context cosine), the shared-duty-type condition, the MIN_BAND_SCORE
floor, the legacy-row skip, best-per-case dedup, and the top-5 cap are verified
deterministically. Index
population (refresh_band_index, including the fresh-marker detection) is
exercised end-to-end by the backfill script.
"""
from unittest.mock import patch, MagicMock

import pytest
from rdflib import Graph

from app.services import defeasibility_view_service as svc


def test_cosine_basic():
    assert svc._cosine([1, 0, 0], [1, 0, 0]) == 1.0
    assert svc._cosine([1, 0, 0], [0, 1, 0]) == 0.0
    assert svc._cosine([0, 0, 0], [1, 0, 0]) == 0.0  # zero vector -> 0, no error


def test_context_text_sorted_joined():
    assert svc._context_text(["B State", "A State"]) == "A State; B State"
    assert svc._context_text([]) is None


class _Row:
    def __init__(self, case_id, winner, loser, winner_emb, loser_emb,
                 ctx=(), ctx_emb=None, fresh=True, winner_type=None, loser_type=None,
                 kind="override"):
        self.case_id = case_id
        self.kind = kind
        self.winner_label = winner
        self.loser_label = loser
        self.winner_embedding = winner_emb
        self.loser_embedding = loser_emb
        self.context_labels = list(ctx)
        self.context_embedding = ctx_emb
        self.fresh = fresh
        self.winner_type = winner_type
        self.loser_type = loser_type


class _Doc:
    def __init__(self, cid):
        self.title = f"Case {cid} title"
        self.doc_metadata = {"case_number": f"{cid}-1"}


# Anchor vocabulary: winner along x, loser along y, joined contexts along z.
_ANCHOR_VOCAB = {
    "W": [1.0, 0.0, 0.0],
    "L": [0.0, 1.0, 0.0],
    "C1; C2": [0.0, 0.0, 1.0],
}
_ANCHOR = {"winner": "W", "loser": "L", "contexts": ["C2", "C1"], "featured": True,
           "winner_type": "SafetyObligation", "loser_type": "FaithfulAgentObligation"}
# Duty types of the anchor: a closest match must share one of them.
_SAME_TYPES = {"winner_type": "SafetyObligation", "loser_type": "FaithfulAgentObligation"}


def _run(rows, anchor_featured=_ANCHOR, vocab=None, case_data=None):
    vocab = vocab or _ANCHOR_VOCAB
    emb_inst = MagicMock()
    emb_inst.get_embedding.side_effect = lambda text: vocab[text]
    embedding_service = MagicMock()
    embedding_service.get_instance.return_value = emb_inst

    band_index = MagicMock()
    band_index.query.filter.return_value.all.return_value = rows

    document = MagicMock()
    document.query.get.side_effect = lambda cid: _Doc(cid)

    case_data = case_data if case_data is not None else {"conflicts": [anchor_featured]}
    # The type-level comparison walks the shared ontology tiers; an empty
    # graph keeps these fixtures on exact type equality and off the OntServe
    # checkout (tests/test_defeasibility_type_chain.py covers the chain).
    with patch('app.services.embedding.embedding_service.EmbeddingService', embedding_service), \
            patch('app.models.defeasibility_band_index.DefeasibilityBandIndex', band_index), \
            patch('app.models.Document', document), \
            patch.object(svc, '_intermediate_graph', lambda: Graph()):
        return svc.get_cross_case_band_dynamic(7, case_data)


def test_band_score_pairwise_formula():
    anchor_vecs = {"winner": [1, 0, 0], "loser": [0, 1, 0], "context": [0, 0, 1]}
    row = _Row(10, "w", "l", [0.8, 0.6, 0.0], [0.6, 0.8, 0.0], ctx=["c"], ctx_emb=[0, 0, 1])
    # pair = 0.5*0.8 + 0.5*0.8 = 0.8; ctx = 1.0 -> 0.7*0.8 + 0.3*1.0 = 0.86
    assert svc._band_score(anchor_vecs, row) == pytest.approx(0.86)
    # No context on either side -> the context term contributes 0.
    row_no_ctx = _Row(10, "w", "l", [0.8, 0.6, 0.0], [0.6, 0.8, 0.0])
    assert svc._band_score(anchor_vecs, row_no_ctx) == pytest.approx(0.56)
    assert svc._band_score({**anchor_vecs, "context": None}, row) == pytest.approx(0.56)
    # Rows predating the pairwise columns are unrankable.
    legacy = _Row(11, "w", "l", None, [0.6, 0.8, 0.0])
    assert svc._band_score(anchor_vecs, legacy) is None


def test_ranks_pairwise_and_applies_floor():
    rows = [
        # Identical tension + context -> 1.0.
        _Row(10, "Wa", "La", [1, 0, 0], [0, 1, 0], ctx=["C"], ctx_emb=[0, 0, 1], **_SAME_TYPES),
        # Pair cosines 0.8 each, no contexts -> 0.56 (above floor).
        _Row(11, "Wb", "Lb", [0.8, 0.6, 0], [0.6, 0.8, 0], **_SAME_TYPES),
        # Orthogonal everything -> 0.0 (below floor; excluded).
        _Row(12, "Wc", "Lc", [0, 0, 1], [0, 0, 1], **_SAME_TYPES),
    ]
    band = _run(rows)
    assert band is not None
    assert band["dynamic"] is True
    assert band["label"] == "L yields to W"
    assert band["floor"] == svc.MIN_BAND_SCORE
    assert [r["case_id"] for r in band["rows"]] == [10, 11]
    assert band["rows"][0]["score"] == 1.0


def test_legacy_rows_without_pairwise_columns_are_skipped():
    rows = [_Row(12, "Wc", "Lc", None, [0, 1, 0])]  # perfect loser cosine, no winner emb
    band = _run(rows)
    assert band is not None
    assert band["rows"] == []


def test_empty_rows_when_all_below_floor():
    # Candidates exist, so a band is returned (the view renders the no-match
    # message), but nothing clears the floor.
    rows = [_Row(12, "Wc", "Lc", [0, 0, 1], [0, 0, 1])]
    band = _run(rows)
    assert band is not None
    assert band["rows"] == []
    assert band["label"] == "L yields to W"


def test_best_pattern_per_case_and_top_five_cap():
    # Case 10 appears twice; the higher-scoring pattern must represent it (Lb is
    # parallel to the anchor loser, La is not). Seven distinct cases, six fillers
    # scoring 0.56 -> only the top five returned.
    rows = [_Row(10, "Wa", "La", [1, 0, 0], [1, 0, 0], **_SAME_TYPES),
            _Row(10, "Wb", "Lb", [1, 0, 0], [0, 1, 0], **_SAME_TYPES)]
    rows += [_Row(20 + i, f"W{i}", f"L{i}", [0.8, 0.6, 0], [0.6, 0.8, 0], **_SAME_TYPES)
             for i in range(6)]
    band = _run(rows)
    assert len(band["rows"]) == 5
    top = band["rows"][0]
    assert top["case_id"] == 10
    assert top["matches"][0]["loser"] == "Lb"


def test_closest_match_requires_a_shared_duty_type():
    """A closest match shares at least one duty type with the anchor, whatever its
    similarity: a perfect-scoring tension between other duties is not listed, the
    best row of a case is chosen among its type-related rows, and rows or anchors
    without recorded types give no closest match."""
    rows = [
        # Perfect similarity, but neither duty type of the anchor -> not listed.
        _Row(40, "Wa", "La", [1, 0, 0], [0, 1, 0], ctx=["C"], ctx_emb=[0, 0, 1],
             winner_type="CompetenceObligation", loser_type="DisclosureObligation"),
        # Case 41: the higher-scoring row shares no type, the lower one shares the
        # yielding type (rank 5) and represents the case.
        _Row(41, "Wb", "Lb", [1, 0, 0], [0, 1, 0],
             winner_type="CompetenceObligation", loser_type="DisclosureObligation"),
        _Row(41, "Wc", "Lc", [0.8, 0.6, 0], [0.6, 0.8, 0],
             winner_type="ObjectivityObligation", loser_type="FaithfulAgentObligation"),
        # No types recorded -> not listed.
        _Row(42, "Wd", "Ld", [1, 0, 0], [0, 1, 0]),
    ]
    band = _run(rows)
    assert [(r["case_id"], r["matches"][0]["loser"]) for r in band["rows"]] == [(41, "Lc")]
    # An anchor without types gets no closest match, not the untyped ranking.
    untyped = {"winner": "W", "loser": "L", "contexts": ["C2", "C1"], "featured": True}
    assert _run(rows, untyped)["rows"] == []


def test_type_level_patterns():
    """Type-level recurrence renders as uniform table rows: one per candidate
    case type-pair, classified against the anchor's types (strongest relation
    first), independent of the label-similarity floor. Type-less rows and
    type-less anchors degrade to no rows."""
    anchor = {"winner": "W", "loser": "L", "contexts": [], "featured": True,
              "winner_type": "SafetyObligation", "loser_type": "FaithfulAgentObligation"}
    rows = [
        # Same loser type, different winner type -> 'also yields' (rank 5).
        _Row(30, "Wx", "Lx", [0, 0, 1], [0, 0, 1],
             winner_type="ObjectivityObligation", loser_type="FaithfulAgentObligation"),
        # Polarity flip: the anchor's yielding type prevails there (rank 3).
        _Row(31, "Wy", "Ly", [0, 0, 1], [0, 0, 1],
             winner_type="FaithfulAgentObligation", loser_type="AccountabilityObligation"),
        # Exact same pair, same outcome (rank 1) -- listed first.
        _Row(33, "Wp", "Lp", [0, 0, 1], [0, 0, 1],
             winner_type="SafetyObligation", loser_type="FaithfulAgentObligation"),
        # Unrelated types -> no row.
        _Row(32, "Wz", "Lz", [0, 0, 1], [0, 0, 1],
             winner_type="CompetenceObligation", loser_type="DisclosureObligation"),
        # No types recorded (legacy) -> no row.
        _Row(34, "Wq", "Lq", [0, 0, 1], [0, 0, 1]),
    ]
    band = _run(rows, anchor)
    assert band["rows"] == []  # nothing clears the label-similarity floor
    tp = band["type_patterns"]
    assert tp["loser_type_display"] == "Faithful Agent Obligation"
    assert [(t["case_id"], t["rank"]) for t in tp["rows"]] == [(33, 1), (31, 3), (30, 5)]
    assert tp["rows"][0]["relation"] == "Same tension, resolved the same way"
    assert tp["rows"][1]["winner_type_display"] == "Faithful Agent Obligation"
    # Anchor without types -> no type rows, no error.
    band2 = _run(rows, {"winner": "W", "loser": "L", "contexts": [], "featured": True})
    assert band2["type_patterns"]["rows"] == []


def test_none_when_no_conflict_or_empty_index():
    assert _run([]) is None
    assert svc.get_cross_case_band_dynamic(7, {"conflicts": []}) is None


_TRIPLE_LINK_TTL = """
@prefix case: <http://proethica.org/ontology/case/99#> .
@prefix proeth-core: <http://proethica.org/ontology/core#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

case:Obl_A a proeth-core:Obligation ; rdfs:label "Duty A" ;
    proeth-core:prevailsOver case:Obl_B .
case:Obl_B a proeth-core:Obligation ; rdfs:label "Duty B" .
case:Obl_C a proeth-core:Obligation ; rdfs:label "Duty C" ;
    proeth-core:prevailsOver case:Obl_D .
case:Obl_D a proeth-core:Obligation ; rdfs:label "Duty D" .

case:defeasibility_edge_provenance_Obl_A_prevailsOver_Obl_B a prov:Derivation ;
    prov:value "A overrode B." ;
    prov:wasDerivedFrom case:Obl_A, case:Obl_B .
"""


def test_case_conflicts_link_reified_triple(monkeypatch):
    """Each resolved conflict carries the OntServe entity path of its reified
    prevailsOver node when the graph has one (the triple-as-a-thing link);
    conflicts without a reified node degrade to None."""
    import rdflib
    g = rdflib.Graph()
    g.parse(data=_TRIPLE_LINK_TTL, format="turtle")
    monkeypatch.setattr(svc, "load_case_graph", lambda cid: g)
    data = svc.get_case_conflicts(99)
    by_winner = {c["winner"]: c for c in data["conflicts"]}
    assert by_winner["Duty A"]["ontserve_triple_path"] == (
        "/entity/proethica-case-99/"
        "defeasibility_edge_provenance_Obl_A_prevailsOver_Obl_B")
    assert by_winner["Duty C"]["ontserve_triple_path"] is None


_BOUNDARY_TTL = """
@prefix proeth: <http://proethica.org/ontology/intermediate#> .
@prefix proeth-cases: <http://proethica.org/ontology/cases#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix case: <http://proethica.org/ontology/case/98#> .

case:ResolutionPattern_3 a proeth-cases:ResolutionPattern ;
    rdfs:label "ResolutionPattern_3" ;
    skos:definition "The confidentiality obligation does not extend to imminent dangers." ;
    proeth:resolutionKind "specification" ;
    proeth-cases:describesResolutionOf case:Conclusion_1 .

case:Conclusion_1 a proeth-cases:EthicalConclusion ;
    rdfs:label "Conclusion 1" ;
    proeth:boardConclusionType "no_violation" .

case:ResolutionPattern_4 a proeth-cases:ResolutionPattern ;
    rdfs:label "ResolutionPattern_4" ;
    skos:definition "An override-marked pattern renders through the conflicts band." ;
    proeth:resolutionKind "override" .

case:NotAPattern a proeth-cases:EthicalConclusion ;
    rdfs:label "Not a pattern" ;
    proeth:resolutionKind "specification" .
"""


def test_boundary_resolutions_and_button(monkeypatch):
    """A case with no trio edges but a classified ResolutionPattern gets the
    conflicts button; the boundary band lists specification and dissolution
    patterns only, and only on ResolutionPattern individuals."""
    import rdflib
    g = rdflib.Graph()
    g.parse(data=_BOUNDARY_TTL, format="turtle")
    monkeypatch.setattr(svc, "load_case_graph", lambda cid: g)

    assert svc.case_has_conflicts(98) is True
    rows = svc._boundary_resolutions(g)
    assert len(rows) == 1
    row = rows[0]
    assert row["kind"] == "specification"
    assert row["patterns"] == ["ResolutionPattern_3"]
    assert row["conclusions"] == [{"label": "Conclusion 1", "type": "no_violation"}]
    # No links and no recorded Board sentence; the analysis account is not carried.
    assert row["first"] is None and row["quotes"] == []
    assert "does not extend" not in str(row)

    empty = rdflib.Graph()
    monkeypatch.setattr(svc, "load_case_graph", lambda cid: empty)
    assert svc.case_has_conflicts(98) is False


# --- resolutions without defeat (proethica-cases v3.9.0) ----------------------

_LINKED_TTL = """
@prefix proeth: <http://proethica.org/ontology/intermediate#> .
@prefix proeth-cases: <http://proethica.org/ontology/cases#> .
@prefix proeth-core: <http://proethica.org/ontology/core#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix case: <http://proethica.org/ontology/case/97#> .

case:Report a proeth-core:Obligation, proeth:ReportingObligation ; rdfs:label "Reporting Duty" .
case:Agent a proeth-core:Obligation, proeth:FaithfulAgentObligation ; rdfs:label "Agent Duty" .
case:Civic a proeth-core:Obligation, proeth:CivicServiceObligation ; rdfs:label "Civic Duty" .

case:ResolutionPattern_1 a proeth-cases:ResolutionPattern ; rdfs:label "ResolutionPattern_1" ;
    proeth:resolutionKind "specification" ;
    proeth-cases:concernsObligation case:Report, case:Agent ;
    proeth-cases:limitsScopeOf case:Report .
case:ResolutionPattern_2 a proeth-cases:ResolutionPattern ; rdfs:label "ResolutionPattern_2" ;
    proeth:resolutionKind "specification" ;
    proeth-cases:concernsObligation case:Report, case:Agent ;
    proeth-cases:limitsScopeOf case:Report .
case:ResolutionPattern_3 a proeth-cases:ResolutionPattern ; rdfs:label "ResolutionPattern_3" ;
    proeth:resolutionKind "dissolution" ;
    proeth-cases:concernsObligation case:Civic, case:Agent .
case:ResolutionPattern_4 a proeth-cases:ResolutionPattern ; rdfs:label "ResolutionPattern_4" ;
    proeth:resolutionKind "dissolution" .
"""


def test_resolution_pairs_read_the_links():
    """A specification lists the obligation that applies first and the limited
    one second; a dissolution lists its two in label order; a kind without
    links enters no pair; pairs settled by several patterns come first."""
    import rdflib
    g = rdflib.Graph()
    g.parse(data=_LINKED_TTL, format="turtle")
    pairs = svc._resolution_pairs(g)
    assert [(p["kind"], p["first"], p["second"], p["patterns"]) for p in pairs] == [
        ("specification", "Agent Duty", "Reporting Duty",
         ["ResolutionPattern_1", "ResolutionPattern_2"]),
        ("dissolution", "Agent Duty", "Civic Duty", ["ResolutionPattern_3"]),
    ]
    assert pairs[0]["first_type"] == "FaithfulAgentObligation"
    assert pairs[0]["second_type"] == "ReportingObligation"
    # The cards group the same way: one per kind and pair, a kind without links last.
    cards = svc._boundary_resolutions(g)
    assert [(c["kind"], c["first"], c["second"], c["patterns"]) for c in cards] == [
        ("specification", "Agent Duty", "Reporting Duty",
         ["ResolutionPattern_1", "ResolutionPattern_2"]),
        ("dissolution", "Agent Duty", "Civic Duty", ["ResolutionPattern_3"]),
        ("dissolution", None, None, ["ResolutionPattern_4"]),
    ]


_QUOTED_TTL = """
@prefix proeth: <http://proethica.org/ontology/intermediate#> .
@prefix proeth-cases: <http://proethica.org/ontology/cases#> .
@prefix proeth-core: <http://proethica.org/ontology/core#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix case: <http://proethica.org/ontology/case/22#> .

case:Agent a proeth-core:Obligation, proeth:FaithfulAgentObligation ; rdfs:label "Agent Duty" .
case:Channel a proeth-core:Obligation, proeth:DisclosureObligation ; rdfs:label "Channel Duty" .

case:Conclusion_1 a proeth-cases:EthicalConclusion ; rdfs:label "Board conclusion 1: may say they exist" ;
    proeth:boardConclusionType "recommendation" .
case:Conclusion_2 a proeth-cases:EthicalConclusion ; rdfs:label "Board conclusion 2: not selectively" .
case:Conclusion_101 a proeth-cases:EthicalConclusion ; rdfs:label "Analytical conclusion 1: a reading" .

case:ResolutionPattern_9 a proeth-cases:ResolutionPattern ; rdfs:label "ResolutionPattern_9" ;
    skos:definition "Given the facts, the board concluded what it never said." ;
    proeth:resolutionKind "dissolution" ;
    proeth-cases:describesResolutionOf case:Conclusion_101 ;
    proeth-cases:concernsObligation case:Agent, case:Channel .
case:ResolutionPattern_2 a proeth-cases:ResolutionPattern ; rdfs:label "ResolutionPattern_2" ;
    proeth:resolutionKind "dissolution" ;
    proeth-cases:describesResolutionOf case:Conclusion_2 ;
    proeth-cases:concernsObligation case:Agent, case:Channel .
case:ResolutionPattern_1 a proeth-cases:ResolutionPattern ; rdfs:label "ResolutionPattern_1" ;
    proeth:resolutionKind "dissolution" ;
    proeth-cases:describesResolutionOf case:Conclusion_1 ;
    proeth-cases:concernsObligation case:Agent, case:Channel .

case:resolution_link_provenance_ResolutionPattern_9 a prov:Derivation ;
    rdfs:comment "source_field=boardtext; confidence=1.0; section=discussion" ;
    prov:value "Make it known that the drawings exist." ;
    prov:wasDerivedFrom case:Agent, case:Channel, case:ResolutionPattern_9 .
case:resolution_link_provenance_ResolutionPattern_2 a prov:Derivation ;
    rdfs:comment "source_field=boardtext; confidence=1.0; section=conclusion" ;
    prov:value "Make them available to all bidders." ;
    prov:wasDerivedFrom case:Agent, case:Channel, case:ResolutionPattern_2 .
case:resolution_link_provenance_ResolutionPattern_1 a prov:Derivation ;
    rdfs:comment "source_field=boardtext; confidence=1.0; section=conclusion" ;
    prov:value "Make it known that the drawings exist." ;
    prov:wasDerivedFrom case:Agent, case:Channel, case:ResolutionPattern_1 .
"""


def test_boundary_resolutions_group_a_pair_and_quote_the_board():
    """Three patterns that settle one pair make one card: the conclusions in
    order (Board before analytical), each distinct Board sentence once at the
    place of the first conclusion that records it, with its section, and no
    analysis account."""
    import rdflib
    g = rdflib.Graph()
    g.parse(data=_QUOTED_TTL, format="turtle")
    cards = svc._boundary_resolutions(g)
    assert len(cards) == 1
    card = cards[0]
    assert (card["kind"], card["first"], card["second"]) == ("dissolution", "Agent Duty", "Channel Duty")
    assert card["patterns"] == ["ResolutionPattern_1", "ResolutionPattern_2", "ResolutionPattern_9"]
    assert card["conclusions"] == [
        {"label": "Board conclusion 1: may say they exist", "type": "recommendation"},
        {"label": "Board conclusion 2: not selectively", "type": None},
        {"label": "Analytical conclusion 1: a reading", "type": None},
    ]
    assert card["quotes"] == [
        {"text": "Make it known that the drawings exist.", "section": "conclusion"},
        {"text": "Make them available to all bidders.", "section": "conclusion"},
    ]
    assert "never said" not in str(card)


def test_a_resolution_without_defeat_anchors_the_type_table_only():
    """With no resolved conflict, the principal resolution without defeat is the
    anchor: rows of every kind that share a duty type enter the type table with
    how the board resolved them, and no closest match is ranked."""
    case_data = {"conflicts": [], "resolution_pairs": [
        {"kind": "specification", "first": "Agent Duty", "second": "Reporting Duty",
         "first_type": "FaithfulAgentObligation", "second_type": "ReportingObligation",
         "patterns": ["ResolutionPattern_1"]}]}
    rows = [
        # The limited type prevails there over the applying type.
        _Row(40, "r", "a", [1, 0, 0], [0, 1, 0], winner_type="ReportingObligation",
             loser_type="FaithfulAgentObligation"),
        # The same pair, limited the same way.
        _Row(41, "a", "r", None, None, winner_type="FaithfulAgentObligation",
             loser_type="ReportingObligation", kind="specification"),
        # The applying type meets a different duty without conflict.
        _Row(42, "a", "c", None, None, winner_type="FaithfulAgentObligation",
             loser_type="CivicServiceObligation", kind="dissolution"),
        # No shared type.
        _Row(43, "x", "y", None, None, winner_type="SafetyObligation",
             loser_type="ObjectivityObligation", kind="dissolution"),
    ]
    band = _run(rows, case_data=case_data)
    assert band["anchor_kind"] == "specification" and band["rows"] == []
    tp = band["type_patterns"]
    assert tp["anchor_kind"] == "specification"
    got = [(t["case_id"], t["rank"], t["kind"], t["how"], t["relation"]) for t in tp["rows"]]
    assert got == [
        (41, 1, "specification", "A scope was limited", "Same tension, resolved the same way"),
        (40, 2, "override", "One duty prevailed", "Same tension, the other duty type gave way"),
        (42, 7, "dissolution", "No real conflict",
         "The applying type here meets a different duty there without conflict"),
    ]
    assert band["label"] == "Reporting Duty limited in scope, Agent Duty applies"


def test_rows_of_one_relation_text_sit_together():
    """A dissolution lists its duties in label order, so the side of a row or of
    the anchor that matched carries no role and must not split the rows of one
    relation text: the rank follows the roles that carry meaning, and within a
    rank the kind comes before the case."""
    case_data = {"conflicts": [], "resolution_pairs": [
        {"kind": "dissolution", "first": "Agent Duty", "second": "Monitoring Duty",
         "first_type": "FaithfulAgentObligation", "second_type": "MonitoringObligation",
         "patterns": ["ResolutionPattern_1"]}]}
    rows = [
        # Dissolutions with the shared type first, then second, in label order.
        _Row(70, "a", "r", None, None, winner_type="FaithfulAgentObligation",
             loser_type="ReportingObligation", kind="dissolution"),
        _Row(71, "c", "a", None, None, winner_type="CivicServiceObligation",
             loser_type="FaithfulAgentObligation", kind="dissolution"),
        # Directed rows: the shared type prevails, applies, then yields.
        _Row(72, "a", "p", [1, 0, 0], [0, 1, 0], winner_type="FaithfulAgentObligation",
             loser_type="PeerReviewObligation"),
        _Row(73, "a", "r", None, None, winner_type="FaithfulAgentObligation",
             loser_type="ReportingObligation", kind="specification"),
        _Row(74, "s", "a", [1, 0, 0], [0, 1, 0], winner_type="SafetyObligation",
             loser_type="FaithfulAgentObligation"),
        # The other anchor type, matched first there.
        _Row(75, "m", "q", [1, 0, 0], [0, 1, 0], winner_type="MonitoringObligation",
             loser_type="QualityObligation"),
    ]
    band = _run(rows, case_data=case_data)
    got = [(t["case_id"], t["rank"], t["relation"]) for t in band["type_patterns"]["rows"]]
    assert got == [
        (72, 3, "A duty type here prevails there, over a different duty"),
        (75, 3, "A duty type here prevails there, over a different duty"),
        (73, 3, "A duty type here applies there, against a different duty"),
        (74, 4, "A duty type here yields there, to a different duty"),
        (70, 7, "A duty type here also meets a different duty there without conflict"),
        (71, 7, "A duty type here also meets a different duty there without conflict"),
    ]


def test_resolutions_without_defeat_enter_no_closest_match():
    """A resolved conflict ranks only override rows; a specification row with
    the same duty types is listed in the type table alone."""
    rows = [
        _Row(50, "W", "L", [1, 0, 0], [0, 1, 0], **_SAME_TYPES),
        _Row(51, "W", "L", [1, 0, 0], [0, 1, 0], kind="specification", **_SAME_TYPES),
    ]
    band = _run(rows)
    assert [r["case_id"] for r in band["rows"]] == [50]
    assert [(t["case_id"], t["kind"]) for t in band["type_patterns"]["rows"]] == [
        (50, "override"), (51, "specification")]


def test_an_open_tension_anchors_when_nothing_is_resolved():
    case_data = {"conflicts": [], "resolution_pairs": [], "open_tensions": [
        {"kind": "open", "first": "Agent Duty", "second": "Civic Duty",
         "first_type": "FaithfulAgentObligation", "second_type": "CivicServiceObligation"}]}
    rows = [_Row(60, "c", "a", [1, 0, 0], [0, 1, 0], winner_type="CivicServiceObligation",
                 loser_type="FaithfulAgentObligation")]
    band = _run(rows, case_data=case_data)
    assert band["anchor_kind"] == "open" and band["rows"] == []
    assert [(t["rank"], t["relation"]) for t in band["type_patterns"]["rows"]] == [
        (1, "Same pair of duty types")]
