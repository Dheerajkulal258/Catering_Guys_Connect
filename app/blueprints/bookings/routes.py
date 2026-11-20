from flask import jsonify
from flask_login import login_required
from app.blueprints.bookings import bookings_bp


@bookings_bp.route('/')
@login_required
def list_bookings():
    return 'Bookings list — coming soon', 200
