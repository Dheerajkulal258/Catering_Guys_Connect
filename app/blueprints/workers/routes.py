from flask import render_template
from flask_login import login_required
from app.blueprints.workers import workers_bp


@workers_bp.route('/dashboard')
@login_required
def dashboard():
    return render_template('worker/dashboard.html')
