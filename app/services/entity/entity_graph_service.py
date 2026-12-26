"""
Entity Graph and Q&C Extraction Service

Extracted from app/routes/scenario_pipeline/step4/qc_extraction.py (Phase 4b).
Provides:
- Entity graph construction for D3.js visualization
- Q-C flow data for Sankey visualization
- Question & conclusion extraction with entity tagging
- Cross-section synthesis coordination
"""

import logging
import re
import uuid
from datetime import datetime
from itertools import chain
from typing import Dict, List, Tuple

from app.models import Document, TemporaryRDFStorage, ExtractionPrompt, db
from app.services.entity.temporal_labels import reviewed_display_labels
from app.services.step4_synthesis.qc_entity_storage import make_question_storage, make_conclusion_storage
from app.utils.llm_utils import get_llm_client

from app.services.step4_synthesis.question_analyzer import QuestionAnalyzer
from app.services.step4_synthesis.qc_refs import is_board_record
from app.services.step4_synthesis.conclusion_analyzer import ConclusionAnalyzer
from app.services.step4_synthesis.question_conclusion_linker import QuestionConclusionLinker

logger = logging.getLogger(__name__)


# Entity type to pass mapping (shared by graph and flow builders)
TYPE_TO_PASS = {
    'roles': 1, 'states': 1, 'resources': 1,
    'principles': 2, 'obligations': 2, 'constraints': 2, 'capabilities': 2,
    'temporal_dynamics_enhanced': 3, 'actions': 3, 'events': 3,
    'code_provision_reference': 4, 'ethical_question': 4, 'ethical_conclusion': 4
}

# Entity type colors - matches docs/concepts/color-scheme.md.
# The nine concept colours come from the canonical map (app/concept_meta.py);
# the extra keys below are synthesis/temporal node types specific to this graph.
from app.concept_meta import CONCEPT_COLORS
TYPE_COLORS = {
    **CONCEPT_COLORS,
    'temporal_dynamics_enhanced': '#14b8a6',  # Teal - Pass 3 Temporal
    'code_provision_reference': '#6c757d',     # Gray - Step 4 Synthesis
    'ethical_question': '#0dcaf0',             # Cyan - Step 4 Synthesis
    'ethical_conclusion': '#198754',           # Green - Step 4 Synthesis
}


# Namespaces whose object properties render as graph edges. Class-level and
# annotation triples are excluded naturally: their endpoints' labels are not in
# the node map.
_GRAPH_EDGE_NS = (
    "http://proethica.org/ontology/core#",
    "http://proethica.org/ontology/intermediate#",
    "http://proethica.org/ontology/cases#",
    "http://purl.org/dc/terms/",
)


