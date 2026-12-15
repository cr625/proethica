"""
Stub Ontology routes - ARCHIVED functionality moved to OntServe.

This stub exists to prevent import errors and provide redirect messages.
Real ontology management now happens in OntServe.
"""

from urllib.parse import quote

from flask import Blueprint, current_app, jsonify, redirect, flash
from flask_login import login_required

# Create blueprint
ontology_bp = Blueprint('ontology', __name__)

def ontserve_url(path=""):
    base = current_app.config["ONTSERVE_WEB_URL"].rstrip("/")
    return base + quote(path, safe="/")


@ontology_bp.route('/')
@login_required
def ontology_index():
    """Redirect to OntServe with helpful message."""
    flash('Ontology management has moved to OntServe. Redirecting you there.', 'info')
    return redirect(ontserve_url())

@ontology_bp.route('/<path:subpath>')
@login_required
def ontology_redirect(subpath):
    """Redirect ontology subpages to OntServe."""
    return jsonify({
        'message': 'Ontology functionality has been moved to OntServe',
        'redirect_url': ontserve_url(f'/ontology/{subpath}'),
        'note': 'Please visit OntServe for ontology management'
    }), 302

@ontology_bp.route('/api/<path:api_path>')
@login_required
def ontology_api_redirect(api_path):
    """Redirect ontology API calls to OntServe."""
    return jsonify({
        'success': False,
        'error': 'Ontology API has been moved to OntServe',
        'redirect_url': ontserve_url(f'/api/{api_path}'),
        'message': 'Please update your API calls to use the OntServe API'
    }), 301
