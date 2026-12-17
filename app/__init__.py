import os
from flask import Flask, render_template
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
    socketio.init_app(app, cors_allowed_origins='*', async_mode='threading')
    scheduler.init_app(app)

    # Ensure upload folders exist
    upload_folder = app.config.get('UPLOAD_FOLDER', 'app/static/uploads/profiles')
    os.makedirs(upload_folder, exist_ok=True)
    os.makedirs('app/static/uploads/qr', exist_ok=True)
    os.makedirs('app/static/uploads/events', exist_ok=True)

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

        # Register SocketIO events
        register_socketio_events(socketio)

    # Register error handlers
    @app.errorhandler(404)
    def not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template('errors/500.html'), 500

    @app.errorhandler(403)
    def forbidden(e):
        return render_template('errors/404.html'), 403

    # Jinja2 global helpers
    @app.template_filter('format_currency')
    def format_currency(value):
        try:
            return f'₹{float(value):,.2f}'
        except (ValueError, TypeError):
            return '₹0.00'

    @app.template_filter('format_datetime')
    def format_datetime(value):
        if not value:
            return ''
        try:
            if hasattr(value, 'strftime'):
                return value.strftime('%d %b %Y, %I:%M %p')
            return str(value)
        except Exception:
            return str(value)

    @app.template_filter('format_date')
    def format_date(value):
        if not value:
            return ''
        try:
            if hasattr(value, 'strftime'):
                return value.strftime('%d %b %Y')
            return str(value)
        except Exception:
            return str(value)

    @app.template_global()
    def status_badge_class(status):
        """Return Bootstrap badge class for a given status string."""
        mapping = {
            'active': 'success', 'available': 'success', 'confirmed': 'success', 'accepted': 'success',
            'completed': 'primary', 'paid': 'success',
            'recruiting': 'info', 'partially_filled': 'warning',
            'invited': 'info', 'draft': 'secondary', 'published': 'info',
            'fully_booked': 'primary', 'ongoing': 'warning',
            'inactive': 'secondary', 'unavailable': 'secondary',
            'rejected': 'danger', 'withdrawn': 'danger', 'cancelled': 'danger',
            'pending': 'warning',
        }
        return mapping.get(str(status).lower(), 'secondary')

    # Start scheduler (only once — not in testing mode)
    if not app.config.get('TESTING', False):
        try:
            scheduler.start()
        except Exception:
            pass

    return app


def register_socketio_events(socketio):
    """Register Flask-SocketIO event handlers."""
    from app.extensions import mongo

    @socketio.on('connect')
    def handle_connect():
        pass  # Client connected

    @socketio.on('join_worker_room')
    def handle_join(data):
        from flask_socketio import join_room
        worker_id = data.get('worker_id')
        if worker_id:
            join_room(f'worker_{worker_id}')

    @socketio.on('request_dashboard_stats')
    def handle_stats_request():
        from flask_socketio import emit
        try:
            stats = {
                'available_workers': mongo.db.workers.count_documents(
                    {'status': 'active', 'availability': 'available'}),
                'ongoing_events': mongo.db.events.count_documents({'status': 'ongoing'}),
                'pending_salary': mongo.db.salary.count_documents({'status': 'pending'}),
                'pending_invitations': mongo.db.bookings.count_documents({'status': 'invited'}),
            }
            emit('dashboard_stats_update', stats)
        except Exception:
            pass
