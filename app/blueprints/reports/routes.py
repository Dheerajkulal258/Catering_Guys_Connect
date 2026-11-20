from flask import jsonify
from flask_login import login_required
from app.blueprints.reports import reports_bp


@reports_bp.route('/')
@login_required
def reports_index():
    return 'Reports — coming soon', 200
