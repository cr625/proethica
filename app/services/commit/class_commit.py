"""
Class-commit mixin for OntServeCommitService.

_commit_classes_to_intermediate and its two helpers (_cite_discovering_cases,
_accumulate_class_context), plus the three class constants the class-commit
path owns (_PROV_PROP_KEYS, _CLASS_ROUTING_KEYS, _CORE_CLASS_FIELDS).
OntServeCommitService inherits ClassCommitMixin, so its methods are called as
self._method(...).

_PROV_PROP_KEYS is also read by EmitterMixin's _add_individual_properties
(ttl_emitters.py) via self._PROV_PROP_KEYS; that resolves through the
instance's MRO regardless of which mixin declares the constant.

rdflib namespace constants are redeclared locally rather than imported back
from ontserve_commit_service.py (which imports this module for the mixin),
to avoid a circular import; Namespace equality is string-based so this has
no behavioral effect.
"""

import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Tuple

from rdflib import Graph, Namespace, URIRef, Literal, RDF, RDFS, OWL, XSD
from rdflib.namespace import SKOS, DCTERMS

from app.services.commit import naming
from app.services.commit.match_policy import linked_existing_class, matched_local_name
from app.services.extraction.schemas import CATEGORY_TO_ONTOLOGY_IRI

logger = logging.getLogger(__name__)

# Namespaces (see ontserve_commit_service.py module docstring for the shared definitions).
PROETHICA = Namespace("http://proethica.org/ontology/intermediate#")
PROETHICA_CORE = Namespace("http://proethica.org/ontology/core#")
BFO = Namespace("http://purl.obolibrary.org/obo/BFO_")
IAO = Namespace("http://purl.obolibrary.org/obo/IAO_")
PROV = Namespace("http://www.w3.org/ns/prov#")
PROETHICA_PROV = Namespace("http://proethica.org/provenance#")


