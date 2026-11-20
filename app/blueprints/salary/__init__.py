from flask import Blueprint

salary_bp = Blueprint('salary', __name__)

from app.blueprints.salary import routes  # noqa: F401, E402