def _add_committed_graph_edges(case_id: int, nodes: list, edges: list, label_to_node: dict, entities=()) -> int:
    """Edges, parties and duties from the committed case graph.

    The temp-JSON 'relationships' arrays are a legacy format the
    fresh-architecture extraction rarely populates: on their own they leave
    most nodes unconnected, and with the tab's Hide-unconnected default most
    entities would be invisible. The committed case graph carries
    the authoritative object-property layer between individuals, so it is the
    primary edge source; the JSON path remains for uncommitted cases.

    Agents (the case's parties) are minted at commit and have no temp rows, so
    they are added here as nodes; without them the tab would show no parties.

    Raises FileNotFoundError when the case has no committed TTL (caller treats
    that as the uncommitted-case state and keeps JSON-derived edges only).
    """
    from rdflib import Namespace, RDF, RDFS, SKOS, URIRef
    from app.services.entity.committed_case_graph import load_case_graph
    g = load_case_graph(case_id)

    core_agent = URIRef("http://proethica.org/ontology/core#Agent")
    # PublicInterest is a subclass of Agent. The case graph may assert
    # only that narrower type for the party owed a duty of protection.
    public = URIRef("http://proethica.org/ontology/intermediate#PublicInterest")
    deliberative = URIRef("http://proethica.org/ontology/cases#DeliberativeBody")
    existing_uris = {n.get('entity_uri') for n in nodes}
    for s in chain(g.subjects(RDF.type, core_agent), g.subjects(RDF.type, public),
                   g.subjects(RDF.type, deliberative)):
        if str(s) in existing_uris:
            continue
        existing_uris.add(str(s))
        # Resolve by URI. The opinion author and a board in the facts may
        # share a label. Index comments can contain process information.
        definition = str(g.value(s, SKOS.definition) or '').strip()
        if not definition and (s, RDF.type, deliberative) in g:
            definition = "The Board evaluates the conduct described in the case and issues the ethics opinion."
        lbl = g.value(s, RDFS.label)
        label = str(lbl) if lbl else str(s).rsplit('#', 1)[-1].replace('_', ' ')
        key = label.lower()
        node_id = f"agent_{str(s).rsplit('#', 1)[-1]}"
        nodes.append({
            'id': node_id,
            'db_id': 0,
            'type': 'agents',
            'entity_type': 'Agent',
            'label': label,
            'definition': definition or 'Case participant',
            'pass': 1,
            'section': 'committed',
            'color': '#f59e0b',
            'is_published': True,
            'is_selected': False,
            'agent': None,
            'temporal_marker': None,
            'entity_uri': str(s),
        })
        label_to_node.setdefault(key, node_id)
        label_to_node.setdefault(key.replace(' ', '_'), node_id)

    # A reviewed duty can originate in OntServe, without an extraction row.
    # Include the duty and its stated exceptions. Use the case URI throughout
    # so another party's similarly named duty cannot inherit these edges.
    core = Namespace("http://proethica.org/ontology/core#")
    case_prefix = f"http://proethica.org/ontology/case/{case_id}#"
    committed_nodes = {}

    def add_committed(term, category, color, phase):
        uri = str(term)
        if uri in existing_uris or not uri.startswith(case_prefix):
            return False
        label = g.value(term, RDFS.label)
        definition = g.value(term, SKOS.definition) or g.value(term, RDFS.comment)
        if not label or not definition:
            return False
        existing_uris.add(uri)
        key = f"{category}_committed_{uri[len(case_prefix):]}"
        committed_nodes[uri] = key
        nodes.append({
            'id': key, 'db_id': 0, 'type': category, 'entity_type': category.title(),
            'label': str(label), 'definition': str(definition), 'pass': phase,
            'section': 'committed', 'color': color, 'is_published': True,
            'is_selected': False, 'agent': None, 'temporal_marker': None,
            'entity_uri': uri,
        })
        return True

    for duty in g.subjects(RDF.type, core.Obligation):
        if not any(str(party).startswith(case_prefix) for party in g.objects(duty, core.obligatedParty)):
            continue
        # A working duty can still depend on a condition held only in OntServe.
        add_committed(duty, 'obligations', '#ef4444', 2)
        if not str(duty).startswith(case_prefix) or str(duty) not in existing_uris:
            continue
        for condition in g.objects(duty, core.defeasibleUnder):
            if (condition, RDF.type, core.State) in g:
                add_committed(condition, 'states', '#8b5cf6', 1)

    # Distinct individuals may have the same title. A single individual
    # can also appear in two categories, e.g. a state and a capability.
    # Preserve both views and use the relationship to choose its endpoint.
    by_label = {}
    temporal_by_label = {}
    temporal_types = {'events': core.Event, 'actions': core.Action}
    typed_endpoints = {}
    for node in nodes:
        if node.get('entity_uri'):
            by_uri = by_label.setdefault(node['label'].lower(), {})
            by_uri.setdefault(node['entity_uri'], []).append(node)
            if node.get('type') in ('canonical_decision_point', 'constraints', 'agents'):
                key = (node['type'], node['entity_uri'])
                typed_endpoints.setdefault(key, []).append(node['id'])
        elif node.get('entity_type') in temporal_types:
            key = (node['label'].lower(), temporal_types[node['entity_type']])
            temporal_by_label.setdefault(key, []).append(node['id'])

    # The committed graph has one appliesTo triple per individual. The
    # original provision can cite one or both of its categories.
    references = {}
    decision_agents = {}
    for entity in entities:
        if entity.extraction_type == 'canonical_decision_point' and isinstance(entity.rdf_json_ld, dict):
            agents = entity.rdf_json_ld.get('decision_maker_uris')
            if isinstance(agents, list) and all(isinstance(uri, str) for uri in agents):
                decision_agents[entity.entity_uri] = set(agents)
        if entity.extraction_type != 'code_provision_reference':
            continue
        data = entity.rdf_json_ld
        if not isinstance(data, dict) or not isinstance(data.get('appliesTo'), list):
            continue
        for ref in data['appliesTo']:
            if (isinstance(ref, dict) and isinstance(ref.get('entity_type'), str)
                    and isinstance(ref.get('entity_label'), str)):
                key = (f'code_provision_reference_{entity.id}', ref['entity_label'].lower())
                references.setdefault(key, set()).add(ref['entity_type'].lower())

    source_types = {
        'possessedBy': 'capabilities', 'availableTo': 'resources',
        'affects': 'states', 'activatesObligation': 'states', 'activatedByEvent': 'states',
        'employedBy': 'roles', 'heldBy': 'case_documents',
    }
    target_types = {
        'requiresCapability': 'capabilities', 'hasRole': 'roles',
        'initiates': 'states', 'usesDocument': 'case_documents',
    }

    def endpoints(term, label, kind, provision=None):
        if str(term) in committed_nodes:
            return [committed_nodes[str(term)]]
        key = str(label).lower()
        by_uri = by_label.get(key, {})
        candidates = by_uri.get(str(term), [])
        # A temporal row may lack a URI and share its title with a state.
        # Resolve the event or action by its committed type before falling
        # back to the last row indexed under that title.
        if not candidates and by_uri:
            matches = [node_id for rdf_type in g.objects(term, RDF.type)
                       for node_id in temporal_by_label.get((key, rdf_type), ())]
            if matches:
                return matches if len(matches) == 1 else []
        if not candidates and any(uri in committed_nodes for uri in by_uri):
            return []
        if len(by_uri) > 1 and not candidates:
            return []
        if len(candidates) == 1:
            # A citation without a URI can share its label with the resource.
            # Keep a committed edge on the resource regardless of query order.
            return [candidates[0]['id']]
        if len(by_uri) == 1:
            # Older document rows can share the state IRI even when the
            # committed document has its own IRI and the same title.
            candidates = next(iter(by_uri.values()))
        if len(candidates) < 2:
            return [label_to_node.get(key)]
        typed = {n['type']: n['id'] for n in sorted(candidates, key=lambda n: n['db_id'])}
        if kind in typed:
            return [typed[kind]]
        if provision:
            selected = references.get((provision, key), set())
            matches = [i for t, i in typed.items()
                       if t in selected or ('capability' if t == 'capabilities' else t.removesuffix('s')) in selected]
            if matches:
                return matches
        return [max(candidates, key=lambda n: n['db_id'])['id']]

    existing = {(e['source'], e['target'], e['type']) for e in edges}
    added = 0

    def add_edge(sid, tid, etype):
        nonlocal added
        key = (sid, tid, etype)
        if not sid or not tid or sid == tid or key in existing:
            return
        existing.add(key)
        edges.append({
            'id': f'gedge_{added}',
            'source': sid,
            'target': tid,
            'type': etype,
            'weight': 1.0,
        })
        added += 1

    for s, p, o in g:
        ps = str(p)
        if not ps.startswith(_GRAPH_EDGE_NS) or not isinstance(o, URIRef):
            continue
        if ps == 'http://proethica.org/ontology/cases#decidedByAgent' and str(s) in decision_agents:
            # A joint display label cannot identify either individual. Require
            # agreement between the decision record and the committed triples.
            sources = typed_endpoints.get(('canonical_decision_point', str(s)), ())
            targets = typed_endpoints.get(('agents', str(o)), ())
            if len(sources) == len(targets) == 1 and str(o) in decision_agents[str(s)]:
                add_edge(sources[0], targets[0], 'decided_by')
            continue
        if ps == 'http://proethica.org/ontology/cases#involvesConstraint':
            # The ontology labels a decision "DP3" while the reader uses its
            # reviewed title. Match the two case URIs and preserve any focus
            # edge that already displays the same constraint.
            sources = typed_endpoints.get(('canonical_decision_point', str(s)), ())
            targets = typed_endpoints.get(('constraints', str(o)), ())
            if len(sources) == len(targets) == 1:
                sid, tid = sources[0], targets[0]
                if (sid, tid, 'focuses_on') not in existing and (sid, tid, 'involvesConstraint') not in existing:
                    add_edge(sid, tid, 'involves_constraint')
            continue
        s_l = g.value(s, RDFS.label)
        o_l = g.value(o, RDFS.label)
        if s_l is None or o_l is None:
            continue
        etype = ps.rsplit('#', 1)[-1].rsplit('/', 1)[-1]
        for sid in endpoints(s, s_l, source_types.get(etype)):
            provision = sid if etype == 'appliesTo' else None
            for tid in endpoints(o, o_l, target_types.get(etype), provision):
                add_edge(sid, tid, etype)
    return added




