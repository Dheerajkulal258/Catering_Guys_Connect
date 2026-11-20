from flask import jsonify
from flask_login import login_required
from app.blueprints.events import events_bp


@events_bp.route('/')
@login_required
def list_events():
    return 'Events list — coming soon', 200
