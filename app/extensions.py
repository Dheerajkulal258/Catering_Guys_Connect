from flask_pymongo import PyMongo
from flask_login import LoginManager
from flask_socketio import SocketIO
from flask_apscheduler import APScheduler

mongo = PyMongo()

login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'warning'

socketio = SocketIO()
scheduler = APScheduler()