def _add_analysis_product_edges(case_id: int, entities: list, edges: list, label_to_node: dict) -> int:
    """Edges for the Step-4 analysis products from their OWN reference fields.

    question_emergence/resolution_pattern/canonical_decision_point carry their
    links in JSON (question_uri, conclusion_uri, answers_questions,
    addresses_questions, obligation/role labels) using the case-N#Qn/#Cn
    convention. Without this pass those nodes render edgeless."""
    q_rows = [e for e in entities if e.extraction_type == 'ethical_question']
    c_rows = [e for e in entities if e.extraction_type == 'ethical_conclusion']
    ref_map = {}
    for i, e in enumerate(q_rows, 1):
        ref_map[f"case-{case_id}#Q{i}"] = f"ethical_question_{e.id}"
    for i, e in enumerate(c_rows, 1):
        ref_map[f"case-{case_id}#C{i}"] = f"ethical_conclusion_{e.id}"

    def node_for(ref):
        if not ref or not isinstance(ref, str):
            return None
        if ref in ref_map:
            return ref_map[ref]
        frag = ref.rsplit('#', 1)[-1]
        return (label_to_node.get(frag.replace('_', ' ').lower())
                or label_to_node.get(frag.lower()))

    # A decision may concern several entities, including a constraint or
    # a state. Only resolve references within this case and category.
    focus_types = {'obligations', 'constraints', 'principles', 'states', 'roles'}
    by_uri, by_label = {}, {}
    for row in entities:
        kind = row.extraction_type
        if kind not in focus_types:
            continue
        target = f"{kind}_{row.id}"
        if row.entity_uri:
            by_uri.setdefault(row.entity_uri, []).append((kind, target))
        if row.entity_label:
            by_label.setdefault(row.entity_label.casefold(), []).append((kind, target))

    def focus_targets(data):
        refs = data.get('focus_references')
        if not isinstance(refs, list) or not refs:
            refs = [{'uri': data.get('obligation_uri'), 'label': data.get('obligation_label')}]
        for ref in refs:
            if not isinstance(ref, dict):
                continue
            uri, label = ref.get('uri'), ref.get('label')
            if uri:
                candidates = by_uri.get(uri, []) if isinstance(uri, str) else []
            elif isinstance(label, str):
                candidates = by_label.get(label.casefold(), [])
            else:
                continue
            kind = ref.get('type')
            # A role can itself be under review. Require an explicit role
            # reference so legacy obligation fields never resolve to a role.
            matches = [node for category, node in candidates
                       if (kind is None and category != 'roles')
                       or category.removesuffix('s') == kind]
            if len(matches) == 1:
                yield matches[0]

    existing = {(e['source'], e['target'], e['type']) for e in edges}
    added = 0

    def add_target(src, tid, etype):
        nonlocal added
        if tid and tid != src and (src, tid, etype) not in existing:
            existing.add((src, tid, etype))
            edges.append({'id': f"aedge_{added}", 'source': src, 'target': tid,
                          'type': etype, 'weight': 1.0})
            added += 1

    def add(src, ref, etype):
        add_target(src, node_for(ref), etype)

    for e in entities:
        rdf = e.rdf_json_ld if isinstance(e.rdf_json_ld, dict) else None
        if not rdf:
            continue
        sid = f"{e.extraction_type}_{e.id}"
        if e.extraction_type == 'question_emergence':
            add(sid, rdf.get('question_uri'), 'emergence_of')
        elif e.extraction_type == 'resolution_pattern':
            add(sid, rdf.get('conclusion_uri'), 'resolves')
            for q in rdf.get('answers_questions') or []:
                add(sid, q, 'answers')
            for p in rdf.get('determinative_principles') or []:
                add(sid, p, 'determined_by')
        elif e.extraction_type == 'canonical_decision_point':
            for q in rdf.get('addresses_questions') or []:
                add(sid, q, 'addresses')
            add(sid, rdf.get('aligned_conclusion_uri'), 'aligned_with')
            for target in focus_targets(rdf):
                add_target(sid, target, 'focuses_on')
            if not rdf.get('decision_maker_uris'):
                add(sid, rdf.get('role_label'), 'decided_by')
            for a in rdf.get('involved_action_uris') or []:
                add(sid, a, 'involves')
        elif e.extraction_type == 'causal_normative_link':
            add(sid, rdf.get('action_label') or rdf.get('action_id'), 'about_action')
            for o in rdf.get('fulfills_obligations') or []:
                add(sid, o, 'fulfills')
            for o in rdf.get('violates_obligations') or []:
                add(sid, o, 'violates')
    return added

