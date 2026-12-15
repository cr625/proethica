"""
Routes for document concept annotation functionality.
"""
from flask import Blueprint, request, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from app.utils.environment_auth import auth_optional, auth_required_for_write
from app.models.document_concept_annotation import DocumentConceptAnnotation
from app.models.world import World
from app.services.document_annotation_service import DocumentAnnotationService
from app.services.simple_annotation_service import SimpleAnnotationService
from app.services.ontserve.ontserve_annotation_service import OntServeAnnotationService
import logging

logger = logging.getLogger(__name__)

annotations_bp = Blueprint('annotations', __name__, url_prefix='/annotations')


@annotations_bp.route('/guideline/<int:guideline_id>/annotate', methods=['POST'])
@login_required
@auth_required_for_write
def annotate_guideline(guideline_id):
    """Trigger annotation process for a guideline."""
    try:
        guideline = DocumentConceptAnnotation.resolve_document('guideline', guideline_id, request.args.get('world_id'))
        if not guideline:
            flash(f'Guideline {guideline_id} not found.', 'error')
            return redirect(url_for('guidelines.index'))
        
        # Check permissions
        if not guideline.world.can_edit(current_user):
            flash('You do not have permission to annotate this guideline.', 'error')
            return redirect(url_for('guidelines.view', id=guideline_id))
        
        # Check if annotations already exist
        force_refresh = request.json.get('force_refresh', False) if request.is_json else False
        
        existing = DocumentConceptAnnotation.get_annotations_for_document(
            'guideline', guideline_id, world_id=guideline.world_id
        )
        
        if existing and not force_refresh:
            # Check if newer ontology versions are available
            ontserve_service = OntServeAnnotationService()
            updates_available = ontserve_service.check_for_ontology_updates(existing)
            
            if any(updates_available.values()):
                ontologies_with_updates = [ont for ont, has_update in updates_available.items() if has_update]
                message = f'Newer ontology versions available for: {", ".join(ontologies_with_updates)}. Re-annotating...'
                flash(message, 'info')
                force_refresh = True
            else:
                flash('Document already annotated with current ontology versions.', 'info')
                return redirect(url_for('guidelines.view', id=guideline_id))
        
        # Run annotation pipeline (using simple service for reliability)
        simple_service = SimpleAnnotationService()
        annotations = simple_service.annotate_document('guideline', guideline_id, guideline.world_id, force_refresh)
        
        if annotations:
            flash(f'Successfully annotated document with {len(annotations)} concepts from ontology.', 'success')
        else:
            flash('No annotations were created. Please check the logs for details.', 'warning')
        
        # Return JSON for AJAX requests
        if request.is_json:
            return jsonify({
                'success': True,
                'annotation_count': len(annotations),
                'message': f'Created {len(annotations)} annotations'
            })
        
        return redirect(url_for('guidelines.view', id=guideline_id))
        
    except Exception as e:
        logger.exception(f"Error annotating guideline {guideline_id}: {e}")
        message = f'Error during annotation: {str(e)}'
        
        if request.is_json:
            return jsonify({'success': False, 'error': message}), 500
        
        flash(message, 'error')
        return redirect(url_for('guidelines.view', id=guideline_id))

@annotations_bp.route('/case/<int:case_id>/annotate', methods=['POST'])
@login_required
@auth_required_for_write
def annotate_case(case_id):
    """Trigger annotation process for a case study."""
    try:
        case = DocumentConceptAnnotation.resolve_document('case', case_id, request.args.get('world_id'))
        if case is None:
            return jsonify({'error': 'Case not found'}), 404
        
        # Check permissions
        if not case.world.can_edit(current_user):
            flash('You do not have permission to annotate this case.', 'error')
            return redirect(url_for('cases.view_case', id=case_id))
        
        # Check if annotations already exist
        force_refresh = request.json.get('force_refresh', False) if request.is_json else False
        
        existing = DocumentConceptAnnotation.get_annotations_for_document('case', case_id, world_id=case.world_id)
        
        if existing and not force_refresh:
            flash('Case already annotated. Use force refresh to re-annotate.', 'info')
            if request.is_json:
                return jsonify({'success': True, 'annotation_count': len(existing)})
            return redirect(url_for('cases.view_case', id=case_id))
        
        # Run annotation pipeline (using simple service for reliability)
        simple_service = SimpleAnnotationService()
        annotations = simple_service.annotate_document('case', case_id, case.world_id, force_refresh)
        
        if annotations:
            flash(f'Successfully annotated case with {len(annotations)} concepts from ontology.', 'success')
        else:
            flash('No annotations were created. Please check the logs for details.', 'warning')
        
        if request.is_json:
            return jsonify({
                'success': True,
                'annotation_count': len(annotations),
                'message': f'Created {len(annotations)} annotations'
            })
        
        return redirect(url_for('cases.view_case', id=case_id))
        
    except Exception as e:
        logger.exception(f"Error annotating case {case_id}: {e}")
        message = f'Error during annotation: {str(e)}'
        
        if request.is_json:
            return jsonify({'success': False, 'error': message}), 500
        
        flash(message, 'error')
        return redirect(url_for('cases.view_case', id=case_id))

