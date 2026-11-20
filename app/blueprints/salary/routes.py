from flask import jsonify
from flask_login import login_required
from app.blueprints.salary import salary_bp


@salary_bp.route('/')
@login_required
def salary_list():
    return 'Salary list — coming soon', 200