def _board_graph(nodes, edges, board_ids):
    """Keep all ordinary entities and only the analysis attached to Board Q&C.

    Resolve references against the full graph first. Filtering the input rows
    would change the meaning of positional references in older extractions.
    """
    attached = {
        e['source'] for e in edges
        if e['type'] in ('emergence_of', 'resolves') and e['target'] in board_ids
    }
    scoped_types = {'ethical_question', 'ethical_conclusion', 'question_emergence', 'resolution_pattern'}
    visible = [
        n for n in nodes if n['type'] not in scoped_types
        or n['id'] in board_ids
        or (n['type'] in ('question_emergence', 'resolution_pattern') and n['id'] in attached)
    ]
    ids = {n['id'] for n in visible}
    return visible, [e for e in edges if e['source'] in ids and e['target'] in ids]


def build_entity_graph(case_id: int, show_type_hubs: bool = False, *, board_only: bool = False) -> dict:
    """
    Build entity graph data for D3.js visualization.

    Returns dict with nodes, edges, metadata, and success flag.
    """
    case = Document.query.get_or_404(case_id)

    entities = TemporaryRDFStorage.query.filter(
        TemporaryRDFStorage.case_id == case_id,
        TemporaryRDFStorage.storage_type == 'individual'
    ).all()
    entities = [e for e in entities if not e.withdrawn_temporal_relation]

    nodes = []
    node_ids = set()

    for entity in entities:
        node_id = f"{entity.extraction_type}_{entity.id}"
        node_ids.add(node_id)

        section = 'unknown'
        definition = entity.entity_definition or ''
        agent = None
        temporal_marker = None

        if entity.rdf_json_ld and isinstance(entity.rdf_json_ld, dict):
            rdf = entity.rdf_json_ld
            section = rdf.get('sourceSection', rdf.get('section', 'unknown'))

            if not definition:
                definition = (
                    rdf.get('proeth:description') or
                    rdf.get('description') or
                    rdf.get('rdfs:comment') or
                    rdf.get('proeth-scenario:ethicalTension') or
                    ''
                )
                if not definition and rdf.get('properties'):
                    props = rdf.get('properties', {})
                    if props.get('caseInvolvement'):
                        inv = props.get('caseInvolvement')
                        definition = inv[0] if isinstance(inv, list) else inv
                    elif props.get('hasEthicalTension'):
                        tension = props.get('hasEthicalTension')
                        definition = tension[0] if isinstance(tension, list) else tension
                if not definition and rdf.get('source_text'):
                    definition = rdf.get('source_text')
                # Last resort: the entity's own label (the node already
                # carries the label).
                if not definition:
                    definition = entity.entity_label or ''

            agent = rdf.get('proeth:hasAgent')
            temporal_marker = rdf.get('proeth:temporalMarker')

        nodes.append({
            'id': node_id,
            'db_id': entity.id,
            'type': entity.extraction_type,
            'entity_type': entity.entity_type,
            'label': entity.entity_label or f"Entity {entity.id}",
            'definition': definition,
            'pass': TYPE_TO_PASS.get(entity.extraction_type, 0),
            'section': section,
            'color': TYPE_COLORS.get(entity.extraction_type, '#999999'),
            'is_published': entity.is_published,
            'is_selected': entity.is_selected,
            'agent': agent,
            'temporal_marker': temporal_marker,
            'entity_uri': entity.entity_uri or ''
        })

    # Build edges from RDF relationships
    edges = []
    edge_id = 0

    # Label to node_id mapping
    label_to_node = {}
    for node in nodes:
        label_to_node[node['label'].lower()] = node['id']
        label_to_node[node['label'].lower().replace(' ', '_')] = node['id']

    for entity in entities:
        if not entity.rdf_json_ld or not isinstance(entity.rdf_json_ld, dict):
            continue

        source_id = f"{entity.extraction_type}_{entity.id}"
        rdf = entity.rdf_json_ld

        # PRIMARY: Extract from 'relationships' array (new format)
        if 'relationships' in rdf and isinstance(rdf['relationships'], list):
            for rel in rdf['relationships']:
                if isinstance(rel, dict) and 'target' in rel:
                    target_label = rel.get('target', '').lower()
                    rel_type = rel.get('type', 'related_to')

                    target_id = label_to_node.get(target_label)
                    if not target_id:
                        target_id = label_to_node.get(target_label.replace(' ', '_'))

                    if target_id and target_id != source_id:
                        edges.append({
                            'id': f"edge_{edge_id}",
                            'source': source_id,
                            'target': target_id,
                            'type': rel_type,
                            'weight': 1.0
                        })
                        edge_id += 1

        # SECONDARY: Extract from flat RDF fields (legacy format)
        relationship_fields = [
            ('performedBy', 'performed_by'),
            ('agent', 'has_agent'),
            ('involves', 'involves'),
            ('affectedBy', 'affected_by'),
            ('triggers', 'triggers'),
            ('enabledBy', 'enabled_by'),
            ('constrainedBy', 'constrained_by'),
            ('governedBy', 'governed_by'),
            ('appliesTo', 'applies_to'),
            ('relatedTo', 'related_to'),
            ('answersQuestions', 'answers'),
            ('citedProvisions', 'cites'),
            ('mentionedEntities', 'mentions')
        ]

        for rdf_field, edge_type in relationship_fields:
            if rdf_field in rdf:
                targets = rdf[rdf_field]
                if not isinstance(targets, list):
                    targets = [targets]

                for target in targets:
                    target_label = str(target).lower() if not isinstance(target, dict) else target.get('label', str(target)).lower()
                    target_id = label_to_node.get(target_label)
                    if not target_id:
                        target_id = label_to_node.get(target_label.replace(' ', '_'))

                    if target_id and target_id != source_id:
                        existing = any(e['source'] == source_id and e['target'] == target_id and e['type'] == edge_type for e in edges)
                        if not existing:
                            edges.append({
                                'id': f"edge_{edge_id}",
                                'source': source_id,
                                'target': target_id,
                                'type': edge_type,
                                'weight': 1.0
                            })
                            edge_id += 1

    # Q-C edges from answersQuestions (question numbers, not labels)
    question_num_to_node = {}
    for entity in entities:
        if entity.extraction_type == 'ethical_question':
            label = entity.entity_label or ''
            match = re.search(r'(\d+)', label)
            if match:
                q_num = int(match.group(1))
                question_num_to_node[q_num] = f"ethical_question_{entity.id}"

    for entity in entities:
        if entity.extraction_type == 'ethical_conclusion':
            if entity.rdf_json_ld and isinstance(entity.rdf_json_ld, dict):
                rdf = entity.rdf_json_ld

                answers = rdf.get('answersQuestions', [])

                if not answers:
                    answers = rdf.get('relatedAnalyticalQuestions', [])

                if not answers:
                    label = entity.entity_label or ''
                    match = re.match(r'C(\d+)', label)
                    if match:
                        inferred_q_num = int(match.group(1))
                        if inferred_q_num in question_num_to_node:
                            answers = [inferred_q_num]

                if answers:
                    source_id = f"ethical_conclusion_{entity.id}"
                    for q_num in answers:
                        if isinstance(q_num, (int, str)):
                            q_num_int = int(q_num) if isinstance(q_num, str) else q_num
                            target_id = question_num_to_node.get(q_num_int)
                            if target_id and target_id != source_id:
                                existing = any(
                                    e['source'] == source_id and e['target'] == target_id and e['type'] == 'answers'
                                    for e in edges
                                )
                                if not existing:
                                    edges.append({
                                        'id': f"edge_{edge_id}",
                                        'source': source_id,
                                        'target': target_id,
                                        'type': 'answers',
                                        'weight': 1.0
                                    })
                                    edge_id += 1

    # Analysis-product edges from their own JSON reference fields.
    try:
        analysis_edges = _add_analysis_product_edges(case_id, entities, edges, label_to_node)
        logger.info(f"Entity graph case {case_id}: {analysis_edges} analysis-product edges added")
    except Exception as exc:  # noqa: BLE001 - additive, never fatal
        logger.warning(f"Entity graph case {case_id}: analysis-product edges failed: {exc}")

    # Committed-graph edges + Agent nodes (primary edge source; see helper).
    try:
        graph_edges = _add_committed_graph_edges(case_id, nodes, edges, label_to_node, entities)
        logger.info(f"Entity graph case {case_id}: {graph_edges} committed-graph edges added")
    except FileNotFoundError:
        logger.info(f"Entity graph case {case_id}: no committed TTL, JSON-derived edges only")
    except Exception as exc:  # noqa: BLE001 - graph edges are additive, never fatal
        logger.warning(f"Entity graph case {case_id}: committed-graph edge derivation failed: {exc}")

    if board_only:
        kinds = {'ethical_question': 'Q', 'ethical_conclusion': 'C'}
        board_ids = {
            f"{row.extraction_type}_{row.id}" for row in entities
            if row.extraction_type in kinds
            and is_board_record(row.entity_label, row.rdf_json_ld, kinds[row.extraction_type])
        }
        nodes, edges = _board_graph(nodes, edges, board_ids)

    # Resolve edges under the saved names before changing text for readers.
    preferred = reviewed_display_labels(entities)
    for node in nodes:
        title = preferred.get(node.get('db_id'))
        if title:
            if node.get('definition') == node['label']:
                node['definition'] = title
            node['label'] = title

    # Optional type hub nodes
    if show_type_hubs:
        type_hub_colors = {
            'roles': '#3b82f6', 'states': '#8b5cf6', 'resources': '#2dd4bf',
            'principles': '#f97316', 'obligations': '#ef4444', 'constraints': '#9ca3af',
            'capabilities': '#22d3ee', 'temporal_dynamics_enhanced': '#14b8a6',
            'actions': '#22c55e', 'events': '#facc15',
            'code_provision_reference': '#9ca3af', 'ethical_question': '#22d3ee',
            'ethical_conclusion': '#22c55e'
        }
        type_labels = {
            'roles': 'R (Roles)', 'states': 'S (States)', 'resources': 'Rs (Resources)',
            'principles': 'P (Principles)', 'obligations': 'O (Obligations)',
            'constraints': 'Cs (Constraints)', 'capabilities': 'Ca (Capabilities)',
            'temporal_dynamics_enhanced': 'A/E (Actions/Events)',
            'code_provision_reference': 'Provisions', 'ethical_question': 'Questions',
            'ethical_conclusion': 'Conclusions'
        }

        for etype in TYPE_TO_PASS.keys():
            if any(n['type'] == etype for n in nodes):
                hub_id = f"hub_{etype}"
                nodes.append({
                    'id': hub_id,
                    'db_id': 0,
                    'type': 'hub',
                    'entity_type': 'TypeHub',
                    'label': type_labels.get(etype, etype),
                    'definition': f'Type hub for {etype}',
                    'pass': TYPE_TO_PASS.get(etype, 0),
                    'section': 'hub',
                    'color': type_hub_colors.get(etype, '#999'),
                    'is_hub': True,
                    'is_published': False,
                    'is_selected': False
                })
                for node in [n for n in nodes if n['type'] == etype]:
                    edges.append({
                        'id': f"edge_{edge_id}",
                        'source': node['id'],
                        'target': hub_id,
                        'type': 'instance_of',
                        'weight': 0.3
                    })
                    edge_id += 1

    # Build metadata
    type_counts = {}
    pass_counts = {1: 0, 2: 0, 3: 0, 4: 0}

    for node in nodes:
        etype = node['type']
        type_counts[etype] = type_counts.get(etype, 0) + 1
        pass_counts[node['pass']] = pass_counts.get(node['pass'], 0) + 1

    metadata = {
        'case_id': case_id,
        'case_title': case.title,
        'total_nodes': len(nodes),
        'total_edges': len(edges),
        'type_counts': type_counts,
        'pass_counts': pass_counts,
        'type_colors': TYPE_COLORS
    }

    return {
        'success': True,
        'nodes': nodes,
        'edges': edges,
        'metadata': metadata
    }


