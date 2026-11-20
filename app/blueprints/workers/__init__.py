from flask import Blueprint

workers_bp = Blueprint('workers', __name__)

from app.blueprints.workers import routes  # noqa: F401, E402
