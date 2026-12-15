"""
Unified API endpoints for document annotations (cases and guidelines)
"""
import logging
from functools import wraps
from flask import Blueprint, request, jsonify, render_template
from flask_login import current_user

from ..services.document_annotation_service import DocumentAnnotationService
from ..services.simple_annotation_service import SimpleAnnotationService
from ..models.document_concept_annotation import DocumentConceptAnnotation
from ..utils.environment_auth import auth_required_for_llm, auth_required_for_write
from .. import db

logger = logging.getLogger(__name__)

# Create the blueprint
bp = Blueprint('api_document_annotations', __name__, url_prefix='/api/document-annotations')

def document_access(view):
    @wraps(view)
    def check_world(document_type, document_id, **kwargs):
        if document_type not in ('case', 'guideline'):
            return jsonify({'error': 'Invalid document type'}), 400
        world_id = request.args.get('world_id')
        if world_id is None and request.is_json:
            payload = request.get_json(silent=True)
            if isinstance(payload, dict):
                world_id = payload.get('world_id')
        document = DocumentConceptAnnotation.resolve_document(document_type, document_id, world_id)
        if document is None:
            if world_id is not None and DocumentConceptAnnotation.document_candidates(document_type, document_id):
                return jsonify({'error': 'Document does not resolve in this world'}), 400
            return jsonify({'error': 'Document not found'}), 404
        allowed = document.world.can_view(current_user) if request.method in ('GET', 'HEAD') else document.world.can_edit(current_user)
        if not allowed:
            return jsonify({'error': 'Permission denied'}), 403
        return view(document_type, document, **kwargs)
    return check_world


