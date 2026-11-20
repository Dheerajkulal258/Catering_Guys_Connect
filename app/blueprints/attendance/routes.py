from flask import jsonify
from flask_login import login_required
from app.blueprints.attendance import attendance_bp


@attendance_bp.route('/')
@login_required
def attendance_list():
    return 'Attendance list — coming soon', 200