class ClassCommitMixin:
    """Commit new/rediscovered classes to proethica-intermediate-extended.ttl."""

    def _commit_classes_to_intermediate(self, classes: List[Tuple[Any, Dict]]) -> Dict[str, Any]:
        """
        Commit new classes to proethica-intermediate-extended.ttl.

        This creates a supplemental file that can be imported by proethica-intermediate.ttl
        to avoid making the main file unwieldy.
        """
        try:
            extracted_file = self.ontologies_dir / "proethica-intermediate-extended.ttl"

            # Load existing graph or create new one
            g = Graph()
            if extracted_file.exists():
                g.parse(extracted_file, format='turtle')
            scope_notes_on_load = set(g.triples((None, SKOS.scopeNote, None)))

            # Bind namespaces
            g.bind("proeth", PROETHICA)
            g.bind("proeth-core", PROETHICA_CORE)
            g.bind("bfo", BFO)
            g.bind("iao", IAO)
            g.bind("prov", PROV)
            g.bind("skos", SKOS)
            g.bind("dcterms", DCTERMS)

            # Define provenance namespace
            PROETHICA_PROV = Namespace("http://proethica.org/provenance#")
            g.bind("proeth-prov", PROETHICA_PROV)

            count = 0
            linked_existing = 0
            declined_accumulations = 0
            for entity, rdf_data in classes:
                # Use entity attributes directly
                label = entity.entity_label or 'UnknownClass'
                # Sanitize label -> URI local-name via the shared allowlist (drops spaces, hyphens, and
                # all punctuation; see naming.safe_local_name for why a denylist was the wrong shape here).
                safe_label = naming.safe_local_name(label)
                # Category-aware disambiguation: never mint a class IRI that the
                # immutable base reserves for a disjoint category (e.g. a Principle
                # onto proeth:CompetenceSelfAssessmentCapability, a base Capability).
                category = self._get_concept_category(entity)
                safe_label = self._category_safe_class_local(safe_label, category)
                safe_label, label = naming.enforce_role_suffix(safe_label, label, category)
                class_uri = PROETHICA[safe_label]

                # Base-residence rule: do NOT copy a class that already lives in the curated
                # base (core / intermediate) into the extended store. A discovered class
                # matched to such a class (matchesExisting) belongs in the base, not here;
                # re-declaring it would produce a subClassOf-self loop (the resolver points the
                # parent at the matched class, which is this IRI itself -- e.g.
                # SafetyObligation subClassOf SafetyObligation). The case references the
                # existing IRI through its import. Only genuinely-new classes reach extended.
                if self._base_core_category(safe_label) is not None:
                    logger.info(
                        "Class %s already in the curated base (core/intermediate); "
                        "not copying to the extended store.", safe_label)
                    continue

                # A row the matcher LINKED to an existing class (base or extended)
                # at or above the link threshold is reuse, not a mint: a row that
                # matched SafetyObligation at 0.95 ("the same concept") must not
                # mint PublicSafetyObligation as its subclass. The
                # case individuals reach the matched class through honoring; the
                # class channel adds nothing. A row matched to ITS OWN IRI is a
                # re-discovery and takes the accumulate path below. Honoring declines a
                # matched local name the URI sanitizer would change (a concepts# match
                # such as Conflict_of_Interest_Avoidance) and keeps the minted type, so
                # such a link must not skip the mint: the individuals would carry a type
                # that no ontology declares.
                linked = linked_existing_class(rdf_data, self._match_link_threshold())
                if (linked is not None and naming.safe_local_name(linked) == linked
                        and naming.safe_local_name(linked).lower() != safe_label.lower()):
                    logger.info(
                        "Class %s: row linked to existing class %s at or above the "
                        "link threshold %.2f; not minting.",
                        safe_label, linked, self._match_link_threshold())
                    linked_existing += 1
                    continue

                # Check if class already exists
                if (class_uri, RDF.type, OWL.Class) in g:
                    # A row whose match decision CONSIDERED this very class and
                    # declined it (matches_existing false, matched_uri = this IRI)
                    # must not accumulate case context onto it: the extraction
                    # said the concepts differ, and the IRI collision is a label
                    # collision (for example a procurement concept whose label
                    # collides with RegulatoryComplianceObligation, a class the
                    # model declined to match).
                    md = (rdf_data or {}).get('match_decision')
                    if (isinstance(md, dict) and md.get('matches_existing') is False
                            and naming.safe_local_name(
                                matched_local_name(md.get('matched_uri'))).lower() == safe_label.lower()):
                        logger.warning(
                            "Class %s: the extraction declined to match this existing "
                            "class; not accumulating case context onto it.", safe_label)
                        declined_accumulations += 1
                        continue
                    # Accumulate: add new case's discoveredInCase and case citation
                    self._accumulate_class_context(g, class_uri, entity, rdf_data, PROETHICA_PROV)
                    # Reconcile subClassOf parents a prior commit may be missing --
                    # notably the occupational archetype on role classes minted
                    # before the resolver was wired. GATED on core-category
                    # agreement: the parents
                    # come from THIS extraction's category fields, so a
                    # re-discovery of the same label under a different concept
                    # category would otherwise add a second subClassOf into a
                    # disjoint core branch, making every case that loads the
                    # extended store Pellet-inconsistent. The existing chain is
                    # trusted over the incoming category claim.
                    # A class whose parent set was curated (proeth-prov:parentsCurated)
                    # keeps it as curated.
                    if (class_uri, PROETHICA_PROV.parentsCurated, None) in g:
                        continue
                    existing_cat = self._graph_core_category(g, class_uri)
                    existing_parents = set(g.objects(class_uri, RDFS.subClassOf))
                    for sc_uri in self._resolve_subclass_uris(entity, rdf_data):
                        parent_cat = self._core_category_of_iri(sc_uri)
                        if existing_cat and parent_cat and parent_cat != existing_cat:
                            logger.warning(
                                "cross-category subClassOf VETOED on %s: existing "
                                "chain -> %s, incoming parent %s -> %s "
                                "(re-discovery under a different category)",
                                class_uri, existing_cat, sc_uri, parent_cat)
                            continue
                        # A bare core parent is implied once the existing chain
                        # reaches the same core class (a re-discovery without a
                        # category value falls back to it).
                        if (existing_parents and existing_cat
                                and str(sc_uri) == f'{PROETHICA_CORE}{existing_cat}'):
                            continue
                        # Occupational gate for roles: one occupational parent, and
                        # none across the ProfessionalRole/ParticipantRole disjointness
                        # (ExpertWitnessRole and AdvocacyRole stood on both sides).
                        blocking = self._occupational_axis_conflict(sc_uri, existing_parents)
                        if blocking is not None:
                            logger.warning(
                                "occupational subClassOf VETOED on %s: already parented "
                                "under %s, incoming %s", class_uri, blocking, sc_uri)
                            continue
                        # Archetype-axis gate: one archetype
                        # parent per class on a single-archetype axis. The core-
                        # category veto above cannot see this (every state
                        # archetype chains to core:State), so without the gate a
                        # state class can accumulate several archetype parents.
                        blocking = self._archetype_axis_conflict(sc_uri, existing_parents)
                        if blocking is not None:
                            logger.warning(
                                "archetype-axis subClassOf VETOED on %s: already "
                                "parented under %s, incoming archetype %s "
                                "(one archetype parent per class on this axis)",
                                class_uri, blocking, sc_uri)
                            continue
                        if (class_uri, RDFS.subClassOf, URIRef(sc_uri)) not in g:
                            g.add((class_uri, RDFS.subClassOf, URIRef(sc_uri)))
                            existing_parents.add(URIRef(sc_uri))
                    continue

                # Add class triple. Normalize an extractor-vintage CamelCase label to
                # the spaced form the canonical intermediate uses ('DesignCapability' ->
                # 'Design Capability'), with the en language tag (a verbatim CamelCase
                # label renders unsplit in the hierarchy).
                g.add((class_uri, RDF.type, OWL.Class))
                disp = label
                if disp and ' ' not in disp and any(c.isupper() for c in disp[1:]):
                    disp = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', disp)
                    disp = re.sub(r'(?<=[A-Z])(?=[A-Z][a-z])', ' ', disp)
                g.add((class_uri, RDFS.label, Literal(disp, lang='en')))

                # Definitions: rdfs:comment + skos:definition from the primary
                # definition only, via the shared serializer that the individual
                # path also calls (single source of truth for the choice of the
                # primary). A class carries its own definition and no scope note,
                # so the alternates of the row are not committed. A class minted
                # under a reference-sheet IRI takes the SHEET definition because
                # the sheet text defines the reusable kind, while the row's text
                # describes one case.
                sheet_definition = self._reference_sheet_definition(safe_label, label)
                if sheet_definition:
                    g.add((class_uri, RDFS.comment, Literal(sheet_definition)))
                    g.add((class_uri, SKOS.definition, Literal(sheet_definition)))
                    logger.info("Class %s minted under a reference-sheet IRI; sheet definition used.",
                                safe_label)
                else:
                    self._emit_definitions(g, class_uri, entity, rdf_data, scope_notes=False)

                # XAI: persist the matcher's type/match decision as annotation
                # provenance (which canonical class, confidence, rationale).
                self._emit_match_decision(g, class_uri, rdf_data, PROETHICA_PROV)

                # Add subclass relationship using CATEGORY_TO_ONTOLOGY_IRI when
                # category info is available, otherwise fall back to core class.
                subclass_uris = self._resolve_subclass_uris(entity, rdf_data)
                for sc_uri in subclass_uris:
                    g.add((class_uri, RDFS.subClassOf, URIRef(sc_uri)))

                # Provenance from rdf_json_ld, via the shared serializer (single
                # source of truth with the individual path).
                if rdf_data and 'properties' in rdf_data:
                    self._emit_provenance(g, class_uri, rdf_data)
                    props = rdf_data['properties']

                    # Case citation: dcterms:source <case ontology IRI> per
                    # discovering case (class path only -- an individual inside
                    # its own case TTL would be self-citation).
                    self._cite_discovering_cases(g, class_uri, props)

                    # Domain properties: everything the class card displays beyond the
                    # provenance keys handled above (e.g. valueBasis, textReferences,
                    # confidence). Emit each remaining key as a literal,
                    # mirroring the individual generic path (same naming.camelCase predicate
                    # convention) so the class round-trips.
                    for prop_name, prop_values in props.items():
                        if prop_name in self._PROV_PROP_KEYS:
                            continue
                        values = prop_values if isinstance(prop_values, list) else [prop_values]
                        safe_prop = naming.camelCase(prop_name)
                        # Routing inputs (principleCategory, obligationType,
                        # stateCategory, ...) are consumed by the subClassOf/type
                        # routing and must not leak as class literals, as in the
                        # individual loop: the shapes declare them not stored as a
                        # literal.
                        if safe_prop in self._CLASS_ROUTING_KEYS:
                            continue
                        # The four role definitional fields are DECLARED as core#
                        # annotation properties (and the SHACL shapes point at core:
                        # paths); the generic intermediate# emission would leave the
                        # declared properties dataless and the emitted predicates
                        # undeclared.
                        if safe_prop in self._CORE_CLASS_FIELDS:
                            prop_uri = PROETHICA_CORE[safe_prop]
                        else:
                            prop_uri = PROETHICA[safe_prop]
                        for value in values:
                            if value not in (None, '', [], {}):
                                if safe_prop == 'confidence':
                                    g.add((class_uri, prop_uri, naming.confidence_literal(value)))
                                    continue
                                lit = value if isinstance(value, (str, int, float, bool)) else str(value)
                                g.add((class_uri, prop_uri, Literal(lit)))
                else:
                    # Fallback to basic provenance if rdf_data not available
                    g.add((class_uri, PROV.generatedAtTime, Literal(datetime.utcnow())))
                    g.add((class_uri, PROV.wasGeneratedBy, Literal("ProEthica Extraction")))

                # IAO document references
                if entity.iao_document_uri:
                    g.add((class_uri, DCTERMS.references, URIRef(entity.iao_document_uri)))
                    if entity.iao_document_label:
                        g.add((class_uri, PROETHICA_PROV.documentReference, Literal(entity.iao_document_label)))
                if entity.cited_by_role:
                    g.add((class_uri, PROETHICA_PROV.citedByRole, Literal(entity.cited_by_role)))
                if entity.available_to_role:
                    g.add((class_uri, PROETHICA_PROV.availableToRole, Literal(entity.available_to_role)))

                # Specific extraction model attribution
                if entity.extraction_model:
                    g.add((class_uri, PROV.wasAttributedTo, Literal(entity.extraction_model)))

                count += 1

            # Save the graph. A class carries its definition and no scope note, so
            # a scope note that this commit added is withheld whichever step added
            # it; the notes the file held when it was read stay.
            self._withhold_added_scope_notes(g, scope_notes_on_load)
            naming.sanitize_graph_literals(g)
            g.serialize(destination=extracted_file, format='turtle')
            logger.info(f"Committed {count} classes to {extracted_file}")

            # Update proethica-intermediate.ttl to import this file if not already
            self._ensure_import_statement()

            return {'count': count, 'file': str(extracted_file),
                    'linked_existing': linked_existing,
                    'declined_accumulations': declined_accumulations}

        except Exception as e:
            logger.error(f"Error committing classes: {e}")
            return {'count': 0, 'error': str(e)}

    # Archetype axes on which an extended-store class carries ONE parent.
    # Keyed by the CATEGORY_TO_ONTOLOGY_IRI map whose values form
    # the axis; the state archetypes are the nine content kinds (RiskState,
    # EpistemicState, ...), all subClassOf core:State, so only this gate keeps a
    # re-discovery under a different kind from stacking a second parent.
    # Principles carry one of the four principle kinds, constraints one of the ten
    # closed boundary types, roles one of the four relational archetypes (the roles map
    # holds the relational axis only; the occupational axis has its own gate below).
    _SINGLE_ARCHETYPE_AXES = ('states', 'principles', 'constraints', 'roles')
    # The obligation categories form two such axes: the content kind of the duty
    # (disclosure, safety, competence, confidentiality, reporting, collegial,
    # attribution) and the source of its bindingness (legal, ethical), so a duty
    # class carries at most one parent from each. Without this gate a class took
    # one more kind from every case that re-discovered it.
    _OBLIGATION_SOURCE_KEYS = ('legal', 'ethical')

    @classmethod
    def _single_parent_axes(cls) -> list:
        """The member-IRI sets of the axes on which a class carries one parent."""
        axes = [set(CATEGORY_TO_ONTOLOGY_IRI.get(axis, {}).values())
                for axis in cls._SINGLE_ARCHETYPE_AXES]
        obligations = CATEGORY_TO_ONTOLOGY_IRI.get('obligations', {})
        axes.append({iri for key, iri in obligations.items()
                     if key not in cls._OBLIGATION_SOURCE_KEYS})
        axes.append({iri for key, iri in obligations.items()
                     if key in cls._OBLIGATION_SOURCE_KEYS})
        return [members for members in axes if members]

    def _archetype_axis_conflict(self, incoming_parent, existing_parents) -> "str | None":
        """The existing parent that blocks ``incoming_parent`` on a single-
        archetype axis, or None when the incoming parent is admissible (not on
        a gated axis, already present, or the first archetype on its axis)."""
        incoming = str(incoming_parent)
        existing = {str(p) for p in existing_parents}
        if incoming in existing:
            return None
        for members in self._single_parent_axes():
            if incoming in members:
                prior = sorted(existing & members)
                if prior:
                    return prior[0]
        return None

    def _occupational_axis_conflict(self, incoming_parent, existing_parents) -> "str | None":
        """The existing parent that blocks ``incoming_parent`` on the occupational
        axis of roles, or None. A parent on the other side of the ProfessionalRole/
        ParticipantRole disjointness always blocks; a second occupational parent
        (one that is not a relational archetype) blocks too."""
        def local(iri):
            return str(iri).split('#')[-1].split('/')[-1]
        index = self._base_ontology_index
        incoming = str(incoming_parent)
        side_in = index.occupational_side(local(incoming))
        if side_in is None:
            return None
        relational = set(CATEGORY_TO_ONTOLOGY_IRI.get('roles', {}).values())
        for parent in sorted(str(p) for p in existing_parents):
            if parent == incoming:
                return None
        for parent in sorted(str(p) for p in existing_parents):
            side = index.occupational_side(local(parent))
            if side is None:
                continue
            if side != side_in:
                return parent
            if incoming not in relational and parent not in relational:
                return parent
        return None

    # Per-instance override of the reference-sheet directory (tests); None uses
    # the active domain's sheet (REFERENCE_SHEET_DIR or the domain config).
    reference_sheet_dir = None

    def _reference_sheet_definition(self, local_name: str, label: str) -> "str | None":
        """The reference sheet's definition for a class minted under one of its
        canonical IRIs (keyed by IRI local-name or label), or None when the sheet
        is unavailable or does not list the class."""
        try:
            from app.services.extraction.reference_sheet import get_sheet
            sheet = get_sheet(getattr(self, 'reference_sheet_dir', None))
        except Exception as e:  # noqa: BLE001 - no sheet configured on this host
            logger.info("Reference sheet unavailable (%s); minted classes keep the row definition.", e)
            return None
        return sheet.definition_for(local_name) or sheet.definition_for(label)

    @staticmethod
    def _withhold_added_scope_notes(g: Graph, scope_notes_on_load: set) -> int:
        """Remove every skos:scopeNote the graph gained since it was read and
        return their number. The class commit writes no scope note; this holds
        the rule at the one place the extended ontology is saved."""
        added = [t for t in g.triples((None, SKOS.scopeNote, None))
                 if t not in scope_notes_on_load]
        for triple in added:
            g.remove(triple)
        if added:
            logger.warning(
                "Class commit: withheld %d scope note(s) from the extended ontology: %s",
                len(added), ", ".join(sorted({str(s).rsplit('#', 1)[-1] for s, _, _ in added})))
        return len(added)

    def _cite_discovering_cases(self, g: Graph, class_uri: URIRef, props: Dict) -> None:
        """Emit one dcterms:source case citation per discoveredInCase value
        (falling back to firstDiscoveredInCase), deduplicated against the graph."""
        case_ids = props.get('discoveredInCase') or props.get('firstDiscoveredInCase') or []
        if not isinstance(case_ids, list):
            case_ids = [case_ids]
        for case_id_val in case_ids:
            try:
                source = naming.case_ontology_iri(case_id_val)
            except (TypeError, ValueError):
                continue
            if (class_uri, DCTERMS.source, source) not in g:
                g.add((class_uri, DCTERMS.source, source))

    def _accumulate_class_context(self, g: Graph, class_uri: URIRef,
                                     entity, rdf_data: Dict,
                                     PROETHICA_PROV: Namespace) -> None:
        """
        When a class already exists in the extended TTL, record the new case on it
        rather than skipping entirely.

        Adds:
        - proeth-prov:discoveredInCase (new case ID, if not already present)
        - dcterms:source citing each discovering case (if not already present)

        The definition and comment of the class stay as they are; the row's
        definition is not added to the class, as a scope note or otherwise.
        """
        props = (rdf_data or {}).get('properties', {})

        # Add discoveredInCase if not already present for this case
        case_ids_in_props = props.get('discoveredInCase', [])
        if not case_ids_in_props and props.get('firstDiscoveredInCase'):
            case_ids_in_props = props['firstDiscoveredInCase']

        for case_id_val in case_ids_in_props:
            case_literal = Literal(int(case_id_val), datatype=XSD.integer)
            if (class_uri, PROETHICA_PROV.discoveredInCase, case_literal) not in g:
                g.add((class_uri, PROETHICA_PROV.discoveredInCase, case_literal))
                logger.info(f"Class {entity.entity_label}: added discoveredInCase {case_id_val}")
        # Re-discovery extends the extensional grounding: cite the new case too.
        self._cite_discovering_cases(g, class_uri, props)

    # Provenance keys handled by _emit_provenance as typed prov:/proeth-prov:
    # triples. The generic property loops (class and individual) skip these so
    # they are not also emitted as untyped proeth: literals.
    _PROV_PROP_KEYS = frozenset({
        'generatedAtTime', 'wasAttributedTo', 'wasGeneratedBy',
        'firstDiscoveredInCase', 'firstDiscoveredAt', 'discoveredInCase',
        'discoveredInSection', 'discoveredInStep', 'sourceText',
    })

    # Routing inputs and commit-resolved carrier fields the CLASS path must not
    # store as literals. The shapes declare the routing inputs "a routing input,
    # not stored as a literal" (the typing they drive is the subClassOf/rdf:type
    # routing); the carrier fields (e.g. derivedFromPrinciple,
    # principleTransformation) resolve via the dedicated edge passes instead. The individual path applies
    # its own skip inline (roleCategory/roleKind + endswith('Class') + RELATION
    # classification); this is the class-path counterpart, covering every
    # class-minting component.
    _CLASS_ROUTING_KEYS = frozenset({
        'roleCategory', 'roleKind', 'principleCategory', 'obligationType',
        'derivedFromPrinciple', 'stateCategory', 'obligationActivation',
        'actionConstraints', 'activationConditions', 'terminationConditions',
        'principleTransformation', 'resourceCategory',
        'sourceKind',  # shape-path alias for resourceCategory (never emitted by the current schema)
        'capabilityKind', 'constraintType', 'boundaryType', 'eventType',
    })

    # Class-level definitional fields declared in the CORE namespace
    # (proethica-core annotation properties; the SHACL definition shapes point
    # at core: paths). Emitted under PROETHICA_CORE so declaration, shape, and
    # data agree.
    _CORE_CLASS_FIELDS = frozenset({
        'distinguishingFeatures', 'professionalScope',
        'typicalQualifications', 'associatedVirtues',
    })