@bp.route('/<document_type>/<int:document_id>/annotate', methods=['POST'])
@auth_required_for_llm
@document_access
def generate_annotations(document_type, document):
    """Generate annotations for a document using the simplified LLM method"""
    document_id = document.id
    try:
        # Get content for annotation
        content = DocumentAnnotationService.get_document_content_for_annotation(document_id, document_type, document.world_id)
        if not content:
            return jsonify({'error': 'No content available for annotation'}), 400
        
        data = request.get_json(silent=True) or {}
        world_id = document.world_id
        if data.get('world_id') is not None and str(data['world_id']) != str(world_id):
            return jsonify({'error': 'World does not match the document'}), 400

        # Generate annotations using keyword matching
        service = SimpleAnnotationService()
        annotations = service.annotate_document(
            document_type=document_type,
            document_id=document_id,
            world_id=world_id,
            force_refresh=True
        )

        return jsonify({
            'success': True,
            'message': f'Generated {len(annotations)} annotations',
            'statistics': {
                'annotations_created': len(annotations),
                'ontologies_used': [],
                'method': 'keyword_match'
            }
        })
    
    except Exception as e:
        logger.error(f"Error generating annotations for {document_type} {document_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500


@bp.route('/<document_type>/<int:document_id>/annotations', methods=['GET'])
@document_access
def get_document_annotations(document_type, document):
    """Get annotations for a document"""
    document_id = document.id
    try:
        # Get annotations grouped by ontology
        annotations_by_ontology = DocumentAnnotationService.get_annotations_grouped_by_ontology(
            document_id, document_type, document.world_id
        )
        
        # Get statistics
        stats = DocumentAnnotationService.get_annotation_statistics(document_id, document_type, document.world_id)
        
        return jsonify({
            'success': True,
            'document_id': document_id,
            'document_type': document_type,
            'annotations_by_ontology': {
                ontology: [
                    {
                        'id': ann.id,
                        'concept_label': ann.concept_label,
                        'concept_definition': ann.concept_definition,
                        'text_segment': ann.text_segment,
                        'confidence': ann.confidence,
                        'concept_type': ann.concept_type,
                        'validation_status': ann.validation_status,
                        'approval_stage': ann.approval_stage,
                        'llm_reasoning': ann.llm_reasoning,
                        'created_at': ann.created_at.isoformat() if ann.created_at else None
                    } for ann in annotations
                ] for ontology, annotations in annotations_by_ontology.items()
            },
            'statistics': stats
        })
    
    except Exception as e:
        logger.error(f"Error getting annotations for {document_type} {document_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500


@bp.route('/<document_type>/<int:document_id>/annotations/<int:annotation_id>', methods=['GET'])
@document_access
def get_annotation_details(document_type, document, annotation_id):
    """Get detailed information about a specific annotation"""
    document_id = document.id
    try:
        # Get the annotation
        annotation = (DocumentConceptAnnotation.query_for_world_document(document_type, document_id, document.world_id)
                      .filter_by(id=annotation_id).first())
        
        if not annotation:
            return jsonify({'error': 'Annotation not found'}), 404
        
        # Verify annotation belongs to the specified document
        if annotation.document_id != document_id or annotation.document_type != document_type:
            return jsonify({'error': 'Annotation does not belong to specified document'}), 400
        
        return jsonify({
            'success': True,
            'annotation': {
                'id': annotation.id,
                'document_id': annotation.document_id,
                'document_type': annotation.document_type,
                'concept_label': annotation.concept_label,
                'concept_definition': annotation.concept_definition,
                'concept_uri': annotation.concept_uri,
                'text_segment': annotation.text_segment,
                'start_offset': annotation.start_offset,
                'end_offset': annotation.end_offset,
                'confidence': annotation.confidence,
                'concept_type': annotation.concept_type,
                'validation_status': annotation.validation_status,
                'approval_stage': annotation.approval_stage,
                'llm_reasoning': annotation.llm_reasoning,
                'llm_model': annotation.llm_model,
                'ontology_name': annotation.ontology_name,
                'is_current': annotation.is_current,
                'version_number': annotation.version_number,
                'created_at': annotation.created_at.isoformat() if annotation.created_at else None,
                'updated_at': annotation.updated_at.isoformat() if annotation.updated_at else None
            }
        })
    
    except Exception as e:
        logger.error(f"Error getting annotation details for {document_type} {document_id}, annotation {annotation_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500


@bp.route('/<document_type>/<int:document_id>/annotations/<int:annotation_id>/approve', methods=['POST'])
@auth_required_for_write
@document_access
def approve_annotation(document_type, document, annotation_id):
    """Approve an annotation"""
    document_id = document.id
    try:
        # Get the annotation
        annotation = (DocumentConceptAnnotation.query_for_world_document(document_type, document_id, document.world_id)
                      .filter_by(id=annotation_id).first())
        
        if not annotation:
            return jsonify({'error': 'Annotation not found'}), 404
        
        # Update approval status
        annotation.approval_stage = 'user_approved'
        annotation.validation_status = 'approved'
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Annotation approved successfully'
        })
    
    except Exception as e:
        logger.error(f"Error approving annotation {annotation_id} for {document_type} {document_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500


@bp.route('/<document_type>/<int:document_id>/annotations/<int:annotation_id>/reject', methods=['POST'])
@auth_required_for_write
@document_access
def reject_annotation(document_type, document, annotation_id):
    """Reject an annotation"""
    document_id = document.id
    try:
        # Get the annotation
        annotation = (DocumentConceptAnnotation.query_for_world_document(document_type, document_id, document.world_id)
                      .filter_by(id=annotation_id).first())
        
        if not annotation:
            return jsonify({'error': 'Annotation not found'}), 404
        
        # Update approval status
        annotation.approval_stage = 'user_rejected'
        annotation.validation_status = 'rejected'
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Annotation rejected successfully'
        })
    
    except Exception as e:
        logger.error(f"Error rejecting annotation {annotation_id} for {document_type} {document_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500


@bp.route('/<document_type>/<int:document_id>/annotations/batch/approve', methods=['POST'])
@auth_required_for_write
@document_access
def batch_approve_annotations(document_type, document):
    """Batch approve pending annotations for a document"""
    document_id = document.id
    try:
        # Get request data
        data = request.get_json() or {}
        approval_type = data.get('approval_type', 'user')  # 'user' or 'llm'
        
        # Get pending annotations
        pending_annotations = (DocumentConceptAnnotation.query_for_world_document(document_type, document_id, document.world_id)
                               .filter_by(approval_stage='pending').all())

        approved_count = 0
        for annotation in pending_annotations:
            if approval_type == 'llm':
                annotation.approval_stage = 'llm_approved'
            else:
                annotation.approval_stage = 'user_approved'
                annotation.validation_status = 'approved'
            approved_count += 1
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'approved_count': approved_count,
            'message': f'Approved {approved_count} annotations'
        })
    
    except Exception as e:
        logger.error(f"Error batch approving annotations for {document_type} {document_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500


@bp.route('/<document_type>/<int:document_id>/annotations/statistics', methods=['GET'])
@document_access
def get_annotation_statistics(document_type, document):
    """Get annotation statistics for a document"""
    document_id = document.id
    try:
        # Get statistics
        stats = DocumentAnnotationService.get_annotation_statistics(document_id, document_type, document.world_id)
        
        # Add additional metrics
        pending_count = DocumentAnnotationService.get_pending_annotations_count(document_id, document_type, document.world_id)
        approved_count = DocumentAnnotationService.get_approved_annotations_count(document_id, document_type, document.world_id)
        
        stats.update({
            'pending_annotations': pending_count,
            'approved_annotations': approved_count
        })
        
        return jsonify({
            'success': True,
            'document_id': document_id,
            'document_type': document_type,
            'statistics': stats
        })
    
    except Exception as e:
        logger.error(f"Error getting annotation statistics for {document_type} {document_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500


@bp.route('/<document_type>/<int:document_id>/annotations/clear', methods=['DELETE'])
@auth_required_for_write
@document_access
def clear_document_annotations(document_type, document):
    """Clear all annotations for a document"""
    document_id = document.id
    try:
        # Delete all annotations
        deleted_count = DocumentAnnotationService.delete_all_annotations_for_document(document_id, document_type, document.world_id)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'deleted_count': deleted_count,
            'message': f'Cleared {deleted_count} annotations'
        })
    
    except Exception as e:
        logger.error(f"Error clearing annotations for {document_type} {document_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'The annotation request could not be completed.'
        }), 500
