import os
from flask import Flask
from dotenv import load_dotenv
from app.config import config

load_dotenv()


def create_app(config_name=None):
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')
        if config_name not in config:
            config_name = 'default'

    app = Flask(__name__)
    app.config.from_object(config[config_name])

    # Initialise extensions
    from app.extensions import mongo, login_manager, socketio, scheduler
    mongo.init_app(app)
    login_manager.init_app(app)
    socketio.init_app(app, cors_allowed_origins='*', async_mode='eventlet')
    scheduler.init_app(app)

    # Ensure upload folder exists
    upload_folder = app.config.get('UPLOAD_FOLDER', 'app/static/uploads/profiles')
    os.makedirs(upload_folder, exist_ok=True)

    # Register blueprints
    with app.app_context():
        from app.blueprints.main import main_bp
        from app.blueprints.auth import auth_bp
        from app.blueprints.worker_auth import worker_auth_bp
        from app.blueprints.admin import admin_bp
        from app.blueprints.workers import workers_bp
        from app.blueprints.events import events_bp
        from app.blueprints.bookings import bookings_bp
        from app.blueprints.attendance import attendance_bp
        from app.blueprints.salary import salary_bp
        from app.blueprints.reports import reports_bp

        app.register_blueprint(main_bp)
        app.register_blueprint(auth_bp, url_prefix='/admin')
        app.register_blueprint(worker_auth_bp, url_prefix='/worker')
        app.register_blueprint(admin_bp, url_prefix='/admin')
        app.register_blueprint(workers_bp, url_prefix='/worker')
        app.register_blueprint(events_bp, url_prefix='/admin/events')
        app.register_blueprint(bookings_bp, url_prefix='/admin/bookings')
        app.register_blueprint(attendance_bp, url_prefix='/attendance')
        app.register_blueprint(salary_bp, url_prefix='/admin/salary')
        app.register_blueprint(reports_bp, url_prefix='/admin/reports')

        # Import models so user_loader is registered
        from app.models import user  # noqa: F401

        # Register scheduled jobs
        from app.services.scheduler_jobs import register_jobs
        register_jobs(scheduler)

    # Start scheduler (only once — not in testing mode)
    if not app.config.get('TESTING', False):
        try:
            scheduler.start()
        except Exception:
            pass

    return app