def build_qc_flow(case_id: int, *, board_only: bool = False) -> dict:
    """
    Build Question-Conclusion flow data for Sankey visualization.

    Returns dict with questions, conclusions, links, metadata, and success flag.
    """
    from app.services.step4_synthesis.step4_data_helpers import (
        _classify_board_ruling, _classify_conclusion_type, _count_conclusion_types,
    )
    from app.services.step4_synthesis.qc_refs import is_board_explicit

    case = Document.query.get_or_404(case_id)

    questions_query = TemporaryRDFStorage.query.filter(
        TemporaryRDFStorage.case_id == case_id,
        TemporaryRDFStorage.entity_type == 'questions'
    ).all()

    conclusions_query = TemporaryRDFStorage.query.filter(
        TemporaryRDFStorage.case_id == case_id,
        TemporaryRDFStorage.entity_type == 'conclusions'
    ).all()

    if not questions_query and not conclusions_query:
        return {
            'success': False,
            'error': 'No questions or conclusions found. Run Step 4 synthesis first.',
            'questions': [],
            'conclusions': [],
            'links': []
        }

    # Build questions array
    questions = []
    for q in questions_query:
        rdf = q.rdf_json_ld or {}
        if board_only and not is_board_record(q.entity_label, rdf, 'Q'):
            continue
        questions.append({
            'id': f"Q{rdf.get('questionNumber', q.id)}",
            'db_id': q.id,
            'number': rdf.get('questionNumber', 0),
            'text': rdf.get('questionText', q.entity_definition or ''),
            'label': q.entity_label,
            'provisions': rdf.get('relatedProvisions', []),
            'mentioned_entities': rdf.get('mentionedEntities', {})
        })

    # Build conclusions array with type classification
    visible_numbers = {str(q['number']) for q in questions}
    conclusions = []
    for c in conclusions_query:
        rdf = c.rdf_json_ld or {}
        if board_only and not is_board_record(c.entity_label, rdf, 'C'):
            continue
        targets = rdf.get('answersQuestions') or []
        if board_only:
            targets = [n for n in targets if str(n) in visible_numbers]
        conclusion_text = rdf.get('conclusionText', c.entity_definition or '')
        classify = _classify_board_ruling if is_board_explicit(rdf) else _classify_conclusion_type
        conclusion_type = classify(conclusion_text)

        conclusions.append({
            'id': f"C{rdf.get('conclusionNumber', c.id)}",
            'db_id': c.id,
            'number': rdf.get('conclusionNumber', 0),
            'text': conclusion_text,
            'label': c.entity_label,
            'type': conclusion_type,
            'provisions': rdf.get('citedProvisions', []),
            'answers_questions': targets,
            'mentioned_entities': rdf.get('mentionedEntities', {})
        })

    # Build links from conclusions' answersQuestions field
    links = []
    for c in conclusions:
        for q_num in c.get('answers_questions', []):
            matching_q = next((q for q in questions if q['number'] == q_num), None)
            if matching_q:
                links.append({
                    'source': matching_q['id'],
                    'target': c['id'],
                    'value': 1,
                    'confidence': 0.95
                })

    questions.sort(key=lambda x: x['number'])
    conclusions.sort(key=lambda x: x['number'])

    return {
        'success': True,
        'case_id': case_id,
        'case_title': case.title,
        'questions': questions,
        'conclusions': conclusions,
        'links': links,
        'metadata': {
            'question_count': len(questions),
            'conclusion_count': len(conclusions),
            'link_count': len(links),
            'conclusion_types': _count_conclusion_types(conclusions)
        }
    }