@annotations_bp.route('/api/<document_type>/<int:document_id>')
def get_annotations(document_type, document_id):
    """API endpoint to get annotations for a document."""
    try:
        if document_type not in ['guideline', 'case']:
            return jsonify({'error': 'Invalid document type'}), 400
        
        document = DocumentConceptAnnotation.resolve_document(document_type, document_id, request.args.get('world_id'))
        if document is None:
            return jsonify({'error': 'Document not found'}), 404
        if not document.world.can_view(current_user):
            return jsonify({'error': 'Access denied'}), 403
        annotations = DocumentConceptAnnotation.get_annotations_for_document(document_type, document_id, world_id=document.world_id)

        # Filter by ontology if specified
        ontology_filter = request.args.get('ontology')
        if ontology_filter and ontology_filter != 'all':
            annotations = [a for a in annotations if a.ontology_name == ontology_filter]
        
        # Convert to JSON
        annotation_data = []
        for annotation in annotations:
            data = annotation.to_dict()
            data['confidence_level'] = annotation.get_confidence_level()
            data['confidence_badge_class'] = annotation.get_confidence_badge_class()
            annotation_data.append(data)
        
        return jsonify({
            'annotations': annotation_data,
            'total_count': len(annotation_data),
            'document_type': document_type,
            'document_id': document_id
        })
        
    except Exception as e:
        logger.exception(f"Error getting annotations for {document_type} {document_id}: {e}")
        return jsonify({'error': str(e)}), 500

@annotations_bp.route('/api/<document_type>/<int:document_id>/summary')
def get_annotation_summary(document_type, document_id):
    """API endpoint to get annotation summary for a document."""
    try:
        if document_type not in ['guideline', 'case']:
            return jsonify({'error': 'Invalid document type'}), 400
        
        # Get summary using the annotation service
        document = DocumentConceptAnnotation.resolve_document(document_type, document_id, request.args.get('world_id'))
        if document is None:
            return jsonify({'error': 'Document not found'}), 404
        summary = DocumentAnnotationService.get_annotation_summary(document_type, document_id, document.world_id)

        return jsonify(summary)
        
    except Exception as e:
        logger.exception(f"Error getting annotation summary for {document_type} {document_id}: {e}")
        return jsonify({'error': str(e)}), 500

@annotations_bp.route('/api/annotation/<int:annotation_id>/validate', methods=['POST'])
@login_required
@auth_required_for_write
def validate_annotation(annotation_id):
    """API endpoint to validate (approve/reject) an annotation."""
    try:
        annotation = DocumentConceptAnnotation.query.get_or_404(annotation_id)
        
        # Check permissions - user should be able to edit the document's world
        document = annotation.get_document()
        if not document or not document.world.can_edit(current_user):
            return jsonify({'error': 'Permission denied'}), 403
        
        data = request.get_json()
        action = data.get('action')  # 'approve' or 'reject'
        
        if action == 'approve':
            annotation.approve(current_user.id)
            message = 'Annotation approved'
        elif action == 'reject':
            annotation.reject(current_user.id)
            message = 'Annotation rejected'
        else:
            return jsonify({'error': 'Invalid action'}), 400
        
        return jsonify({
            'success': True,
            'message': message,
            'annotation': annotation.to_dict()
        })
        
    except Exception as e:
        logger.exception(f"Error validating annotation {annotation_id}: {e}")
        return jsonify({'error': str(e)}), 500

@annotations_bp.route('/api/world/<int:world_id>/ontology-mapping', methods=['GET', 'POST'])
@login_required
@auth_required_for_write
def manage_world_ontology_mapping(world_id):
    """API endpoint to get or update world ontology mapping."""
    try:
        world = World.query.get_or_404(world_id)
        allowed = world.can_edit(current_user) if request.method == 'POST' else world.can_view(current_user)
        if not allowed:
            return jsonify({'error': 'Permission denied'}), 403
        
        if request.method != 'POST':
            # Get current mapping
            ontserve_service = OntServeAnnotationService()
            mapping = ontserve_service.get_world_ontology_mapping(world_id)
            
            return jsonify({
                'world_id': world_id,
                'world_name': world.name,
                'ontology_mapping': mapping
            })
        
        elif request.method == 'POST':
            # Update mapping
            data = request.get_json()
            new_mapping = data.get('ontology_mapping', {})
            
            ontserve_service = OntServeAnnotationService()
            success = ontserve_service.update_world_ontology_mapping(world_id, new_mapping)
            
            if success:
                return jsonify({
                    'success': True,
                    'message': 'Ontology mapping updated successfully',
                    'ontology_mapping': new_mapping
                })
            else:
                return jsonify({
                    'success': False,
                    'error': 'Failed to update ontology mapping'
                }), 400
                
    except Exception as e:
        logger.exception(f"Error managing ontology mapping for world {world_id}: {e}")
        return jsonify({'error': str(e)}), 500

