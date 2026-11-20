from flask import render_template
from app.blueprints.main import main_bp
from app.extensions import mongo

@main_bp.route('/')
def index():
    try:
        stats = {
            'total_workers': mongo.db.workers.count_documents({'status': 'active'}),
            'total_events': mongo.db.events.count_documents({}),
            'completed_events': mongo.db.events.count_documents({'status': 'completed'}),
            'cities_served': 15
        }
    except:
        stats = {'total_workers': 0, 'total_events': 0, 'completed_events': 0, 'cities_served': 15}
    return render_template('main/index.html', stats=stats)

@main_bp.route('/about')
def about():
    return render_template('main/index.html', stats={})

@main_bp.route('/services')
def services():
    return render_template('main/index.html', stats={})

@main_bp.route('/contact')
def contact():
    return render_template('main/index.html', stats={})