def extract_questions_conclusions(
    case_id: int,
    case: Document,
    provisions: List[Dict]
) -> Tuple[List, List]:
    """
    Part B: Extract questions and conclusions with entity tagging.

    Returns:
        Tuple of (questions, conclusions)
    """
    # The Q/C analyzers resolve the DEFAULT tier internally (QuestionAnalyzer/
    # ConclusionAnalyzer hardcode ModelConfig.get_claude_model("default")); the
    # prompt rows below record what actually ran, not the step-4 powerful tier.
    from app.services.step4_synthesis.config import (
        STEP4_DEFAULT_MODEL,
    )
    from app.services.step4_synthesis.step4_data_helpers import (
        get_all_case_entities, _count_conclusion_types_from_list,
    )

    logger.info(f"Part B: Starting Q&C extraction for case {case_id}")

    all_entities = get_all_case_entities(case_id)

    questions_text = ""
    conclusions_text = ""

    if case.doc_metadata and 'sections_dual' in case.doc_metadata:
        sections = case.doc_metadata['sections_dual']

        if 'question' in sections:
            q_data = sections['question']
            questions_text = q_data.get('text', '') if isinstance(q_data, dict) else str(q_data)

        if 'conclusion' in sections:
            c_data = sections['conclusion']
            conclusions_text = c_data.get('text', '') if isinstance(c_data, dict) else str(c_data)

    llm_client = get_llm_client()

    # Extract questions
    question_analyzer = QuestionAnalyzer(llm_client)
    questions = question_analyzer.extract_questions(
        questions_text,
        all_entities,
        provisions
    )

    logger.info(f"Extracted {len(questions)} questions")

    # Extract conclusions
    conclusion_analyzer = ConclusionAnalyzer(llm_client)
    conclusions = conclusion_analyzer.extract_conclusions(
        conclusions_text,
        all_entities,
        provisions
    )

    logger.info(f"Extracted {len(conclusions)} conclusions")

    # Link Q->C
    linker = QuestionConclusionLinker(llm_client)
    qc_links = linker.link_questions_to_conclusions(questions, conclusions)

    logger.info(f"Created {len(qc_links)} Q->C links")

    conclusions = linker.apply_links_to_conclusions(conclusions, qc_links)

    # Store questions and conclusions
    session_id = str(uuid.uuid4())

    # Clear old Q&C
    TemporaryRDFStorage.query.filter_by(
        case_id=case_id,
        extraction_type='ethical_question'
    ).delete(synchronize_session=False)

    TemporaryRDFStorage.query.filter_by(
        case_id=case_id,
        extraction_type='ethical_conclusion'
    ).delete(synchronize_session=False)

    # Store ExtractionPrompt for questions (Step 4b)
    question_prompt_response = question_analyzer.get_last_prompt_and_response()
    if question_prompt_response.get('prompt'):
        question_extraction_prompt = ExtractionPrompt(
            case_id=case_id,
            concept_type='ethical_question',
            step_number=4,
            section_type='questions',
            prompt_text=question_prompt_response.get('prompt', ''),
            llm_model=STEP4_DEFAULT_MODEL,
            extraction_session_id=session_id,
            raw_response=question_prompt_response.get('response', ''),
            results_summary={
                'total_questions': len(questions),
                'questions_with_provisions': len([q for q in questions if q.get('related_provisions', [])])
            },
            is_active=True,
            times_used=1,
            created_at=datetime.utcnow(),
            last_used_at=datetime.utcnow()
        )
        db.session.add(question_extraction_prompt)

    # Store questions via the shared row builder (see app/services/step4_synthesis/qc_entity_storage.py;
    # identical to step4_synthesis_service's).
    for question in questions:
        db.session.add(make_question_storage(case_id, session_id, question))

    # Store ExtractionPrompt for conclusions (Step 4c)
    conclusion_prompt_response = conclusion_analyzer.get_last_prompt_and_response()
    if conclusion_prompt_response.get('prompt'):
        conclusion_extraction_prompt = ExtractionPrompt(
            case_id=case_id,
            concept_type='ethical_conclusion',
            step_number=4,
            section_type='conclusions',
            prompt_text=conclusion_prompt_response.get('prompt', ''),
            llm_model=STEP4_DEFAULT_MODEL,
            extraction_session_id=session_id,
            raw_response=conclusion_prompt_response.get('response', ''),
            results_summary={
                'total_conclusions': len(conclusions),
                'conclusions_by_type': _count_conclusion_types_from_list(conclusions)
            },
            is_active=True,
            times_used=1,
            created_at=datetime.utcnow(),
            last_used_at=datetime.utcnow()
        )
        db.session.add(conclusion_extraction_prompt)

    # Store conclusions via the shared row builder (see app/services/step4_synthesis/qc_entity_storage.py).
    for conclusion in conclusions:
        db.session.add(make_conclusion_storage(case_id, session_id, conclusion))

    db.session.commit()

    logger.info(f"Part B complete: Stored {len(questions)} questions, {len(conclusions)} conclusions")

    return questions, conclusions


def count_question_types(questions: list) -> dict:
    """Count questions by type (questions is List[Dict])."""
    counts = {}
    for q in questions:
        q_type = q.get('question_type', 'unknown') if isinstance(q, dict) else getattr(q, 'question_type', 'unknown')
        counts[q_type] = counts.get(q_type, 0) + 1
    return counts
