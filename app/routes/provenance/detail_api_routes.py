"""Read-only JSON detail/search APIs over the PROV-O tables: GET /api/provenance/case/<id> (timeline+entities+graph), /api/provenance/entity/<id>, /api/provenance/activity/<id>, and /api/provenance/search. No references to the shared constants or helpers (each builds its own dicts inline)."""
import logging
from flask import Blueprint, render_template, jsonify, request, redirect, url_for
from sqlalchemy import desc, func, text
import json
from datetime import datetime

logger = logging.getLogger(__name__)

from flask_login import current_user
from app.models import db
from app.models.provenance import (
    ProvenanceAgent, ProvenanceActivity, ProvenanceEntity,
    ProvenanceDerivation, ProvenanceUsage, ProvenanceCommunication,
    ProvenanceBundle
)
from app.models.document import Document
from app.models.extraction_prompt import ExtractionPrompt
from app.models.temporary_rdf_storage import TemporaryRDFStorage
from app.services.provenance_service import get_provenance_service
from app.utils.environment_auth import auth_optional


def _research_record(entity):
    return (entity.entity_type in {'extracted_questions', 'extracted_conclusions',
                                   'decision_synthesis_results', 'rich_analysis_results',
                                   'narrative_construction_results', 'transformation_classification'}
            or (entity.entity_name or '').startswith((
                'questions_extraction_', 'conclusions_extraction_', 'rich_analysis_',
                'transformation_', 'phase3_', 'phase4_')))


