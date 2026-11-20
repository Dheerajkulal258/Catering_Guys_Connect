from flask import Blueprint

worker_auth_bp = Blueprint('worker_auth', __name__)

from app.blueprints.worker_auth import routes  # noqa: F401, E402