@annotations_bp.route('/api/ontology-updates/check')
@login_required
def check_ontology_updates():
    """API endpoint to check for available ontology updates across all worlds."""
    try:
        # Get all worlds user has access to
        if current_user.is_admin:
            worlds = World.query.all()
        else:
            worlds = World.query.filter_by(created_by=current_user.id).all()
        
        updates_info = {}
        ontserve_service = OntServeAnnotationService()
        
        for world in worlds:
            # Get annotations for this world
            annotations = DocumentConceptAnnotation.get_annotations_for_world(world.id)
            
            if annotations:
                updates_available = ontserve_service.check_for_ontology_updates(annotations)
                
                if any(updates_available.values()):
                    updates_info[world.id] = {
                        'world_name': world.name,
                        'updates_available': updates_available,
                        'annotation_count': len(annotations)
                    }
        
        return jsonify({
            'worlds_with_updates': updates_info,
            'total_worlds_checked': len(worlds)
        })
        
    except Exception as e:
        logger.exception(f"Error checking ontology updates: {e}")
        return jsonify({'error': str(e)}), 500

@annotations_bp.route('/api/annotate_text', methods=['POST'])
@auth_optional
def annotate_text():
    """Annotate arbitrary text against a case's ontology entities.

    Request JSON:
        case_id: int -- case to source entities from
        text: str -- text to annotate
        format: str -- 'spans' (default) or 'html'

    Returns:
        spans format: list of {start, end, matched_text, entity_label, entity_type, ...}
        html format: annotated HTML string with onto-label spans
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'JSON body required'}), 400

        case_id = data.get('case_id')
        text = data.get('text', '')
        output_format = data.get('format', 'spans')

        if not case_id:
            return jsonify({'error': 'case_id is required'}), 400
        if not text:
            return jsonify({'success': True, 'spans': [], 'html': ''})

        from app.services.annotation import TextAnnotator
        annotator = TextAnnotator(case_id=int(case_id))

        if output_format == 'html':
            html = annotator.annotate_html(text)
            return jsonify({
                'success': True,
                'html': str(html),
                'entity_count': annotator.get_entity_count()
            })
        else:
            spans = annotator.annotate(text)
            return jsonify({
                'success': True,
                'spans': [s.to_dict() for s in spans],
                'entity_count': annotator.get_entity_count()
            })

    except Exception as e:
        logger.exception(f"Error annotating text: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@annotations_bp.route('/clear/<document_type>/<int:document_id>', methods=['POST'])
@login_required
@auth_required_for_write
def clear_annotations(document_type, document_id):
    """Clear all annotations for a document to allow re-annotation."""
    try:
        if document_type not in ['guideline', 'case']:
            return jsonify({'error': 'Invalid document type'}), 400
        
        document = DocumentConceptAnnotation.resolve_document(document_type, document_id, request.args.get('world_id'))
        if document is None:
            return jsonify({'error': 'Document not found'}), 404

        if not document.world.can_edit(current_user):
            return jsonify({'error': 'Permission denied'}), 403
        
        # Delete existing annotations
        from app.models import db
        existing = DocumentConceptAnnotation.get_annotations_for_document(document_type, document_id, world_id=document.world_id)
        count = len(existing)
        
        for annotation in existing:
            db.session.delete(annotation)
        
        db.session.commit()
        
        message = f'Cleared {count} existing annotations'
        logger.info(f"Cleared annotations for {document_type} {document_id}: {count} annotations removed")
        
        if request.is_json:
            return jsonify({
                'success': True,
                'message': message,
                'cleared_count': count
            })
        
        flash(message, 'info')
        if document_type == 'guideline':
            return redirect(url_for('guidelines.view', id=document_id))
        else:
            return redirect(url_for('cases.view_case', id=document_id))
        
    except Exception as e:
        logger.exception(f"Error clearing annotations for {document_type} {document_id}: {e}")
        message = f'Error clearing annotations: {str(e)}'
        
        if request.is_json:
            return jsonify({'success': False, 'error': message}), 500
        
        flash(message, 'error')
        return redirect(url_for('dashboard.index'))