def register_detail_api_routes(bp):
    @bp.route('/api/provenance/case/<int:case_id>')
    @auth_optional
    def get_case_provenance(case_id):
        """Get provenance data for a specific case."""
        # Get the document
        document = Document.query.get_or_404(case_id)
    
        # Get all activities for this case
        activities = ProvenanceActivity.query.filter_by(
            case_id=case_id
        ).order_by(ProvenanceActivity.started_at).all()
    
        # Get all entities for this case
        entities = ProvenanceEntity.query.filter_by(
            case_id=case_id
        ).order_by(ProvenanceEntity.created_at).all()
    
        # Build timeline data
        timeline = []
        for activity in activities:
            timeline.append({
                'id': activity.id,
                'type': 'activity',
                'activity_type': activity.activity_type,
                'name': activity.activity_name,
                'status': activity.status,
                'started_at': activity.started_at.isoformat() if activity.started_at else None,
                'ended_at': activity.ended_at.isoformat() if activity.ended_at else None,
                'duration_ms': activity.duration_ms,
                'session_id': activity.session_id,
                # execution_plan (the strategy/config -- the "how") and activity_metadata (the outcome
                # the committed ontology does not show: filter drops, reconciliation/merge counts,
                # per-family edge counts, guard drops, SHACL violations, Tier-0 repairs, consistency).
                # Surfaces the non-LLM verification/materialization passes (Tier A/B) via the API.
                'execution_plan': activity.execution_plan or {},
                'result': activity.activity_metadata or {},
                'agent': {
                    'name': activity.agent.agent_name,
                    'type': activity.agent.agent_type
                } if activity.agent else None
            })
    
        # Build entity list
        entity_list = []
        for entity in entities:
            entity_data = {
                'id': entity.id,
                'type': entity.entity_type,
                'name': entity.entity_name,
                'size': entity.content_size,
                'confidence': entity.confidence_score,
                'created_at': entity.generation_time.isoformat() if entity.generation_time else None,
                'generating_activity_id': entity.generating_activity_id
            }
        
            # Add preview of content based on type
            if not current_user.is_authenticated and _research_record(entity):
                entity_list.append(entity_data)
                continue
            if entity.entity_type == 'prompt':
                entity_data['preview'] = entity.content[:200] + '...' if len(entity.content) > 200 else entity.content
            elif entity.entity_type == 'response':
                entity_data['preview'] = entity.content[:200] + '...' if len(entity.content) > 200 else entity.content
            elif entity.entity_type in ['extracted_roles', 'extracted_resources']:
                try:
                    content_json = json.loads(entity.content)
                    entity_data['preview'] = f"Extracted {len(content_json)} items"
                    entity_data['items'] = content_json[:5]  # First 5 items
                except Exception:
                    logger.debug("Failed to parse entity content as JSON", exc_info=True)
                    entity_data['preview'] = 'Extraction results'
        
            entity_list.append(entity_data)
    
        # Get provenance graph
        prov_service = get_provenance_service()
        graph = prov_service.get_provenance_graph(case_id)
    
        return jsonify({
            'document': {
                'id': document.id,
                'title': document.title,
                'type': document.document_type
            },
            'timeline': timeline,
            'entities': entity_list,
            'graph': graph,
            'stats': {
                'total_activities': len(activities),
                'total_entities': len(entities),
                'successful_activities': sum(1 for a in activities if a.status == 'completed'),
                'failed_activities': sum(1 for a in activities if a.status == 'failed')
            }
        })
    @bp.route('/api/provenance/entity/<int:entity_id>')
    @auth_optional
    def get_entity_details(entity_id):
        """Get detailed information about a specific entity."""
        entity = ProvenanceEntity.query.get_or_404(entity_id)
        if not current_user.is_authenticated and _research_record(entity):
            return jsonify(error='Sign in to inspect the extraction record.'), 403
    
        # Get derivations
        derived_from = ProvenanceDerivation.query.filter_by(
            derived_entity_id=entity_id
        ).all()
    
        derives = ProvenanceDerivation.query.filter_by(
            source_entity_id=entity_id
        ).all()
    
        # Get usage information
        used_by = ProvenanceUsage.query.filter_by(
            entity_id=entity_id
        ).all()
    
        return jsonify({
            'entity': {
                'id': entity.id,
                'type': entity.entity_type,
                'name': entity.entity_name,
                'content': entity.content,
                'content_hash': entity.content_hash,
                'content_size': entity.content_size,
                'confidence_score': entity.confidence_score,
                'quality_metrics': entity.quality_metrics,
                'metadata': entity.entity_metadata,
                'created_at': entity.created_at.isoformat() if entity.created_at else None,
                'generation_time': entity.generation_time.isoformat() if entity.generation_time else None
            },
            'derived_from': [
                {
                    'entity_id': d.source_entity_id,
                    'entity_name': d.source_entity.entity_name if d.source_entity else None,
                    'derivation_type': d.derivation_type
                }
                for d in derived_from
            ],
            'derives': [
                {
                    'entity_id': d.derived_entity_id,
                    'entity_name': d.derived_entity.entity_name if d.derived_entity else None,
                    'derivation_type': d.derivation_type
                }
                for d in derives
            ],
            'used_by': [
                {
                    'activity_id': u.activity_id,
                    'activity_name': u.activity.activity_name if u.activity else None,
                    'usage_role': u.usage_role,
                    'used_at': u.used_at.isoformat() if u.used_at else None
                }
                for u in used_by
            ]
        })
    @bp.route('/api/provenance/activity/<int:activity_id>')
    @auth_optional
    def get_activity_details(activity_id):
        """Get detailed information about a specific activity."""
        activity = ProvenanceActivity.query.get_or_404(activity_id)
    
        # Get entities generated by this activity
        generated_entities = ProvenanceEntity.query.filter_by(
            generating_activity_id=activity_id
        ).all()
    
        # Get entities used by this activity
        used_entities = ProvenanceUsage.query.filter_by(
            activity_id=activity_id
        ).all()
    
        # Get communication relationships
        informed_by = ProvenanceCommunication.query.filter_by(
            informed_activity_id=activity_id
        ).all()
    
        informs = ProvenanceCommunication.query.filter_by(
            informing_activity_id=activity_id
        ).all()
    
        return jsonify({
            'activity': {
                'id': activity.id,
                'type': activity.activity_type,
                'name': activity.activity_name,
                'status': activity.status,
                'started_at': activity.started_at.isoformat() if activity.started_at else None,
                'ended_at': activity.ended_at.isoformat() if activity.ended_at else None,
                'duration_ms': activity.duration_ms,
                'error_message': activity.error_message,
                'execution_plan': activity.execution_plan,
                'metadata': activity.activity_metadata
            },
            'agent': {
                'id': activity.agent.id,
                'name': activity.agent.agent_name,
                'type': activity.agent.agent_type,
                'version': activity.agent.agent_version
            } if activity.agent else None,
            'generated': [
                {
                    'entity_id': e.id,
                    'entity_type': e.entity_type,
                    'entity_name': e.entity_name
                }
                for e in generated_entities
            ],
            'used': [
                {
                    'entity_id': u.entity.id if u.entity else None,
                    'entity_name': u.entity.entity_name if u.entity else None,
                    'usage_role': u.usage_role
                }
                for u in used_entities
            ],
            'informed_by': [
                {
                    'activity_id': c.informing_activity_id,
                    'activity_name': c.informing_activity.activity_name if c.informing_activity else None,
                    'communication_type': c.communication_type
                }
                for c in informed_by
            ],
            'informs': [
                {
                    'activity_id': c.informed_activity_id,
                    'activity_name': c.informed_activity.activity_name if c.informed_activity else None,
                    'communication_type': c.communication_type
                }
                for c in informs
            ]
        })
    @bp.route('/api/provenance/search')
    @auth_optional
    def search_provenance():
        """Search provenance records."""
        query_type = request.args.get('type', 'all')
        search_term = request.args.get('q', '')
        limit = min(int(request.args.get('limit', 50)), 100)
    
        results = {
            'activities': [],
            'entities': [],
            'agents': []
        }
    
        if query_type in ['all', 'activities']:
            activities = ProvenanceActivity.query.filter(
                ProvenanceActivity.activity_name.ilike(f'%{search_term}%')
            ).limit(limit).all()
        
            results['activities'] = [
                {
                    'id': a.id,
                    'name': a.activity_name,
                    'type': a.activity_type,
                    'case_id': a.case_id,
                    'status': a.status,
                    'created_at': a.created_at.isoformat() if a.created_at else None
                }
                for a in activities
            ]
    
        if query_type in ['all', 'entities']:
            entities = ProvenanceEntity.query.filter(
                ProvenanceEntity.entity_name.ilike(f'%{search_term}%')
            ).limit(limit).all()
        
            results['entities'] = [
                {
                    'id': e.id,
                    'name': e.entity_name,
                    'type': e.entity_type,
                    'case_id': e.case_id,
                    'created_at': e.created_at.isoformat() if e.created_at else None
                }
                for e in entities
            ]
    
        if query_type in ['all', 'agents']:
            agents = ProvenanceAgent.query.filter(
                ProvenanceAgent.agent_name.ilike(f'%{search_term}%')
            ).limit(limit).all()
        
            results['agents'] = [
                {
                    'id': ag.id,
                    'name': ag.agent_name,
                    'type': ag.agent_type,
                    'version': ag.agent_version
                }
                for ag in agents
            ]
    
        return jsonify(results)
